"""Native pages and review dialogs for the system tools."""
from __future__ import annotations

from PySide6.QtCore import QTime
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QInputDialog, QScrollArea, QTimeEdit, QVBoxLayout, QWidget

from final_zero.models import Column
from final_zero.widgets import DataPage, Page, button, card, label
from task_scheduler import WEEKDAYS, launch_command

REGISTRY_PAGE, SCHEDULE_PAGE, SETTINGS_PAGE = 6, 7, 8


class AdvancedTools:
    def __init__(self, window):
        self.window = window
        self.service = window.service
        self.force_page = None
        self.force_plan = None
        self.rewind_page = None
        self._build_registry()
        self._build_schedule()

    def _build_registry(self):
        self.registry = DataPage('Registry repair',
            'Review only verifiable missing-file references. A restorable export is saved before every change.',
            (Column('name', 'Entry'), Column('type', 'Finding'), Column('path', 'Registry location')),
            checkable=True, empty='Choose the checks above, then scan. Nothing is preselected for repair.')
        self.registry_options = {}
        checks = QHBoxLayout()
        for key, text, checked in (('startup', 'Broken startup references', True),
                                   ('app_paths', 'Broken App Paths', True),
                                   ('uninstall', 'Missing uninstallers', False)):
            choice = QCheckBox(text)
            choice.setChecked(checked)
            checks.addWidget(choice)
            self.registry_options[key] = choice
        self.registry.work_layout.insertLayout(1, checks)
        self.registry.search.setPlaceholderText('Filter findings…')
        self.registry_scan = button('Scan registry references', self.scan_registry, kind='primary')
        self.registry.header.addWidget(self.registry_scan)
        self.registry_apply = button('Back up & repair checked…', self.repair_registry, kind='primary')
        self.registry.footer.addWidget(self.registry_apply)
        self.registry.model.checkedChanged.connect(self.update_actions)
        self.window.pages.addWidget(self.registry)

    def _build_schedule(self):
        self.schedule = Page('Schedule', 'Automatic archive-first cleanup using Windows Task Scheduler.')
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        host = QWidget()
        body = QVBoxLayout(host)
        body.setContentsMargins(0, 0, 0, 0)
        summary, layout = card('Current Windows schedule')
        summary.material = 'instrument'
        self.schedule_status = label('Load the current schedule to inspect its state.', kind='muted', wrap=True)
        layout.addWidget(self.schedule_status)
        body.addWidget(summary)
        settings, layout = card('When to run')
        settings.material = 'instrument'
        form = QFormLayout()
        self.frequency = QComboBox()
        self.frequency.addItems(['DAILY', 'WEEKLY'])
        self.time = QTimeEdit(QTime(2, 0))
        self.time.setDisplayFormat('HH:mm')
        self.time.setStyleSheet('QTimeEdit {background:#0c1c1e; color:#bce6d1; border:2px inset #506b66; border-radius:4px; font-family:Consolas; font-size:23px; padding:6px;}')
        form.addRow('Frequency', self.frequency)
        form.addRow('Local Windows time', self.time)
        layout.addLayout(form)
        days = QHBoxLayout()
        self.days = {}
        for name in WEEKDAYS:
            check = QCheckBox(name.title())
            check.setChecked(name == 'SUN')
            self.days[name] = check
            days.addWidget(check)
        layout.addLayout(days)
        self.frequency.currentTextChanged.connect(lambda text: [b.setEnabled(text == 'WEEKLY') for b in self.days.values()])
        for check in self.days.values():
            check.setEnabled(False)
        self.dedupe = QCheckBox('Separate duplicate files by content')
        self.catch_up = QCheckBox('Run a missed schedule when the computer becomes available')
        layout.addWidget(self.dedupe)
        layout.addWidget(self.catch_up)
        layout.addWidget(label('Runs as your signed-in Windows user, without a stored password. '
            'The task archives eligible files from the saved scan locations. It never prunes the archive. '
            'New scheduled runs do not overlap.', kind='muted', wrap=True))
        executable, args = launch_command(self.service.config_path)
        self.schedule_command = label(f'Executable: {executable}\nArguments: {args}', kind='muted', wrap=True)
        layout.addWidget(self.schedule_command)
        body.addWidget(settings)
        body.addStretch(1)
        scroll.setWidget(host)
        self.schedule.layout.addWidget(scroll, 1)
        row = QHBoxLayout()
        self.schedule_refresh = button('Refresh', self.load_schedule)
        self.schedule_remove = button('Remove schedule…', self.remove_schedule, kind='danger')
        self.schedule_run = button('Run now…', self.run_schedule)
        self.schedule_save = button('Save schedule…', self.save_schedule, kind='primary')
        for b in (self.schedule_refresh, self.schedule_remove, self.schedule_run, self.schedule_save):
            row.addWidget(b)
        self.schedule.layout.addLayout(row)
        self.schedule_state = {}
        self.window.pages.addWidget(self.schedule)

    def update_actions(self, *args):
        if not hasattr(self, 'schedule_save'):
            return
        busy = bool(self.window.runner.task)
        live = self.service.sandbox_root is None
        self.registry_scan.setEnabled(not busy and live)
        self.registry_apply.setEnabled(not busy and live and bool(self.registry.model.checked))
        self.schedule_refresh.setEnabled(not busy)
        owned = self.schedule_state.get('owned', True)
        exists = bool(self.schedule_state.get('exists'))
        self.schedule_save.setEnabled(not busy and live and owned)
        self.schedule_remove.setEnabled(not busy and live and owned and exists)
        self.schedule_run.setEnabled(not busy and live and owned and exists and self.schedule_state.get('enabled', False))

    def scan_registry(self):
        options = {key: check.isChecked() for key, check in self.registry_options.items()}
        self.window.runner.start('registry-scan', lambda cancel, progress: self.service.scan_registry(options, cancel))

    def repair_registry(self):
        rows = self.registry.model.checked_records()
        if not rows or self.window.runner.task:
            return
        if self.window.confirm('Back up and repair registry references?',
            f'Export and remove {len(rows)} checked missing-file reference(s)?\n\n'
            'Findings are checked again before applying. Failed changes keep their backups. '
            'Changes under HKEY_LOCAL_MACHINE may require administrator rights.',
            details='\n'.join(r['path'] for r in rows)):
            ids = [r['identity'] for r in rows]
            self.window.runner.start('registry-repair', lambda cancel, progress: self.service.repair_registry(ids))

    def load_schedule(self):
        self.window.runner.start('schedule-status', lambda cancel, progress: self.service.schedule_status())

    def save_schedule(self):
        settings = {'frequency': self.frequency.currentText(), 'time': self.time.time().toString('HH:mm'),
                    'days': [name for name, check in self.days.items() if check.isChecked()],
                    'dedupe': self.dedupe.isChecked(), 'catch_up': self.catch_up.isChecked()}
        if self.window.confirm('Save automatic cleanup schedule?',
            f'Run archive-first cleanup {settings["frequency"].lower()} at {settings["time"]} local Windows time?\n\n'
            'This task moves eligible files from your saved scan locations automatically. '
            'It runs only while you are signed in and never permanently deletes archived copies.'):
            self.window.runner.start('schedule-save', lambda cancel, progress: self.service.schedule_save(settings))

    def remove_schedule(self):
        if self.window.confirm('Remove Final Zero schedule?', 'Remove the Final Zero task from Windows Task Scheduler?'):
            self.window.runner.start('schedule-remove', lambda cancel, progress: self.service.schedule_remove())

    def run_schedule(self):
        if self.window.confirm('Run the scheduled cleanup now?',
            'Windows will run the saved archive-first cleanup task now, using its saved configuration.'):
            self.window.runner.start('schedule-run', lambda cancel, progress: self.service.schedule_run())

    def force_preview(self):
        rows = self.window.programs.selected()
        if len(rows) == 1:
            self.window.runner.start('force-preview', lambda cancel, progress: self.service.force_preview(rows[0]))

    def _show_force(self, plan):
        dialog = QDialog(self.window)
        dialog.setWindowTitle(f'Force remove — {plan["program"]["name"]}')
        dialog.resize(1120, 680)
        layout = QVBoxLayout(dialog)
        page = DataPage('Force remove registration',
            'This does not run the uninstaller. Review the Windows Programs entry and any optional leftovers. '
            'Registry changes require a saved export; optional targets start unchecked.',
            (Column('name', 'Target'), Column('kind', 'Type'), Column('path', 'Exact location')), checkable=True,
            empty='No optional leftovers were found. The Programs registration can still be removed.')
        layout.addWidget(page)
        self.force_registration = QCheckBox('Remove this Windows Programs entry: ' + plan['registration'])
        self.force_registration.setChecked(True)
        page.work_layout.insertWidget(1, self.force_registration)
        self.force_folder_action = QComboBox()
        self.force_folder_action.addItems(['Archive checked folders', 'Permanently delete checked folders'])
        page.footer.addWidget(self.force_folder_action)
        action = button('Apply reviewed force removal…', self.force_apply, kind='danger')
        page.footer.addWidget(button('Cancel', dialog.close))
        page.footer.addWidget(action)
        page.model.replace(plan['rows'])
        self.force_page, self.force_plan = page, plan
        self.window._dialogs.append(dialog)
        dialog.finished.connect(lambda: self.window._dialogs.remove(dialog) if dialog in self.window._dialogs else None)
        dialog.show()

    def force_apply(self):
        if self.force_page is None or self.window.runner.task:
            return
        name = self.force_plan['program']['name']
        paths = [r['path'] for r in self.force_page.model.checked_records()]
        registration = self.force_registration.isChecked()
        folder_action = 'delete' if self.force_folder_action.currentIndex() == 1 else 'archive'
        if not paths and not registration:
            return
        text, ok = QInputDialog.getText(self.window, 'Confirm force removal',
            f'Type the program name to confirm: {name}\n\n'
            f'Remove Programs entry: {"yes" if registration else "no"}. Optional targets checked: {len(paths)}.\n'
            + ('Checked folders will be PERMANENTLY DELETED and cannot be restored.' if folder_action == 'delete' else
               'Checked folders will be archived for restore.'))
        if ok and text == name:
            token = self.force_plan['token']
            self.window.runner.start('force-apply', lambda cancel, progress: self.service.force_apply(token, paths, registration, folder_action=folder_action))

    def open_rewind(self):
        self.window.runner.start('rewind-days', lambda cancel, progress: self.service.rewind_days())

    def _show_rewind(self, rows):
        dialog = QDialog(self.window)
        dialog.setWindowTitle('Final Zero Rewind')
        dialog.resize(940, 600)
        layout = QVBoxLayout(dialog)
        page = DataPage('Final Zero Rewind', 'Restore the remaining archive items from one day.',
            (Column('date', 'Day'), Column('count', 'Restorable items'), Column('size', 'Size', True)),
            empty='There are no archived items available to rewind.')
        page.model.replace(rows)
        page.footer.addWidget(button('Restore selected day…', self.rewind_selected, kind='primary'))
        layout.addWidget(page)
        self.rewind_page = page
        self.window._dialogs.append(dialog)
        dialog.finished.connect(lambda: self.window._dialogs.remove(dialog) if dialog in self.window._dialogs else None)
        dialog.show()

    def rewind_selected(self):
        rows = self.rewind_page.selected() if self.rewind_page else []
        if len(rows) == 1 and self.window.confirm('Rewind this day?',
            f'Restore {rows[0]["count"]} remaining item(s) from {rows[0]["date"]}?'):
            self.window.runner.start('rewind', lambda cancel, progress: self.service.rewind(rows[0]['date']))

    def apply_result(self, kind, result):
        w = self.window
        if kind == 'registry-scan':
            self.registry.model.replace(result['rows'])
            self.registry.summary.setText(f'{len(result["rows"])} verifiable finding(s). Check only the references you want to repair.')
        elif kind == 'registry-repair':
            w._apply_snapshot(result['snapshot'])
            self.registry.model.replace(result['rows'])
            warning = result.get('warning', '')
            w.statusBar().showMessage(f'{len(result["removed"])} registry reference(s) repaired · {len(result["failed"])} skipped or failed. ' + warning)
            details = [f'{r["target"].get("display", "")}\n{r["error"]}' for r in result['failed']]
            if warning:
                details.append(warning)
            if details:
                w.show_text('Registry repair details', '\n\n'.join(details))
        elif kind.startswith('schedule-'):
            self.schedule_state = result
            if result.get('demo'):
                text = 'Demo mode: Windows task creation is disabled. Open the normal app to manage schedules.'
            elif not result.get('exists'):
                text = 'No Final Zero schedule is registered.'
            else:
                text = (f'{"Enabled" if result["enabled"] else "Disabled"} · {result["frequency"]} at {result["time"]}\n'
                        f'Next run: {result.get("next_run", "—")}\nLast result: {result.get("last_result", "—")}')
                self.frequency.setCurrentText(result['frequency'])
                self.time.setTime(QTime.fromString(result['time'], 'HH:mm'))
                for day, check in self.days.items():
                    check.setChecked(day in result.get('days', []))
                self.dedupe.setChecked(result.get('dedupe', False))
                self.catch_up.setChecked(result.get('catch_up', False))
                self.schedule_command.setText(f'Executable: {result.get("command", "")}\nArguments: {result.get("arguments", "")}')
                if not result.get('owned', True):
                    text += '\nThis name belongs to another task. Final Zero will not replace or remove it.'
            self.schedule_status.setText(text)
            w.statusBar().showMessage('Schedule state refreshed.' if kind == 'schedule-status' else 'Windows schedule action completed.')
        elif kind == 'force-preview':
            self._show_force(result)
        elif kind == 'force-apply':
            w._apply_snapshot(result['snapshot'])
            w._apply_result('programs', result['programs'])
            verb = 'permanently deleted' if result.get('folder_action') == 'delete' else 'archived'
            warning = result.get('warning', '')
            w.statusBar().showMessage(f'{len(result["folders"])} folder(s) {verb} · {len(result["removed"])} registry target(s) removed · {len(result["failed"])} failed. ' + warning)
            if self.force_page:
                self.force_page.window().close()
                self.force_page = None
            details = [r['error'] for r in result['failed']]
            if warning:
                details.append(warning)
            if details:
                w.show_text('Force removal details', '\n\n'.join(details))
        elif kind == 'rewind-days':
            self._show_rewind(result)
        elif kind == 'rewind':
            w._apply_result('restore', result)
            if self.rewind_page:
                self.rewind_page.model.replace(self.service.rewind_days())
        elif kind == 'diagnostics':
            w.show_text('Final Zero diagnostics', result)
        elif kind.startswith('explorer-'):
            if getattr(w, 'explorer_dialog', None) is not None:
                w.explorer_dialog.apply_result(kind, result)
        else:
            return False
        self.update_actions()
        return True
