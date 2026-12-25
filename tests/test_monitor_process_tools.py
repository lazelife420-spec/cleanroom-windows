"""Process-generation controls and native inspector acceptance using owned fixtures."""
from collections import namedtuple
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import psutil
import pytest

from foundry_monitor.backend import ProcessIdentity, normalized_executable
from foundry_monitor import process_tools as tools


def _dispose_qt_widgets(*widgets):
    """Match production's QObject disposal while the test QApplication lives."""
    from PySide6.QtCore import QCoreApplication, QEvent
    for widget in widgets:
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class FakeProcess:
    def __init__(self, pid=120, created=100, parent=50):
        self.pid, self.created, self.parent = pid, created, parent
        self.executable = f'C:/Example/{pid}.exe'
        self.priority = int(tools.PRIORITIES['Normal'])
        self.affinity = [0, 1]
        self.state = psutil.STATUS_RUNNING
        self.descendants = []
        self.changes = []

    def create_time(self):
        return self.created

    def exe(self):
        return self.executable

    def status(self):
        return self.state

    def ppid(self):
        return self.parent

    def parents(self):
        return []

    def children(self, recursive=False):
        return list(self.descendants)

    def nice(self, value=None):
        if value is not None:
            self.priority = int(value)
            self.changes.append(('priority', value))
        return self.priority

    def cpu_affinity(self, value=None):
        if value is not None:
            self.affinity = list(value)
            self.changes.append(('affinity', value))
        return list(self.affinity)

    def suspend(self):
        self.state = psutil.STATUS_STOPPED
        self.changes.append(('suspend',))

    def resume(self):
        self.state = psutil.STATUS_RUNNING
        self.changes.append(('resume',))

    def terminate(self):
        self.state = psutil.STATUS_DEAD
        self.changes.append(('terminate',))

    def wait(self, timeout):
        return 0


class Provider:
    def __init__(self, *processes):
        self.processes = {process.pid: process for process in processes}

    def Process(self, pid):
        try:
            return self.processes[pid]
        except KeyError:
            raise psutil.NoSuchProcess(pid)

    def cpu_count(self):
        return 4


def identity(process):
    return ProcessIdentity(process.pid, process.created, normalized_executable(process.executable))


def action(process, tmp_path, name, value=None, **kwargs):
    return tools.recorded_action(identity(process), name, value, tmp_path / 'actions.jsonl',
        provider=Provider(process), critical_check=lambda pid: False, protected={0, 1, 2, 3, 4, 999}, **kwargs)


def test_priority_and_affinity_preserve_original_state_before_change(tmp_path):
    process = FakeProcess()
    assert action(process, tmp_path, 'priority', 'Below normal')['state'] == 'completed'
    assert action(process, tmp_path, 'affinity', [3, 1, 3])['state'] == 'completed'
    rows = [json.loads(line) for line in (tmp_path / 'actions.jsonl').read_text().splitlines()]
    assert rows[0]['previous']['priority'] == int(tools.PRIORITIES['Normal'])
    assert rows[0]['state'] == 'requested' and rows[1]['state'] == 'completed'
    assert rows[2]['previous']['affinity'] == [0, 1]
    assert process.affinity == [1, 3]


def test_suspend_resume_can_be_reopened_without_in_memory_ownership(tmp_path):
    process = FakeProcess()
    assert action(process, tmp_path, 'suspend')['state'] == 'completed'
    assert process.status() == psutil.STATUS_STOPPED
    # A fresh API call does not require the original dialog or instance.
    assert action(process, tmp_path, 'resume')['state'] == 'completed'
    rows = [json.loads(line) for line in (tmp_path / 'actions.jsonl').read_text().splitlines()]
    assert rows[0]['previous']['status'] == psutil.STATUS_RUNNING
    assert rows[2]['previous']['status'] == psutil.STATUS_STOPPED
    assert process.status() == psutil.STATUS_RUNNING


def test_repeated_suspend_does_not_increment_windows_suspend_count(tmp_path):
    process = FakeProcess()
    assert action(process, tmp_path, 'suspend')['state'] == 'completed'
    second = action(process, tmp_path, 'suspend')
    assert second['state'] == 'completed' and 'already suspended' in second['message']
    assert process.changes == [('suspend',)]
    assert action(process, tmp_path, 'resume')['state'] == 'completed'
    assert process.status() == psutil.STATUS_RUNNING


def test_concurrent_action_on_same_generation_is_refused(tmp_path):
    from filelock import FileLock
    process = FakeProcess()
    lock = tmp_path / f'process-action-{process.pid}-{round(process.created * 10_000_000)}.lock'
    with FileLock(str(lock)):
        with pytest.raises(ValueError, match='already running'):
            action(process, tmp_path, 'suspend')
    assert not process.changes


