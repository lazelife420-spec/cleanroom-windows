"""Opt-in packaged GUI verification, restricted to a disposable demo workspace."""
import hashlib
import json
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QInputDialog


def run_packaged_smoke(app, window, root, report):
    if getattr(window.service, "verification_root", None) != root.resolve():
        raise ValueError('Native verification requires an isolated demo workspace.')
    scan = root / 'Downloads'
    expected = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in scan.iterdir()}
    started = time.monotonic()
    state = {'stage': 'scan'}
    window.confirm = lambda *args, **kwargs: True
    timer = QTimer(app)
    timer.setInterval(20)

    def finish(ok, error=''):
        timer.stop()
        report.parent.mkdir(parents=True, exist_ok=True)
        payload = {'ok': ok, 'error': error, 'scan_candidates': state.get('found', 0),
                   'archived': state.get('archived', 0), 'restored': state.get('restored', 0),
                   'receipt_saved': state.get('receipt_saved', False),
                   'native_window_visible': window.isVisible(),
                   'permanently_deleted': state.get('deleted', 0),
                   'registry_repair_and_restore': state.get('registry', False),
                   'force_remove_and_restore': state.get('force', False),
                   'schedule_save_run_remove': state.get('schedule', False),
                   'tray_available': window.tray.available,
                   'tray_actions': sorted(window.tray.actions),
                   'tray_customization_saved': state.get('tray_settings', False),
                   'tray_monitor_live': state.get('tray_live', False),
                   'tray_monitor_mode': window.tray.settings['mode'],
                   'legacy_ui_loaded': any(m in __import__('sys').modules for m in ('tkinter','customtkinter','pystray')),
                   'system_test_scope': 'Isolated in-memory registry and task adapters; no host registry/tasks changed',
                   'elapsed_ms': round((time.monotonic() - started) * 1000, 1)}
        window.grab().save(str(report.with_suffix('.png')))
        with report.open('x', encoding='utf-8') as handle:
            json.dump(payload, handle, indent=2)
        window.request_quit()
        app.exit(0 if ok else 1)

    def tick():
        try:
            if time.monotonic() - started > 60:
                finish(False, 'Native verification timed out.')
                return
            if window.runner.task:
                return
            if window._dialogs and state['stage'] not in ('receipt', 'force-preview'):
                raise AssertionError('An operation reported an error dialog.')
            stage = state['stage']
            if stage == 'scan':
                state['found'] = window.cleaner.model.rowCount()
                assert state['found'] == 3, 'Expected three real scan candidates.'
                assert not window.cleaner.model.checked, 'Scan must leave candidates unchecked.'
                window.check_visible.click()
                state['stage'] = 'archive'
                window.archive_btn.click()
            elif stage == 'archive':
                state['archived'] = window.state['available_count']
                assert state['archived'] == 3
                state['receipt_saved'] = window.state['latest_receipt'].is_file()
                assert state['receipt_saved']
                state['stage'] = 'receipt'
                window.home_receipt.click()
            elif stage == 'receipt':
                assert window._dialogs, 'The native receipt viewer did not open.'
                body = window._dialogs[-1].body.toPlainText()
                assert 'Itemized moves:' in body and 'old-setup.zip' in body
                for dialog in list(window._dialogs):
                    dialog.close()
                window.navigate(2)
                window.archive.table.selectAll()
                state['stage'] = 'restore'
                window.restore_btn.click()
            elif stage == 'restore':
                actual = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in scan.iterdir()}
                assert actual == expected, 'The restored payloads do not match the originals.'
                assert window.state['available_count'] == 0
                state['restored'] = sum(r['state'] == 'Restored' for r in window.state['records'])
                assert state['restored'] == 3
                assert not window.restore_btn.isEnabled()
                doomed = scan / 'permanent-delete-verification.tmp'
                doomed.write_text('delete only this disposable file', encoding='utf-8')
                stat = doomed.stat()
                window._apply_result('manual', [{'path': str(doomed), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns, 'reason': 'manual-review'}])
                window.cleaner.model.check_rows([i for i, row in enumerate(window.cleaner.model.rows) if row['path'] == str(doomed)])
                state['doomed'] = doomed
                state['stage'] = 'delete'
                from final_zero.delete_dialog import DeleteDialog
                def confirm_delete():
                    dialog = next(d for d in QApplication.topLevelWidgets() if isinstance(d, DeleteDialog))
                    dialog.method.setCurrentIndex(1)
                    assert not dialog.accept_button.isEnabled()
                    dialog.confirmation.setText('DELETE')
                    dialog.accept_button.click()
                QTimer.singleShot(30, confirm_delete)
                window.delete_btn.click()
            elif stage == 'delete':
                assert not state['doomed'].exists(), 'Permanent deletion did not remove its reviewed file.'
                assert (scan / 'notes-to-keep.txt').is_file(), 'An unchecked file changed.'
                state['deleted'] = 1
                window.navigate(6)
                window.tools.registry_scan.click()
                state['stage'] = 'registry-scan'
            elif stage == 'registry-scan':
                assert window.tools.registry.model.rowCount() == 1
                assert not window.tools.registry.model.checked
                window.tools.registry.model.check_rows([0])
                window.tools.registry_apply.click()
                state['stage'] = 'registry-repair'
            elif stage == 'registry-repair':
                assert 'broken-sample' not in window.service.registry_gateway.entries
                assert window.state['available_count'] == 1
                select_available()
                window.restore_btn.click()
                state['stage'] = 'registry-restore'
            elif stage == 'registry-restore':
                assert 'broken-sample' in window.service.registry_gateway.entries
                state['registry'] = True
                window._apply_result('programs', window.service.programs())
                window.navigate(5)
                window.programs.table.selectAll()
                window.force_btn.click()
                state['stage'] = 'force-preview'
            elif stage == 'force-preview':
                assert window.tools.force_page.model.rowCount() == 1
                assert not window.tools.force_page.model.checked
                window.tools.force_page.model.check_rows([0])
                def confirm_force():
                    dialog = next(d for d in QApplication.topLevelWidgets() if isinstance(d, QInputDialog) and d.isVisible())
                    dialog.setTextValue('Sample Program')
                    dialog.accept()
                QTimer.singleShot(30, confirm_force)
                window.tools.force_apply()
                state['stage'] = 'force-apply'
            elif stage == 'force-apply':
                assert not window.service.program_folder.exists()
                assert not window.service.programs()
                assert window.state['available_count'] == 2
                select_available()
                window.restore_btn.click()
                state['stage'] = 'force-restore'
            elif stage == 'force-restore':
                assert (window.service.program_folder / 'saved-data.txt').read_text(encoding='utf-8') == 'program data must round-trip'
                assert len(window.service.programs()) == 1
                state['force'] = True
                window.navigate(7)
                state['stage'] = 'schedule-load'
            elif stage == 'schedule-load':
                window.tools.frequency.setCurrentText('WEEKLY')
                window.tools.schedule_save.click()
                state['stage'] = 'schedule-save'
            elif stage == 'schedule-save':
                assert window.tools.schedule_state['exists']
                window.tools.schedule_run.click()
                state['stage'] = 'schedule-run'
            elif stage == 'schedule-run':
                assert window.service.scheduler.runs == 1
                window.tools.schedule_remove.click()
                state['stage'] = 'schedule-remove'
            elif stage == 'schedule-remove':
                assert not window.tools.schedule_state['exists']
                state['schedule'] = True
                window.tray.actions['archive'].trigger()
                assert window.pages.currentIndex() == 2
                window.tray.actions['customize'].trigger()
                assert window.pages.currentIndex() == 8
                assert window.settings_section.currentText() == 'Tray monitor'
                window.tray_preferences.set_values({'mode': 'cpu', 'style': 'number',
                                                   'interval_ms': 500, 'primary': '#79c6ff'})
                window.save_btn.click()
                state['stage'] = 'tray-settings'
            elif stage == 'tray-settings':
                saved = window.service.config['desktop']['tray_monitor']
                assert saved['mode'] == 'cpu' and saved['style'] == 'number'
                assert saved['interval_ms'] == 500 and window.tray.settings == saved
                state['tray_settings'] = True
                if window.tray.available:
                    reading = window.tray.last_snapshot
                    if reading is None or reading.cpu_percent is None:
                        return  # Wait for a real second CPU counter sample.
                    assert 0 <= reading.cpu_percent <= 100
                    assert reading.ram_total > 0 and reading.ram_percent is not None
                    assert not window.tray.icon.icon().isNull()
                    assert 'CPU' in window.tray.icon.toolTip()
                    state['tray_live'] = True
                    window.tray.actions['hide'].trigger()
                    assert window.isHidden()
                    window.tray.actions['show'].trigger()
                    assert window.isVisible()
                assert not any(m in __import__('sys').modules for m in ('tkinter', 'customtkinter', 'pystray'))
                finish(True)
        except Exception as error:
            finish(False, str(error))

    def select_available():
        from PySide6.QtCore import QItemSelectionModel
        window.navigate(2)
        window.archive.table.clearSelection()
        for i, row in enumerate(window.archive.model.rows):
            if row.get('restorable'):
                source = window.archive.model.index(i, 0)
                index = window.archive.proxy.mapFromSource(source)
                window.archive.table.selectionModel().select(index,
                    QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)

    window.start_scan()
    timer.timeout.connect(tick)
    timer.start()
