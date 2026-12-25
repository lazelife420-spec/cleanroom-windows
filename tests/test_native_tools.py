"""System-tool tests use isolated registry/task adapters, never host writes."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QTime  # noqa: E402
from PySide6.QtWidgets import QApplication, QInputDialog  # noqa: E402

import cleanup_log_io  # noqa: E402
import receipts  # noqa: E402
import registry_operations  # noqa: E402
import task_scheduler  # noqa: E402
import uninstaller  # noqa: E402
from final_zero.service import FinalZeroService  # noqa: E402
from final_zero.window import FinalZeroWindow  # noqa: E402
from tests.test_qt_desktop import wait_for  # noqa: E402


class Registry:
    def __init__(self):
        self.rows = {'dead': {'type': 'startup-ref', 'fix': 'delete-value', 'hive': 'HKEY_CURRENT_USER',
            'key': r'Software\FinalZeroTests\Run', 'value_name': 'dead', 'display': 'dead', 'detail': 'missing sample.exe'}}
        self.fail_export = False
        self.fail_delete = False
        self.deletes = []

    def scan(self, options, cancel=None):
        return [dict(r) for r in self.rows.values()]

    def export(self, target, destination):
        if self.fail_export:
            return False
        Path(destination).write_text(json.dumps(target), encoding='utf-8')
        return True

    def delete(self, target):
        self.deletes.append(target)
        if self.fail_delete:
            return False
        self.rows.pop(target['display'], None)
        return True

    def restore(self, export):
        target = json.loads(Path(export).read_text(encoding='utf-8'))
        self.rows[target['display']] = target
        Path(export).unlink()
        return True, 'restored isolated registry export'


class Scheduler:
    def __init__(self):
        self.state = {'exists': False, 'owned': True, 'enabled': False}
        self.saved = None
        self.runs = 0

    def status(self):
        return dict(self.state)

    def save(self, config, settings):
        self.saved = (str(config), task_scheduler.validate_settings(settings))
        self.state = dict(self.saved[1], exists=True, owned=True, enabled=True, next_run='tomorrow', last_result=0)
        return self.status()

    def remove(self):
        self.state = {'exists': False, 'owned': True, 'enabled': False}
        return self.status()

    def run_now(self):
        self.runs += 1
        return self.status()


@pytest.fixture
def system_tools(tmp_path, monkeypatch):
    import yaml
    app = QApplication.instance() or QApplication([])
    folder = tmp_path / 'scan'
    folder.mkdir()
    cfg = tmp_path / 'config.yaml'
    cfg.write_text(yaml.safe_dump({'paths': [str(folder)], 'archive_dir': str(tmp_path / 'archive'),
        'log_file': str(tmp_path / 'history.json'), 'extensions_archive': ['.zip']}), encoding='utf-8')
    registry, scheduler = Registry(), Scheduler()
    service = FinalZeroService(cfg, registry_gateway=registry, scheduler=scheduler)
    monkeypatch.setattr(receipts, 'RECEIPT_DIR', tmp_path / 'receipts')
    window = FinalZeroWindow(service, auto_load=False, enable_tray=False)
    monkeypatch.setattr(window, 'confirm', lambda *a, **kw: True)
    window.show()
    app.processEvents()
    yield window, app, registry, scheduler
    if window.runner.task:
        wait_for(app, lambda: window.runner.task is None)
    window.request_quit()
    app.processEvents()


def test_registry_review_repair_and_restore_roundtrip(system_tools):
    w, app, registry, _ = system_tools
    w.tools.registry_scan.click()
    wait_for(app, lambda: w.runner.task is None)
    model = w.tools.registry.model
    assert model.rowCount() == 1 and not model.checked
    model.check_rows([0])
    w.tools.registry_apply.click()
    wait_for(app, lambda: w.runner.task is None)
    assert not registry.rows
    assert w.state['available_count'] == 1
    entry = cleanup_log_io.read_entries(w.service.log_path)[0]
    assert entry['mutation_status'] == 'removed'
    assert Path(entry['dest']).is_file()
    result = w.service.restore(w.state['records'])
    assert result['results'][0]['ok']
    assert 'dead' in registry.rows


def test_failed_registry_delete_retains_backup_and_reports_failure(system_tools):
    w, _, registry, _ = system_tools
    registry.fail_delete = True
    rows = w.service.scan_registry({})['rows']
    result = w.service.repair_registry([rows[0]['identity']])
    assert not result['removed'] and len(result['failed']) == 1
    assert registry.rows
    entry = cleanup_log_io.read_entries(w.service.log_path)[0]
    assert entry['mutation_status'] == 'failed'
    assert Path(entry['dest']).is_file()


def test_failed_registry_export_never_deletes(system_tools):
    w, _, registry, _ = system_tools
    registry.fail_export = True
    rows = w.service.scan_registry({})['rows']
    result = w.service.repair_registry([rows[0]['identity']])
    assert not registry.deletes
    assert not result['entries']
    assert len(result['failed']) == 1


def test_registry_finding_changed_after_preview_is_not_removed(system_tools):
    w, _, registry, _ = system_tools
    rows = w.service.scan_registry({})['rows']
    registry.rows['dead']['detail'] = 'a different missing command'
    result = w.service.repair_registry([rows[0]['identity']])
    assert not registry.deletes
    assert 'changed' in result['failed'][0]['error']


def test_registry_recovery_keeps_backup_if_commit_is_interrupted(tmp_path, monkeypatch):
    original = cleanup_log_io.write_entries
    count = []
    def fail_commit(path, rows):
        count.append(True)
        if len(count) == 2:
            raise OSError('interrupted history commit')
        original(path, rows)
    monkeypatch.setattr(cleanup_log_io, 'write_entries', fail_commit)
    gateway = Registry()
    with pytest.raises(OSError):
        registry_operations.archive_targets(list(gateway.rows.values()), tmp_path / 'backups', tmp_path / 'log.json', gateway=gateway)
    recovered = cleanup_log_io.read_entries(tmp_path / 'log.json')
    assert len(recovered) == 1 and Path(recovered[0]['dest']).is_file()


def setup_force(w, registry, monkeypatch, tmp_path):
    folder = tmp_path / 'ExampleApp'
    folder.mkdir()
    (folder / 'data.txt').write_text('preserved program data')
    program = {'name': 'ExampleApp', 'publisher': 'Example', 'hive': 'HKEY_CURRENT_USER',
               'key': r'Software\Microsoft\Windows\CurrentVersion\Uninstall', 'subkey': 'ExampleApp',
               'install_location': str(folder), 'uninstall_string': 'missing.exe'}
    registry.rows['ExampleApp'] = {'hive': program['hive'], 'key': program['key'] + '\\ExampleApp', 'display': 'ExampleApp'}
    monkeypatch.setattr(w.service, 'programs', lambda: [program] if 'ExampleApp' in registry.rows else [])
    monkeypatch.setattr(uninstaller, 'collect_force_remove_targets', lambda entry: ([str(folder)], []))
    return program, folder


def test_force_remove_qt_review_and_restore_keeps_program_data(system_tools, monkeypatch, tmp_path):
    w, app, registry, _ = system_tools
    program, folder = setup_force(w, registry, monkeypatch, tmp_path)
    w.programs.model.replace([program])
    w.programs.table.selectAll()
    w.force_btn.click()
    wait_for(app, lambda: w.runner.task is None)
    assert not w.tools.force_page.model.checked
    w.tools.force_page.model.check_rows([0])
    monkeypatch.setattr(QInputDialog, 'getText', lambda *a, **kw: ('ExampleApp', True))
    w.tools.force_apply()
    wait_for(app, lambda: w.runner.task is None)
    assert not folder.exists() and 'ExampleApp' not in registry.rows
    result = w.service.restore(w.state['records'])
    assert all(r['ok'] for r in result['results'])
    assert (folder / 'data.txt').read_text() == 'preserved program data'
    assert 'ExampleApp' in registry.rows


def test_force_plan_cannot_add_unreviewed_paths(system_tools, monkeypatch, tmp_path):
    w, _, registry, _ = system_tools
    program, folder = setup_force(w, registry, monkeypatch, tmp_path)
    plan = w.service.force_preview(program)
    with pytest.raises(ValueError, match='outside'):
        w.service.force_apply(plan['token'], [str(tmp_path / 'unreviewed')], True)
    assert folder.exists() and not registry.deletes


def test_force_changed_registration_is_not_modified(system_tools, monkeypatch, tmp_path):
    w, _, registry, _ = system_tools
    program, folder = setup_force(w, registry, monkeypatch, tmp_path)
    plan = w.service.force_preview(program)
    program['uninstall_string'] = 'new-program.exe'
    with pytest.raises(ValueError, match='no longer current'):
        w.service.force_apply(plan['token'], [], True)
    assert folder.exists() and not registry.deletes


def test_qt_schedule_create_run_and_remove(system_tools):
    w, app, _, scheduler = system_tools
    w.navigate(7)
    wait_for(app, lambda: w.runner.task is None)
    w.tools.frequency.setCurrentText('WEEKLY')
    w.tools.time.setTime(QTime(9, 30))
    w.tools.schedule_save.click()
    wait_for(app, lambda: w.runner.task is None)
    assert scheduler.saved[1]['frequency'] == 'WEEKLY'
    assert scheduler.saved[1]['time'] == '09:30'
    w.tools.schedule_run.click()
    wait_for(app, lambda: w.runner.task is None)
    assert scheduler.runs == 1
    w.tools.schedule_remove.click()
    wait_for(app, lambda: w.runner.task is None)
    assert not scheduler.state['exists']


def test_schedule_invalid_weekly_selection_is_rejected():
    with pytest.raises(ValueError, match='weekday'):
        task_scheduler.validate_settings({'frequency': 'WEEKLY', 'time': '09:00', 'days': []})


def test_schedule_command_preserves_config_with_spaces(tmp_path):
    path = tmp_path / 'user data' / 'config.yaml'
    _, arguments = task_scheduler.launch_command(path, True)
    assert '--headless-clean' in arguments and '--dedupe' in arguments
    assert '"' + str(path.resolve()) + '"' in arguments
    assert '--delete' not in arguments and 'prune' not in arguments


def test_tray_actions_follow_busy_state_and_hide_failure_stays_visible(system_tools):
    w, app, _, _ = system_tools
    w.tray.available = False
    w.tray.hide_window()
    assert w.isVisible()
    w.tray.available = True
    w.tray.refresh()
    w.tray.actions['hide'].trigger()
    assert w.isHidden()
    w.tray.actions['show'].trigger()
    assert w.isVisible()
    w.runner.kind = 'scan'
    w.runner.task = SimpleNamespace(cancel=SimpleNamespace(set=lambda: None))
    w.tray.refresh()
    assert not w.tray.actions['scan'].isEnabled()
    assert w.tray.actions['stop'].isEnabled()
    w.runner.task = None
    w.runner.kind = ''
    w.tray.available = False


def test_close_to_tray_requires_explicit_quit(system_tools):
    w, app, _, _ = system_tools
    w.tray.available = True
    w.close_to_tray.setChecked(True)
    w.save_settings()
    wait_for(app, lambda: w.runner.task is None)
    w.close()
    app.processEvents()
    assert w.isHidden()
    w.tray.show_window()
    w.request_quit()
    app.processEvents()
    assert not w.tray.available


def test_rewind_uses_recorded_restores(system_tools):
    w, app, _, _ = system_tools
    source = Path(w.service.config['paths'][0]) / 'sample.zip'
    source.write_text('roundtrip')
    w.service.archive([{'path': str(source), 'size': 9, 'reason': 'manual-review'}])
    days = w.service.rewind_days()
    assert days[0]['count'] == 1
    restored = w.service.rewind(days[0]['date'])
    assert restored['results'][0]['ok']
    assert source.read_text() == 'roundtrip'
