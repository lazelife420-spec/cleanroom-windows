"""Recovery inventory, stale review rejection, native controls and real file restore."""
from copy import deepcopy
from pathlib import Path
import threading

import pytest
import yaml
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import receipts
from final_zero.recovery import RecoveryDialog, load_recovery, restore_recovery
from final_zero.service import FinalZeroService
from final_zero.widgets import apply_theme


class MemoryService:
    sandbox_root = None

    def __init__(self):
        self.records = [{'name': 'saved.zip', 'src': 'C:/input/saved.zip', 'dest': 'C:/archive/saved.zip',
                         'event_id': 'file-id', 'when': '2026-11-03T10:00:00', 'kind': 'file',
                         'size': 12, 'state': 'Available', 'restorable': True}]
        self.entries = [{'name': 'Example', 'hive': 'HKEY_CURRENT_USER', 'key': 'Software/Run',
                         'command': 'example.exe --startup', 'value_type': 1,
                         'disabled_at': '2026-11-03T10:00:00', 'kind': 'disabled'}]
        self.actions = []
        self.calls = []
        self.after_restore = lambda: None

    def snapshot(self, verify=False):
        assert verify
        return {'records': deepcopy(self.records), 'actions': deepcopy(self.actions),
                'available_count': sum(row['restorable'] for row in self.records)}

    def startup(self):
        return deepcopy(self.entries)

    def restore(self, rows):
        self.calls.append(('archive', deepcopy(rows)))
        for record in self.records:
            if record['src'] == rows[0]['src']:
                record.update(state='Restored', restorable=False)
        self.after_restore()
        return {'results': [{'ok': True, 'message': 'Original file restored.'}]}

    def set_startup_enabled(self, row, enabled):
        assert enabled
        self.calls.append(('startup', deepcopy(row)))
        self.entries = [entry for entry in self.entries if entry['name'] != row['name']]
        return {'message': 'Startup entry re-enabled.'}


def test_one_inventory_distinguishes_available_inspection_only_and_permanent_records():
    service = MemoryService()
    service.records += [
        {'name': 'Missing', 'src': 'C:/input/missing', 'dest': 'C:/archive/missing',
         'state': 'Archive copy missing', 'restorable': False},
        {'name': 'Registry', 'src': 'REGISTRY::HKCU\\Example', 'dest': 'C:/archive/example.reg',
         'kind': 'registry', 'mutation_status': 'removed', 'state': 'Available', 'restorable': True},
        {'name': 'Unconfirmed', 'src': 'REGISTRY::HKCU\\Other', 'dest': 'C:/archive/other.reg',
         'kind': 'registry', 'mutation_status': 'pending', 'state': 'Available', 'restorable': True},
    ]
    service.entries.append(dict(service.entries[0], name='Active', kind='recovery'))
    service.actions = [{'action': 'deleted', 'src': 'C:/input/gone', 'when': '2026-11-03'},
                       {'action': 'trashed', 'src': 'C:/input/recycled', 'when': '2026-11-03'}]
    result = load_recovery(service)
    rows = {row['name']: row for row in result['rows']}
    assert result['available_count'] == 3
    assert rows['Registry']['family'] == 'registry'
    assert 'replace current values' in rows['Registry']['explanation']
    assert rows['Unconfirmed']['state'] == 'Review required' and not rows['Unconfirmed']['restorable']
    assert not rows['Missing']['restorable'] and 'Reconnect' in rows['Missing']['explanation']
    assert not rows['Active']['restorable'] and 'still active' in rows['Active']['explanation']
    assert not rows['gone']['restorable'] and 'cannot be undone' in rows['gone']['explanation']
    assert not rows['recycled']['restorable'] and 'not verified' in rows['recycled']['explanation']
    assert service.calls == []


def test_reviewed_startup_change_blocks_whole_selection_before_any_restore():
    service = MemoryService()
    selected = load_recovery(service)['rows']
    service.entries[0]['command'] = 'replacement.exe --different'
    with pytest.raises(ValueError, match='changed'):
        restore_recovery(service, selected)
    assert service.calls == []
    assert service.records[0]['restorable']


def test_duplicate_or_unavailable_selection_cannot_partially_restore():
    service = MemoryService()
    selected = load_recovery(service)['rows']
    with pytest.raises(ValueError, match='ambiguous'):
        restore_recovery(service, selected + [selected[0]])
    service.records[0]['restorable'] = False
    service.records[0]['state'] = 'Archive copy changed'
    with pytest.raises(ValueError, match='unavailable'):
        restore_recovery(service, selected)
    assert service.calls == []


def test_cancel_between_actions_keeps_completed_result_and_unstarted_recovery():
    service = MemoryService()
    cancel = threading.Event()
    service.after_restore = cancel.set
    result = restore_recovery(service, load_recovery(service)['rows'], cancel)
    assert len(result['results']) == 1 and result['results'][0]['ok']
    assert result['stopped'] and result['remaining'] == 1
    assert [call[0] for call in service.calls] == ['archive']
    assert result['recovery']['available_count'] == 1
    assert next(row for row in result['recovery']['rows'] if row['family'] == 'startup')['restorable']


