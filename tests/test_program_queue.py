"""Queue custody, interrupted results, Windows process families and retry rules."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

from final_zero.program_queue import ProgramQueue, WindowsUninstallProcess, resolve_command
import uninstaller


def program(name='Example', hive='HKEY_CURRENT_USER'):
    return {'name': name, 'version': '1', 'publisher': 'Fixture', 'install_location': 'C:/Fixtures/' + name,
            'hive': hive, 'key': uninstaller.UNINSTALL_KEY_PATHS[2][1], 'subkey': name,
            'uninstall_string': '"C:/Fixtures/' + name + '/uninstall.exe"', 'quiet_uninstall_string': ''}


class Monitor:
    def __init__(self, entry, fixture, *, code=0, ticks=0, remove=True, on_poll=None):
        self.entry, self.fixture = entry, fixture
        self.code, self.ticks, self.remove = code, ticks, remove
        self.on_poll = on_poll
        self.started = self.aborted = self.closed = False
        self.record = {'job_name': 'Local\\Final Zero.ProgramUninstall.' + 'a' * 32,
                       'pid': 12345, 'created': 123, 'exit_code': None}

    def start(self):
        saved = json.loads(self.fixture.path.read_text())
        row = next(i for i in saved['items'] if i['entry'] == self.entry)
        assert row['process'] == self.record and row['status'] == 'starting'
        assert not any(other.started and not other.closed for other in self.fixture.monitors if other is not self)
        self.started = True

    def poll(self):
        if self.on_poll:
            self.on_poll(self)
        if self.ticks:
            self.ticks -= 1
            return {'complete': False, 'exit_code': None, 'active_processes': 2}
        if self.remove:
            self.fixture.entries[:] = [entry for entry in self.fixture.entries if entry != self.entry]
        self.record['exit_code'] = self.code
        return {'complete': True, 'exit_code': self.code, 'active_processes': 0}

    def abort_before_start(self):
        assert not self.started
        self.aborted = True
        self.closed = True

    def close(self):
        self.closed = True


@pytest.fixture
def setup(tmp_path):
    class Fixture:
        path = tmp_path / 'program-queue.json'
        entries = [program('First'), program('Second')]
        monitors = []
        options = []

        def inventory(self):
            return deepcopy(self.entries)

        def launch(self, entry):
            monitor = Monitor(entry, self, **(self.options.pop(0) if self.options else {}))
            self.monitors.append(monitor)
            return monitor

    fixture = Fixture()
    fixture.queue = ProgramQueue(fixture.path, inventory=fixture.inventory, launcher=fixture.launch,
                                 process_lookup=lambda record: next((m for m in fixture.monitors if not m.closed), None),
                                 poll_interval=.001)
    return fixture


def test_queue_runs_sequentially_with_durable_process_identity_and_real_outcomes(setup):
    setup.options = [{'ticks': 2}, {'ticks': 2}]
    reviewed = setup.queue.prepare(setup.entries)
    updates = []
    result = setup.queue.run(threading.Event(), updates.append)
    assert result['queue']['id'] == reviewed['id']
    assert result['queue']['state'] == 'completed'
    assert [i['status'] for i in result['queue']['items']] == ['success', 'success']
    assert all(not i['registration_present'] for i in result['queue']['items'])
    assert all('leftovers separately' in i['message'] for i in result['queue']['items'])
    assert len(setup.monitors) == 2 and all(m.closed for m in setup.monitors)
    assert updates[-1]['completed'] is True
    assert setup.queue.snapshot()['owner'] is None


def test_same_name_different_registry_identities_remain_separate(setup):
    setup.entries = [program(), program(hive='HKEY_LOCAL_MACHINE')]
    assert len(setup.queue.prepare(setup.entries)['items']) == 2
    with pytest.raises(ValueError, match='more than once'):
        setup.queue.prepare([setup.entries[0], setup.entries[0]])


def test_changed_command_after_review_is_blocked_without_running_it(setup):
    setup.queue.prepare(setup.entries)
    setup.entries[0]['uninstall_string'] = 'other.exe'
    result = setup.queue.run(threading.Event())['queue']
    assert result['items'][0]['status'] == 'blocked'
    assert [m.entry['name'] for m in setup.monitors] == ['Second']


def test_changed_review_does_not_overwrite_existing_history(setup):
    first = setup.queue.prepare(setup.entries)
    original = setup.path.read_bytes()
    stale = setup.inventory()
    setup.entries[0]['publisher'] = 'Changed'
    with pytest.raises(ValueError, match='changed'):
        setup.queue.prepare(stale)
    assert setup.path.read_bytes() == original
    assert setup.queue.snapshot()['id'] == first['id']


def test_cancel_before_launch_starts_no_vendor_process(setup):
    setup.queue.prepare(setup.entries)
    cancel = threading.Event()
    cancel.set()
    result = setup.queue.run(cancel)['queue']
    assert result['state'] == 'cancelled' and not setup.monitors
    assert {i['status'] for i in result['items']} == {'cancelled'}


def test_cancel_during_watcher_arming_never_starts_suspended_vendor(setup):
    cancel = threading.Event()
    original_launch = setup.queue.launcher

    def launch(entry):
        monitor = original_launch(entry)
        monitor.arm_watcher = lambda directory: cancel.set()
        return monitor

    setup.queue.launcher = launch
    setup.queue.prepare(setup.entries)
    result = setup.queue.run(cancel)['queue']
    assert result['state'] == 'cancelled'
    assert [item['status'] for item in result['items']] == ['cancelled', 'cancelled']
    assert len(setup.monitors) == 1
    assert setup.monitors[0].aborted and not setup.monitors[0].started
    assert not setup.queue._monitors


def test_cancel_leaves_active_vendor_alive_and_resume_never_relaunches_it(setup):
    cancel = threading.Event()
    setup.options = [{'ticks': 2, 'on_poll': lambda monitor: cancel.set()}]
    setup.queue.prepare(setup.entries)
    paused = setup.queue.run(cancel)['queue']
    assert paused['state'] == 'awaiting_completion'
    assert [i['status'] for i in paused['items']] == ['awaiting_completion', 'cancelled']
    assert len(setup.monitors) == 1 and not setup.monitors[0].closed
    with pytest.raises(ValueError, match='needs monitoring'):
        setup.queue.prepare(setup.entries)
    setup.monitors[0].ticks = 0
    setup.monitors[0].on_poll = None
    resumed = setup.queue.run(threading.Event())['queue']
    assert [i['status'] for i in resumed['items']] == ['success', 'cancelled']
    assert len(setup.monitors) == 1


def test_bounded_wait_pauses_without_terminating_vendor(setup):
    setup.queue.wait_limit = 0
    setup.options = [{'ticks': 50}]
    setup.queue.prepare(setup.entries)
    result = setup.queue.run(threading.Event())['queue']
    assert result['state'] == 'awaiting_completion'
    assert setup.monitors[0].started and not setup.monitors[0].closed and not setup.monitors[0].aborted
    assert result['items'][1]['status'] == 'queued'


@pytest.mark.parametrize('code,status', [(0, 'needs_review'), (3010, 'restart_required'),
                                        (1641, 'restart_required'), (1618, 'needs_review'), (None, 'needs_review')])
def test_unknown_registration_or_reboot_prevents_following_uninstalls(setup, code, status):
    setup.options = [{'code': code, 'remove': False}]
    setup.queue.prepare(setup.entries)
    result = setup.queue.run(threading.Event())['queue']
    assert result['state'] == 'needs_review'
    assert result['items'][0]['status'] == status
    assert result['items'][1]['status'] == 'cancelled'
    assert len(setup.monitors) == 1


@pytest.mark.parametrize('code', [3010, 1641])
def test_restart_required_blocks_fresh_review_and_retry_until_windows_restarts(setup, monkeypatch, code):
    setup.options = [{'code': code}]
    setup.queue.prepare(setup.entries)
    stopped = setup.queue.run(threading.Event())['queue']
    original = setup.path.read_bytes()
    assert [item['status'] for item in stopped['items']] == ['restart_required', 'cancelled']
    with pytest.raises(ValueError, match='Restart Windows, refresh Programs'):
        setup.queue.prepare(setup.entries)
    with pytest.raises(ValueError, match='Restart Windows, refresh Programs'):
        setup.queue.retry([stopped['items'][1]['id']])
    assert setup.path.read_bytes() == original
    monkeypatch.setattr('final_zero.program_queue._boot', lambda: stopped['boot'] + 1)
    reviewed = setup.queue.prepare(setup.entries)
    assert reviewed['id'] != stopped['id']
    assert [item['entry']['name'] for item in reviewed['items']] == ['Second']
    assert reviewed['items'][0]['status'] == 'queued'
    assert len(setup.monitors) == 1, 'A fresh review after restart does not execute a vendor command.'
    history = setup.path.with_name(setup.path.stem + '-history') / (stopped['id'] + '.json')
    assert json.loads(history.read_text()) == stopped


def test_installer_busy_does_not_require_windows_restart_before_fresh_review(setup):
    setup.options = [{'code': 1618, 'remove': False}]
    setup.queue.prepare(setup.entries)
    stopped = setup.queue.run(threading.Event())['queue']
    assert stopped['items'][0]['status'] == 'needs_review'
    reviewed = setup.queue.prepare(setup.entries)
    assert reviewed['id'] != stopped['id']
    assert {item['status'] for item in reviewed['items']} == {'queued'}
    assert len(setup.monitors) == 1


def test_failed_exit_is_recorded_and_explicit_retry_revalidates(setup):
    setup.options = [{'code': 1603, 'remove': False}]
    setup.queue.prepare([setup.entries[0]])
    result = setup.queue.run(threading.Event())['queue']
    assert result['items'][0]['status'] == 'failed'
    old = deepcopy(result)
    retry = setup.queue.retry([result['items'][0]['id']])
    assert retry['id'] != old['id'] and retry['items'][0]['status'] == 'queued'
    history = setup.path.with_name(setup.path.stem + '-history') / (old['id'] + '.json')
    assert json.loads(history.read_text()) == old


def test_recovery_never_relaunches_unknown_interrupted_process(setup):
    queue = setup.queue.prepare(setup.entries)
    queue['owner'] = {'pid': 999999999, 'created': 0}
    queue['state'] = 'running'
    queue['items'][0]['status'] = 'running'
    queue['items'][0]['process'] = {'job_name': 'missing', 'pid': 1}
    setup.path.write_text(json.dumps(queue))
    recovered = setup.queue.snapshot()
    assert recovered['state'] == 'needs_review'
    assert recovered['items'][0]['status'] == 'interrupted'
    with pytest.raises(ValueError, match='interrupted'):
        setup.queue.run(threading.Event())
    with pytest.raises(ValueError, match='Only unstarted'):
        setup.queue.retry([queue['items'][0]['id']])
    with pytest.raises(ValueError, match='unknown result'):
        setup.queue.prepare(setup.entries)
    assert not setup.monitors


def test_disk_full_before_launch_never_executes_vendor(setup, monkeypatch):
    setup.queue.prepare(setup.entries)
    write = setup.queue._write
    def fail_on_process_identity(queue):
        if queue['items'][0]['process']:
            raise OSError('Disk full')
        write(queue)
    monkeypatch.setattr(setup.queue, '_write', fail_on_process_identity)
    with pytest.raises(OSError, match='Disk full'):
        setup.queue.run(threading.Event())
    assert len(setup.monitors) == 1
    assert not setup.monitors[0].started and setup.monitors[0].aborted
    assert setup.entries == [program('First'), program('Second')]


def test_registry_access_error_is_not_success_or_permission_to_advance(setup):
    setup.queue.prepare(setup.entries)
    def lookup(entry):
        if setup.monitors:
            raise PermissionError('Registry cannot be read')
        return setup._inventory_lookup(entry)
    setup._inventory_lookup = setup.queue._inventory_lookup
    setup.queue.registration_lookup = lookup
    with pytest.raises(PermissionError, match='cannot be read'):
        setup.queue.run(threading.Event())
    saved = setup.queue.snapshot()
    assert saved['state'] == 'awaiting_completion'
    assert saved['items'][0]['status'] != 'success'
    assert len(setup.monitors) == 1


def test_corrupt_journal_is_preserved_and_blocks_removal(setup):
    setup.path.write_text('broken user data')
    original = setup.path.read_bytes()
    with pytest.raises(ValueError):
        setup.queue.prepare(setup.entries)
    assert setup.path.read_bytes() == original and not setup.monitors


def test_msiexec_opens_removal_without_adding_silent_mode_or_reboot(tmp_path):
    exe = tmp_path / 'msiexec.exe'
    exe.write_bytes(b'fixture only')
    entry = program()
    entry['uninstall_string'] = f'"{exe}" /I{{PRODUCT}} /forcerestart REBOOT=Force'
    executable, command = resolve_command(entry)
    assert executable == str(exe)
    assert '/X{PRODUCT}' in command and '/qn' not in command
    assert '/forcerestart' not in command and 'REBOOT=Force' not in command
    assert 'REBOOT=ReallySuppress' in command


def test_unquoted_path_with_spaces_and_ampersand_is_resolved_without_shell(tmp_path):
    exe = tmp_path / 'Vendor & Product' / 'uninstall.exe'
    exe.parent.mkdir()
    exe.write_bytes(b'fixture only')
    entry = program()
    entry['uninstall_string'] = str(exe) + ' /uninstall'
    executable, command = resolve_command(entry)
    assert executable == str(exe)
    assert command == f'"{exe}" /uninstall'


def test_relative_vendor_executable_is_not_searched_on_path():
    with pytest.raises(ValueError, match='ambiguous relative'):
        resolve_command(dict(program(), uninstall_string='uninstall.exe'))


def test_compatibility_uninstall_never_uses_shell_or_kills_on_timeout(monkeypatch):
    calls = []
    class Process:
        def wait(self, timeout):
            raise subprocess.TimeoutExpired('fixture.exe', timeout)
    def launch(command, **options):
        calls.append(options)
        return Process()
    monkeypatch.setattr(uninstaller.subprocess, 'Popen', launch)
    code, message = uninstaller.run_uninstall(program(), timeout=.001)
    assert code != 0 and 'left running' in message
    assert calls[0]['shell'] is False


def test_exact_registration_reader_does_not_confuse_access_failure_with_absence(monkeypatch):
    import types
    def open_key(*args, **kwargs):
        raise PermissionError('blocked registry')
    fake = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_READ=1, OpenKey=open_key)
    monkeypatch.setitem(sys.modules, 'winreg', fake)
    with pytest.raises(PermissionError, match='blocked registry'):
        uninstaller.read_program_registration(program())
    def missing(*args, **kwargs):
        raise FileNotFoundError('missing fixture')
    fake.OpenKey = missing
    assert uninstaller.read_program_registration(program()) is None


@pytest.mark.skipif(sys.platform != 'win32', reason='Real harmless Windows job fixture')
def test_windows_job_tracks_bootstrap_child_and_survives_monitor_close(tmp_path):
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    assert pythonw.is_file()
    marker = tmp_path / 'finished.txt'
    child_code = f"import time,pathlib;time.sleep(.4);pathlib.Path({str(marker)!r}).write_text('done')"
    launcher_script = tmp_path / 'launcher.py'
    launcher_script.write_text('import subprocess\nsubprocess.Popen(' + repr([str(pythonw), '-c', child_code]) + ')\n')
    entry = dict(program(), uninstall_string=subprocess.list2cmdline([str(pythonw), str(launcher_script)]))
    monitor = WindowsUninstallProcess.prepare(entry)
    assert not marker.exists()
    monitor.arm_watcher(tmp_path / 'custody')
    monitor.start()
    record = deepcopy(monitor.record)
    deadline = time.monotonic() + 10
    saw_bootstrap_finish_first = False
    try:
        while time.monotonic() < deadline:
            state = monitor.poll()
            if state['exit_code'] == 0 and not state['complete']:
                saw_bootstrap_finish_first = True
                record = deepcopy(monitor.record)
                break
            time.sleep(.01)
        assert saw_bootstrap_finish_first
        monitor.close()
        monitor = WindowsUninstallProcess.reopen(record)
        assert monitor is not None
        while not monitor.poll()['complete'] and time.monotonic() < deadline:
            time.sleep(.01)
        assert monitor.poll()['complete']
        assert marker.read_text() == 'done'
    finally:
        if monitor is not None:
            monitor.close()


@pytest.mark.skipif(sys.platform != 'win32', reason='Real harmless Windows desktop-exit fixture')
def test_independent_watcher_records_completion_after_desktop_process_exits(tmp_path):
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    marker = tmp_path / 'vendor-finished.txt'
    vendor = tmp_path / 'vendor.py'
    vendor.write_text('import time,pathlib\ntime.sleep(1.5)\npathlib.Path(' + repr(str(marker)) + ").write_text('done')\n")
    entry = dict(program(), uninstall_string=subprocess.list2cmdline([str(pythonw), str(vendor)]))
    journal = tmp_path / 'queue.json'
    desktop = tmp_path / 'desktop.py'
    root = Path(__file__).resolve().parents[1]
    desktop.write_text(
        'import sys,threading\nsys.path.insert(0,' + repr(str(root)) + ')\n'
        'from final_zero.program_queue import ProgramQueue\n'
        'entry=' + repr(entry) + '\n'
        'queue=ProgramQueue(' + repr(str(journal)) + ',inventory=lambda:[entry],wait_limit=.1,poll_interval=.01)\n'
        'queue.prepare([entry])\nresult=queue.run(threading.Event())\n'
        "assert result['queue']['state']=='awaiting_completion'\n"
        '[monitor.close() for monitor in queue._monitors.values()]\n')
    result = subprocess.run([str(pythonw), str(desktop)], cwd=root, timeout=15,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    assert result.returncode == 0
    launched = []
    def must_not_relaunch(entry):
        launched.append(entry)
        raise AssertionError('The original vendor must never be launched again.')
    recovered = ProgramQueue(journal, inventory=lambda: [] if marker.exists() else [entry],
                             launcher=must_not_relaunch, poll_interval=.01, wait_limit=10)
    state = recovered.snapshot()
    assert state['state'] == 'awaiting_completion'
    assert state['items'][0]['process']['monitor_path']
    completed = recovered.run(threading.Event())['queue']
    assert completed['items'][0]['status'] == 'success'
    assert marker.read_text() == 'done' and not launched