@pytest.mark.parametrize('name,value', [('priority', 'Realtime'), ('affinity', []), ('affinity', [4]), ('affinity', [-1]), ('affinity', [True])])
def test_invalid_controls_do_not_mutate_or_record_intent(tmp_path, name, value):
    process = FakeProcess()
    with pytest.raises(ValueError):
        action(process, tmp_path, name, value)
    assert process.changes == []
    assert not (tmp_path / 'actions.jsonl').exists()


def test_no_action_without_durable_intent(tmp_path, monkeypatch):
    process = FakeProcess()
    monkeypatch.setattr(tools, '_append_record', lambda *args, **kwargs: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError, match='disk full'):
        action(process, tmp_path, 'suspend')
    assert not process.changes


def test_pid_reuse_after_intent_prevents_mutation(tmp_path, monkeypatch):
    process = FakeProcess()
    append = tools._append_record
    def changed(path, event, state, **details):
        append(path, event, state, **details)
        if state == 'requested':
            process.created += 1
    monkeypatch.setattr(tools, '_append_record', changed)
    result = action(process, tmp_path, 'suspend')
    assert result['state'] == 'incomplete'
    assert result['results'][0]['state'] == 'failed'
    assert not process.changes


def test_failed_result_record_does_not_erase_completed_action(tmp_path, monkeypatch):
    process = FakeProcess()
    append = tools._append_record
    def fail_after_intent(path, event, state, **details):
        if state != 'requested':
            raise OSError('disk full after action')
        append(path, event, state, **details)
    monkeypatch.setattr(tools, '_append_record', fail_after_intent)
    result = action(process, tmp_path, 'suspend')
    assert result['state'] == 'completed' and result['record_warning']
    assert process.state == psutil.STATUS_STOPPED


def test_critical_unknown_and_monitor_ancestor_are_protected(tmp_path):
    process = FakeProcess()
    for critical, protected in [(True, set()), (None, set()), (False, {120})]:
        with pytest.raises(ValueError):
            tools.recorded_action(identity(process), 'suspend', None, tmp_path / 'actions.jsonl',
                provider=Provider(process), critical_check=lambda pid: critical, protected=protected)
    assert not process.changes


def test_changed_tree_requires_new_review_and_does_not_expand_targets(tmp_path):
    root, child, newcomer = FakeProcess(), FakeProcess(121, parent=120), FakeProcess(122, parent=120)
    root.descendants = [child]
    provider = Provider(root, child, newcomer)
    plan = tools.prepare_process_tree(identity(root), provider=provider, critical_check=lambda pid: False, protected=set())
    root.descendants.append(newcomer)
    with pytest.raises(ValueError, match='tree changed'):
        tools.recorded_action(identity(root), 'terminate_tree', journal=tmp_path / 'actions.jsonl', reviewed_tree=plan,
            provider=provider, critical_check=lambda pid: False, protected=set())
    assert not root.changes and not child.changes and not newcomer.changes
    assert not (tmp_path / 'actions.jsonl').exists()


def test_tree_termination_is_deepest_first_and_stops_on_failure(tmp_path, monkeypatch):
    root, child, grandchild = FakeProcess(), FakeProcess(121, parent=120), FakeProcess(122, parent=121)
    root.descendants = [child, grandchild]
    provider = Provider(root, child, grandchild)
    order = []
    for process in (root, child, grandchild):
        monkeypatch.setattr(process, 'terminate', lambda p=process: order.append(p.pid))
    plan = tools.prepare_process_tree(identity(root), provider=provider, critical_check=lambda pid: False, protected=set())
    result = tools.recorded_action(identity(root), 'terminate_tree', journal=tmp_path / 'actions.jsonl', reviewed_tree=plan,
        provider=provider, critical_check=lambda pid: False, protected=set())
    assert order == [122, 121, 120] and result['completed'] == 3
    def denied():
        raise psutil.AccessDenied(121)
    monkeypatch.setattr(child, 'terminate', denied)
    order.clear()
    result = tools.recorded_action(identity(root), 'terminate_tree', journal=tmp_path / 'actions.jsonl', reviewed_tree=plan,
        provider=provider, critical_check=lambda pid: False, protected=set())
    assert order == [122] and result['not_started'] == 1
    assert result['results'][-1]['state'] == 'unconfirmed'


def test_generation_changes_discard_inspection_result():
    process = FakeProcess()
    process.name = lambda: 'Example'
    process.username = lambda: 'User'
    process.num_threads = lambda: 1
    process.num_handles = lambda: 2
    Memory = namedtuple('Memory', 'rss vms')
    Times = namedtuple('Times', 'user system')
    process.memory_info = lambda: Memory(1024, 2048)
    def changed():
        process.created += 1
        return Times(1, 2)
    process.cpu_times = changed
    with pytest.raises(ValueError, match='different process'):
        tools.inspect_process(identity(process), provider=Provider(process), extended=False)


