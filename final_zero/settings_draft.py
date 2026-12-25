"""Keep edited settings visibly distinct from the scope used by the scanner."""
from PySide6.QtCore import QObject
from shiboken6 import isValid


class SettingsDraft(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.baseline = window.settings_values()
        self._dirty = False
        self._active = True
        window.finished.connect(self.stop)
        window.destroyed.connect(self.stop)
        model = window.path_list.model()
        for signal in (model.rowsInserted, model.rowsRemoved, model.dataChanged, model.modelReset,
                       window.archive_edit.textChanged, window.exclusions.textChanged,
                       window.temp_age.valueChanged, window.installer_age.valueChanged,
                       window.size_rule.valueChanged, window.worker_count.valueChanged,
                       window.memory_limit.valueChanged, window.fast_scan.toggled,
                       window.incremental.toggled, window.close_to_tray.toggled,
                       window.tray_preferences.changed):
            signal.connect(self.refresh)
        self.refresh(force=True)

    @property
    def dirty(self):
        return self.window.settings_values() != self.baseline

    def refresh(self, *args, force=False):
        if not self._active or not isValid(self.window.path_list):
            return
        dirty = self.dirty
        self.window.save_scan_btn.setText('Save and scan' if dirty else 'Scan these folders')
        if force or dirty != self._dirty:
            self.window.settings_status.setText(
                'Unsaved changes. Save and scan to use these folders and rules, or discard to keep the saved settings.'
                if dirty else 'Saved settings. A scan only reviews files; it does not move or delete them.')
        self._dirty = dirty

    def stop(self, *args):
        self._active = False

    def capture(self):
        self.baseline = self.window.settings_values()
        self.refresh(force=True)

    def applied_exclusions(self, patterns, applied_paths=()):
        # Preserve edits to this field while incorporating the explicit action.
        draft = self.window.settings_values()['exclude_patterns']
        previous = self.baseline['exclude_patterns']
        additions = list(applied_paths) + [p for p in patterns if p not in previous]
        merged = list(dict.fromkeys(draft + additions)) if draft != previous else list(patterns)
        self.baseline['exclude_patterns'] = list(patterns)
        self.window.exclusions.setPlainText('\n'.join(merged))
        self.refresh(force=True)