def test_failure_does_not_hide_completed_restore_or_consume_failed_backup():
    service = MemoryService()
    def deny_startup(*args):
        raise RuntimeError('A different live startup command exists.')
    service.set_startup_enabled = deny_startup
    result = restore_recovery(service, load_recovery(service)['rows'])
    assert [item['ok'] for item in result['results']] == [True, False]
    assert 'different live' in result['results'][1]['message']
    assert result['recovery']['available_count'] == 1
    assert len(service.entries) == 1
    assert not result['stopped']


def test_demo_never_enumerates_host_startup_and_errors_do_not_hide_archive():
    service = MemoryService()
    calls = []
    def broken_startup():
        calls.append(True)
        raise ValueError('Recovery store is unreadable.')
    service.startup = broken_startup
    service.sandbox_root = Path('temporary-demo')
    result = load_recovery(service)
    assert not calls and len(result['rows']) == 1
    assert 'demo' in result['warnings'][0]
    service.sandbox_root = None
    result = load_recovery(service)
    assert calls and result['available_count'] == 1
    assert 'unreadable' in result['warnings'][0]


def test_actual_file_recovery_preserves_newer_source_and_updates_shared_history(tmp_path, monkeypatch):
    scan = tmp_path / 'scan'
    scan.mkdir()
    source = scan / 'saved.zip'
    source.write_bytes(b'original archived bytes')
    config = tmp_path / 'config.yaml'
    config.write_text(yaml.safe_dump({'paths': [str(scan)], 'archive_dir': str(tmp_path / 'archive'),
                                     'log_file': str(tmp_path / 'history.json'), 'dry_run': False}), encoding='utf-8')
    monkeypatch.setattr(receipts, 'RECEIPT_DIR', tmp_path / 'receipts')
    service = FinalZeroService(config)
    monkeypatch.setattr(service, 'startup', lambda: [])
    info = source.stat()
    archived = service.archive([{'path': str(source), 'size': info.st_size,
                                 'mtime_ns': info.st_mtime_ns, 'reason': 'manual-review'}])
    assert archived['moved']
    source.write_bytes(b'newer document at original path')
    inventory = load_recovery(service)
    result = restore_recovery(service, inventory['rows'])
    assert result['results'][0]['ok']
    assert source.read_bytes() == b'original archived bytes'
    preserved = list(scan.glob('saved.restoreconflict.*.zip'))
    assert len(preserved) == 1 and preserved[0].read_bytes() == b'newer document at original path'
    assert result['snapshot']['available_count'] == 0
    assert result['recovery']['rows'][0]['state'] == 'Restored'
    assert not result['recovery']['rows'][0]['restorable']


@pytest.fixture(scope='module')
def qt_app():
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    return app


def test_native_review_emits_exact_selection_and_disables_unavailable_or_busy_actions(qt_app):
    service = MemoryService()
    service.actions = [{'action': 'deleted', 'src': 'C:/input/gone', 'when': '2026-11-03'}]
    dialog = RecoveryDialog(None, load_recovery(service))
    emitted = []
    dialog.restoreRequested.connect(emitted.append)
    dialog.show()
    qt_app.processEvents()
    try:
        assert dialog.page.property('station') == 'vault'
        dialog.category.setCurrentIndex(dialog.category.findData('startup'))
        dialog.page.table.selectAll()
        qt_app.processEvents()
        assert dialog.restore_btn.isEnabled()
        assert dialog.page.summary.text() == '3 recovery records · 1 selected'
        assert 'next sign-in' in dialog.review.text()
        assert dialog.restore_btn.text() == 'Re-enable selected startup entries'
        dialog.restore_btn.click()
        assert len(emitted) == 1 and emitted[0][0]['family'] == 'startup'
        assert service.calls == [], 'The dialog delegates mutation to its host worker.'
        dialog.set_busy(True)
        assert not dialog.restore_btn.isEnabled() and not dialog.refresh_btn.isEnabled()
        dialog.set_busy(False)
        assert dialog.restore_btn.isEnabled()
        assert dialog.page.detail_body.text().count('Saved startup command') == 1
        dialog.category.setCurrentIndex(dialog.category.findData('deleted'))
        dialog.page.table.selectAll()
        qt_app.processEvents()
        assert not dialog.restore_btn.isEnabled()
        assert 'cannot be undone' in dialog.review.text()
        dialog.restore_btn.click()
        assert len(emitted) == 1
        dialog.category.setCurrentIndex(0)
        dialog.page.table.selectAll()
        assert not dialog.restore_btn.isEnabled(), 'Mixed selection must not silently skip unavailable rows.'
        assert dialog.page.table.selectionBehavior().name == 'SelectRows'
        assert dialog.page.table.focusPolicy() != Qt.FocusPolicy.NoFocus
    finally:
        dialog.close()
        dialog.deleteLater()
        qt_app.processEvents()