@pytest.mark.skipif(os.name != 'nt', reason='Actual Windows metadata and owned process actions')
def test_real_owned_process_metadata_and_action_roundtrip(tmp_path):
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        process = psutil.Process(child.pid)
        target = ProcessIdentity(child.pid, process.create_time(), normalized_executable(process.exe()))
        detail = tools.inspect_process(target)
        assert detail['threads'] and detail['modules'] and detail['memory']
        assert any(row['type'] == 'Image' for row in detail['memory'])
        assert 'cpu_times' in detail['summary'] and detail['summary']['handles'] > 0
        assert not any(key in detail for key in ('environment', 'cmdline', 'memory_content'))
        evidence = tools.executable_evidence(target)
        assert len(evidence['sha256']) == 64 and evidence['signature']['state']
        journal = tmp_path / 'actions.jsonl'
        original_priority, original_affinity = process.nice(), process.cpu_affinity()
        assert tools.recorded_action(target, 'priority', 'Below normal', journal)['state'] == 'completed'
        assert tools.recorded_action(target, 'affinity', original_affinity[:1], journal)['state'] == 'completed'
        assert tools.recorded_action(target, 'suspend', journal=journal)['state'] == 'completed'
        assert tools.recorded_action(target, 'resume', journal=journal)['state'] == 'completed'
        process.nice(original_priority)
        process.cpu_affinity(original_affinity)
        assert tools.recorded_action(target, 'terminate', journal=journal)['state'] == 'completed'
        child.wait(timeout=5)
    finally:
        if child.poll() is None:
            process = psutil.Process(child.pid)
            try:
                process.resume()
            except psutil.Error:
                pass
            child.terminate()
            child.wait(timeout=5)


