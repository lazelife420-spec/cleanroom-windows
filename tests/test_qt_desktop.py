"""Native model, worker, and real scan/archive/restore integration checks."""
import os
import time
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtCore import QThread, QTimer, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

import cleanup_log_io  # noqa: E402
import receipts  # noqa: E402
from final_zero.models import Column, RecordModel  # noqa: E402
from final_zero.service import FinalZeroService  # noqa: E402
from final_zero.widgets import apply_theme  # noqa: E402
from final_zero.window import FinalZeroWindow  # noqa: E402
from final_zero.workers import TaskRunner  # noqa: E402


@pytest.fixture(scope='module')
def qt_app():
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    yield app


def wait_for(app, condition, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError('Native UI operation did not finish before its deadline.')


@pytest.fixture
def native(tmp_path, monkeypatch, qt_app):
    import yaml
    scan = tmp_path / 'scan'
    scan.mkdir()
    for name in ('a.zip', 'b.zip'):
        path = scan / name
        path.write_text(f'payload of {name}')
        os.utime(path, (1, 1))
    (scan / 'keep.txt').write_text('leave this file alone')
    cfg = tmp_path / 'config.yaml'
    cfg.write_text(yaml.safe_dump({'paths': [str(scan)], 'archive_dir': str(tmp_path / 'archive'),
        'log_file': str(tmp_path / 'history.json'), 'age_days': {'temp': 7, 'installers': 30},
        'extensions_archive': ['.zip'], 'size_threshold_mb': 100, 'other_setting': 'preserve me'}), encoding='utf-8')
    monkeypatch.setattr(receipts, 'RECEIPT_DIR', tmp_path / 'receipts')
    window = FinalZeroWindow(FinalZeroService(cfg), auto_load=False, enable_tray=False)
    monkeypatch.setattr(window, 'confirm', lambda *args, **kwargs: True)
    window.show()
    qt_app.processEvents()
    yield window, qt_app, scan
    if window.runner.task:
        window.runner.stop()
        wait_for(qt_app, lambda: window.runner.task is None)
    window.close()
    qt_app.processEvents()


def test_native_scan_archive_receipt_restore_roundtrip(native):
    window, app, scan = native
    assert window.pages.count() == 9
    window.scan_btn.click()
    assert window.runner.task is not None
    assert not window.archive_btn.isEnabled()
    wait_for(app, lambda: window.runner.task is None)
    assert window.cleaner.model.rowCount() == 2
    assert not window.archive_btn.isEnabled(), 'A scan must not automatically approve candidates.'
    window.check_visible.click()
    assert window.archive_btn.isEnabled()
    window.archive_btn.click()
    wait_for(app, lambda: window.runner.task is None)
    assert not (scan / 'a.zip').exists()
    assert not (scan / 'b.zip').exists()
    assert (scan / 'keep.txt').read_text() == 'leave this file alone'
    assert window.state['available_count'] == 2
    assert window.home_receipt.isEnabled()
    assert Path(window.state['latest_receipt']).is_file()
    assert window.cleaner.model.rowCount() == 0
    window.navigate(2)
    window.archive.table.selectAll()
    assert window.restore_btn.isEnabled()
    window.restore_btn.click()
    wait_for(app, lambda: window.runner.task is None)
    assert (scan / 'a.zip').read_text() == 'payload of a.zip'
    assert (scan / 'b.zip').read_text() == 'payload of b.zip'
    assert window.state['available_count'] == 0
    assert all(r['state'] == 'Restored' for r in window.state['records'])
    assert not window.restore_btn.isEnabled()
    actions = cleanup_log_io.read_entries(window.service.log_path)
    assert [e['action'] for e in actions] == ['archived', 'archived', 'restore', 'restore']


def test_filter_and_sort_archive_the_checked_source_not_visual_row(native):
    window, app, scan = native
    window.start_scan()
    wait_for(app, lambda: window.runner.task is None)
    window.cleaner.table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    window.cleaner.search.setText('b.zip')
    wait_for(app, lambda: window.cleaner.proxy.rowCount() == 1)
    window.check_visible.click()
    assert [r['name'] for r in window.cleaner.model.checked_records()] == ['b.zip']
    window.archive_checked()
    wait_for(app, lambda: window.runner.task is None)
    assert not (scan / 'b.zip').exists()
    assert (scan / 'a.zip').exists()


def test_settings_preserve_other_keys_and_reject_archive_as_scan_root(native):
    window, app, scan = native
    window.temp_age.setValue(15)
    window.save_settings()
    wait_for(app, lambda: window.runner.task is None)
    assert window.service.config['age_days']['temp'] == 15
    assert window.service.config['other_setting'] == 'preserve me'
    with pytest.raises(ValueError, match='archive cannot'):
        window.service.save_settings({'archive_dir': str(scan)})


def test_model_stays_virtual_for_one_hundred_thousand_rows(native):
    window, app, _ = native
    before = len(window.findChildren(QWidget))
    window.cleaner.model.replace([{'name': f'file-{i}.zip', 'path': f'sandbox/file-{i}.zip',
                                  'size': i, 'reason': 'manual-review'} for i in range(100_000)])
    app.processEvents()
    assert window.cleaner.model.rowCount() == 100_000
    assert len(window.findChildren(QWidget)) < before + 10
    assert window.cleaner.model.data(window.cleaner.model.index(99_999, 0)) == 'file-99999.zip'


def test_worker_keeps_event_loop_alive_and_delivers_on_gui_thread(qt_app):
    runner = TaskRunner()
    ticks, results, worker_threads = [], [], []
    timer = QTimer()
    timer.setInterval(5)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    timer.start()

    def work(cancel, progress):
        worker_threads.append(QThread.currentThread())
        until = time.monotonic() + 0.15
        while time.monotonic() < until and not cancel.is_set():
            progress({'files_checked': 1})
            time.sleep(0.002)
        return 42

    runner.completed.connect(lambda kind, result: results.append((result, QThread.currentThread())))
    assert runner.start('test', work)
    assert not runner.start('overlap', work)
    wait_for(qt_app, lambda: bool(results))
    timer.stop()
    assert len(ticks) > 5
    assert results == [(42, qt_app.thread())]
    assert worker_threads[0] != qt_app.thread()
    runner.pool.waitForDone()


def test_stop_retains_partial_scan_results(native, monkeypatch):
    window, app, scan = native
    def scan_slow(cancel, progress):
        while not cancel.wait(0.01):
            progress({'files_checked': 1})
        return {'items': [{'path': str(scan / 'a.zip'), 'size': 16, 'reason': 'installer/archive'}],
                'stopped': True, 'progress': {'files_checked': 1}, 'when': 'test'}
    monkeypatch.setattr(window.service, 'scan', scan_slow)
    window.start_scan()
    window.stop_scan()
    wait_for(app, lambda: window.runner.task is None)
    assert window.cleaner.model.rowCount() == 1
    assert window.last_scan['stopped']
    assert 'Scan stopped' in window.statusBar().currentMessage()


def test_failed_operation_does_not_claim_success(native):
    window, app, scan = native
    window.start_scan()
    wait_for(app, lambda: window.runner.task is None)
    window.check_visible.click()
    (scan / 'a.zip').write_text('changed after review')
    window.archive_checked()
    wait_for(app, lambda: window.runner.task is None)
    assert (scan / 'a.zip').exists()
    assert not (scan / 'b.zip').exists()
    assert '1 failed' in window.statusBar().currentMessage()
    assert window.cleaner.model.rowCount() == 1


def test_checkbox_size_total_is_updated_after_model_reset(qt_app):
    model = RecordModel([Column('name', 'File'), Column('size', 'Size', True)], checkable=True)
    model.replace([{'name': 'x', 'size': 20}])
    model.setData(model.index(0, 0), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
    assert model.checked_bytes == 20
    model.replace([{'name': 'y', 'size': 30}])
    assert model.checked_bytes == 0
    assert not model.checked


def test_leftover_review_archives_only_checked_folders_and_restores(native):
    window, app, scan = native
    folder = scan / 'ExampleApp'
    folder.mkdir()
    (folder / 'settings.txt').write_text('original settings')
    window._show_leftovers({'program': {'name': 'ExampleApp'}, 'rows': [
        {'name': 'ExampleApp', 'path': str(folder), 'size': 17}]})
    page = window._leftovers_page
    assert not page.model.checked
    page.model.check_rows([0])
    window._archive_leftover_selection(page)
    wait_for(app, lambda: window.runner.task is None)
    assert not folder.exists()
    assert window.state['available_count'] == 1
    window.archive.table.selectAll()
    window.restore_selected()
    wait_for(app, lambda: window.runner.task is None)
    assert (folder / 'settings.txt').read_text() == 'original settings'


def test_demo_refuses_external_file_moves_and_system_changes(native, tmp_path):
    window, app, scan = native
    service = FinalZeroService(window.service.config_path, sandbox_root=scan)
    external = tmp_path / 'outside.zip'
    external.write_text('do not move')
    with pytest.raises(ValueError, match='Demo mode'):
        service.archive([{'path': str(external), 'size': 11}])
    assert external.read_text() == 'do not move'
    with pytest.raises(ValueError, match='disabled in demo'):
        service.uninstall({'name': 'Example'})
    with pytest.raises(ValueError, match='disabled in demo'):
        service.set_startup_enabled({'name': 'Example'}, False)


def test_preview_lists_exact_paths_without_claiming_a_move(native):
    window, app, scan = native
    window.start_scan()
    wait_for(app, lambda: window.runner.task is None)
    plan = window.service.preview(window.cleaner.model.rows)
    assert str(scan / 'a.zip') in plan
    assert 'Items planned: 2' in plan
    assert 'No files have moved.' in plan
    assert 'Everything was moved' not in plan
    assert not window.service.log_path.exists()


def test_legacy_collision_cannot_be_restored_as_two_independent_copies(native):
    window, app, scan = native
    dest = scan.parent / 'collision.zip'
    dest.write_text('only one surviving copy')
    cleanup_log_io.write_entries(window.service.log_path, [
        {'src': str(scan / f'{i}.zip'), 'dest': str(dest), 'size': dest.stat().st_size} for i in range(2)])
    snapshot = window.service.snapshot(verify=True)
    assert snapshot['available_count'] == 0
    assert snapshot['custody']['verified'] == 0
    assert all(r['state'] == 'Destination conflict' for r in snapshot['records'])