@pytest.mark.skipif(os.name != 'nt', reason='Actual Windows owned descendant fixture')
def test_real_reviewed_owned_tree_terminates_only_its_generations(tmp_path):
    helper = tmp_path / 'owned-tree.py'
    ready = tmp_path / 'owned-child-pid.txt'
    helper.write_text(
        'from pathlib import Path\nimport subprocess,sys,time\n'
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'],creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)\n"
        'Path(sys.argv[1]).write_text(str(child.pid))\ntime.sleep(60)\n', encoding='utf-8')
    # A windowed Python fixture has no console host that could independently
    # close the fixture while its two reviewed generations are being checked.
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    assert pythonw.is_file()
    # Valid inert stdio handles also permit PYTHONFAULTHANDLER in diagnostic CI;
    # pythonw otherwise has no stderr and can fail before running the fixture.
    root = subprocess.Popen([str(pythonw), str(helper), str(ready)], creationflags=subprocess.CREATE_NO_WINDOW,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    child = None
    try:
        deadline = time.monotonic() + 5
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        assert ready.exists()
        child = psutil.Process(int(ready.read_text()))
        process = psutil.Process(root.pid)
        target = ProcessIdentity(root.pid, process.create_time(), normalized_executable(process.exe()))
        plan = tools.prepare_process_tree(target)
        assert {member.pid for member in plan.members} == {root.pid, child.pid}
        result = tools.recorded_action(target, 'terminate_tree', journal=tmp_path / 'tree-actions.jsonl', reviewed_tree=plan)
        assert result['state'] == 'completed' and result['completed'] == 2
        assert [row['pid'] for row in result['results']] == [child.pid, root.pid]
        root.wait(timeout=5)
        child.wait(timeout=5)
    finally:
        if child is not None and child.is_running():
            child.terminate()
            child.wait(timeout=5)
        if root.poll() is None:
            root.terminate()
            root.wait(timeout=5)


def test_inspector_close_waits_for_action_but_not_read_only_work(tmp_path, monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    from foundry_monitor.process_panel import ProcessInspector
    app = QApplication.instance() or QApplication([])
    inspector = ProcessInspector(None, ProcessIdentity(120, 100, 'C:/Example/app.exe'), auto_start=False,
                                 journal=tmp_path / 'actions.jsonl')
    release = threading.Event()
    inspector.show()
    inspector._submit('action', lambda cancel: (release.wait(3) or True) and {'state': 'completed', 'action': 'priority', 'message': 'Done'})
    assert inspector.has_pending_action()
    inspector.close()
    assert inspector.isVisible() and inspector._close_pending
    release.set()
    deadline = time.monotonic() + 3
    while inspector.isVisible() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.005)
    assert not inspector.isVisible() and not inspector.has_pending_action()
    # Production owns inspectors under MonitorWindow and deletes them on
    # finished. Standalone test dialogs need that same deterministic disposal
    # while QApplication is alive, instead of QObject cycles at Python exit.
    inspector.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    inspector = ProcessInspector(None, ProcessIdentity(120, 100, 'C:/Example/app.exe'), auto_start=False)
    inspector.show()
    inspector._submit('details', lambda cancel: cancel.wait(2))
    start = time.monotonic()
    inspector.close()
    assert not inspector.isVisible() and time.monotonic() - start < .1
    # Only test teardown waits for this inert cooperative fixture. Product
    # close remains nonblocking, as asserted above.
    inspector.worker.thread.join(timeout=1)
    assert not inspector.worker.thread.is_alive()
    inspector.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_inspector_graph_history_is_bounded_and_numeric_sort_is_real():
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from foundry_monitor.process_panel import DetailTable, ProcessGraph
    app = QApplication.instance() or QApplication([])
    graph = ProcessGraph('CPU', '#66ccaa', percent=True)
    for number in range(1000):
        graph.append(number % 100)
    assert len(graph.values) == 180
    table = DetailTable([('id', 'ID'), ('bytes', 'Bytes')])
    table.model.replace([{'id': 9, 'bytes': 2}, {'id': 10, 'bytes': 100}])
    table.proxy.sort(1, Qt.SortOrder.DescendingOrder)
    assert table.proxy.index(0, 0).data() == '10'
    table.search.setText('100')
    app.processEvents()
    assert table.proxy.rowCount() == 1
    _dispose_qt_widgets(graph, table)


def test_inspector_modal_review_reserves_worker_against_graph_timer(monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox
    from foundry_monitor.process_panel import ProcessInspector
    app = QApplication.instance() or QApplication([])
    inspector = ProcessInspector(None, ProcessIdentity(120, 100, 'C:/Example/app.exe'), auto_start=False)
    submitted = []

    def choose(*_):
        inspector.sample()  # Simulate a graph tick in QInputDialog's nested loop.
        assert not inspector.worker.active
        return 'Normal', True

    def confirm(_):
        inspector.sample()  # Also cover the second nested confirmation loop.
        assert not inspector.worker.active
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(QInputDialog, 'getItem', choose)
    monkeypatch.setattr(QMessageBox, 'exec', confirm)
    monkeypatch.setattr(inspector, '_start_action', lambda *args, **kwargs: submitted.append((args, kwargs)))
    inspector.review_action()
    assert submitted == [(('priority', 'Normal'), {})]
    assert not inspector._reviewing
    # A tree plan finishes outside review_action; its confirmation needs the
    # same reservation even though the initiating Python stack has returned.
    plan = tools.ProcessTreePlan(inspector.identity, (inspector.identity,), ((120, 5),))
    inspector._completed('tree-plan', plan, '')
    assert submitted[-1] == (('terminate_tree',), {'plan': plan})
    _dispose_qt_widgets(inspector)
    app.processEvents()


def test_inspector_copy_escapes_spreadsheet_formulas_without_touching_host_clipboard(monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    from foundry_monitor.process_panel import ProcessInspector
    app = QApplication.instance() or QApplication([])
    copied = []
    class Clipboard:
        def setText(self, value):
            copied.append(value)
    monkeypatch.setattr(QApplication, 'clipboard', lambda: Clipboard())
    inspector = ProcessInspector(None, ProcessIdentity(120, 100, 'C:/Example/app.exe'), auto_start=False)
    inspector.overview.model.replace([{'field': 'Window caption', 'value': '=1+1'}])
    inspector.copy_view()
    assert "'=1+1" in copied[0]
    _dispose_qt_widgets(inspector)
    app.processEvents()


@pytest.mark.skipif(os.name != 'nt', reason='Repeated native Windows metadata inspection')
def test_repeated_owned_inspections_do_not_grow_ctypes_pointer_type_cache(tmp_path):
    import ctypes
    import time
    ready = tmp_path / 'ready'
    child = subprocess.Popen([sys.executable, '-c',
                             'from pathlib import Path; import sys,time; Path(sys.argv[1]).touch(); time.sleep(30)', str(ready)],
                             creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        deadline = time.monotonic() + 5
        while not ready.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(.01)
        assert ready.exists(), 'Owned child did not finish loading its modules.'
        process = psutil.Process(child.pid)
        identity = ProcessIdentity(child.pid, process.create_time(), normalized_executable(process.exe()))
        def inspect():
            assert tools.memory_regions(identity)['rows']
            assert tools.loaded_modules(identity)['rows']
            assert tools.executable_evidence(identity)['signature']
        inspect()  # Warm bindings and their intentionally retained pointer types.
        pointers = set(ctypes._pointer_type_cache)
        for _ in range(4):
            inspect()
        assert set(ctypes._pointer_type_cache) == pointers
    finally:
        if child.poll() is None:
            child.terminate()
        child.wait(timeout=5)
