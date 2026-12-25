"""Mechanical, virtual-table handle instruments and system file-handle finder."""
from __future__ import annotations

import time

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLineEdit, QVBoxLayout

from final_zero.materials import SurfaceFrame
from final_zero.widgets import button, label
from foundry_monitor.handles import find_handles, inspect_handles
from foundry_monitor.process_panel import DetailTable
from foundry_monitor.recording import export_records
from foundry_monitor.worker import QueryWorker

COLUMNS = [('pid', 'PID'), ('process', 'Process'), ('handle_value', 'Handle value'), ('handle', 'Handle hex'),
           ('type', 'Object type'), ('name', 'Object / file name'), ('access', 'Granted access'),
           ('attributes', 'Attributes'), ('state', 'Query state')]


class HandleInspector(QDialog):
    focusPidRequested = Signal(int)

    def __init__(self, identity, parent=None, *, query=inspect_handles, auto_start=True):
        super().__init__(parent)
        self.identity, self.query = identity, query
        self.worker = QueryWorker(self)
        self.worker.finished.connect(self._completed)
        self.close_timer = QTimer(self)
        self.close_timer.setSingleShot(True)
        self.close_timer.setInterval(50)
        self.close_timer.timeout.connect(lambda: self.done(self._close_result))
        self._close_result = QDialog.DialogCode.Rejected
        self.rows = []
        self.setWindowTitle('Shadow State — ' + (f'Handles for PID {identity.pid}' if identity else 'Find file handles'))
        self.resize(1160, 700)
        self.setMinimumSize(850, 540)
        root = QVBoxLayout(self)
        body = SurfaceFrame('precision')
        layout = QVBoxLayout(body)
        layout.addWidget(label('OBJECT HANDLE INSPECTOR' if identity else 'FILE HANDLE FINDER', kind='title'))
        layout.addWidget(label('Inspect names, types and access rights. Source handles are never closed. '
            'Missing names and incomplete searches are shown explicitly.', kind='muted', wrap=True))
        controls = QHBoxLayout()
        self.query_text = QLineEdit()
        self.query_text.setPlaceholderText('File-name fragment or full path · at least 3 characters')
        self.query_text.setAccessibleName('File handle name to find')
        self.query_text.setVisible(identity is None)
        controls.addWidget(self.query_text, 1)
        self.refresh_button = button('Inspect handles' if identity else 'Search handles', self.refresh, kind='primary')
        controls.addWidget(self.refresh_button)
        self.cancel_button = button('Cancel query', lambda: self.worker.cancel.set())
        self.cancel_button.setEnabled(False)
        controls.addWidget(self.cancel_button)
        self.export_button = button('Export snapshot…', self.export_snapshot)
        self.export_button.setEnabled(False)
        controls.addWidget(self.export_button)
        layout.addLayout(controls)
        self.status = label('Choose Search handles to inspect file handles across accessible processes.' if identity is None else 'Ready to inspect this verified process generation.', kind='eyebrow', wrap=True)
        layout.addWidget(self.status)
        self.table = DetailTable(COLUMNS, self)
        self.table.table.setColumnWidth(0, 80)
        self.table.table.setColumnWidth(1, 150)
        self.table.table.setColumnWidth(5, 430)
        self.table.table.setColumnHidden(2, True)
        layout.addWidget(self.table, 1)
        footer = QHBoxLayout()
        self.locate_button = button('Locate process', self.locate_process)
        self.locate_button.setEnabled(False)
        footer.addWidget(self.locate_button)
        footer.addStretch()
        footer.addWidget(button('Close', self.close))
        layout.addLayout(footer)
        root.addWidget(body)
        self.table.table.selectionModel().selectionChanged.connect(self._selection)
        self.query_text.returnPressed.connect(self.refresh)
        if auto_start and identity is not None:
            QTimer.singleShot(0, self.refresh)

    def _selection(self, *_):
        self.locate_button.setEnabled(bool(self.table.table.selectionModel().selectedRows()))

    def refresh(self):
        if self.worker.active or self.worker.closed:
            return
        query = self.identity if self.identity else self.query_text.text().strip()
        if self.identity is None and len(query) < 3:
            self.status.setText('Enter at least 3 characters of the file name or path.')
            return
        self.started = time.monotonic()
        if self.worker.submit('handles', lambda cancel: self.query(query, cancel)):
            self.refresh_button.setEnabled(False)
            self.cancel_button.setEnabled(True)
            self.status.setText('INSPECTING · names are queried in an isolated helper with cancellation and a time limit…')

    def _completed(self, name, result, error):
        self.refresh_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        if error:
            self.status.setText('UNAVAILABLE · ' + error + (' · previous results retained' if self.rows else ''))
            return
        if name == 'export':
            self.status.setText(f"Exported {result['rows']} handle rows to {result['path']}")
            return
        self.rows = result['rows']
        self.table.model.replace(self.rows)
        self.export_button.setEnabled(bool(self.rows))
        warnings = result.get('warnings', [])
        state = 'PARTIAL' if result.get('partial') else 'SAMPLED'
        self.status.setText(f"{state} · {len(self.rows):,} rows · {result.get('named', 0):,} names resolved · "
            f"{time.monotonic() - self.started:.1f}s" + (' · ' + ' '.join(warnings) if warnings else '') +
            (' · No match does not prove the file is unlocked.' if self.identity is None else ''))

    def locate_process(self):
        selected = self.table.table.selectionModel().selectedRows()
        if selected:
            index = self.table.proxy.mapToSource(selected[0])
            self.focusPidRequested.emit(int(self.rows[index.row()]['pid']))

    def export_snapshot(self):
        if self.worker.active or not self.rows:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Export a new handle snapshot', 'shadow-state-handles.csv',
                                             'CSV (*.csv);;JSON (*.json)')
        if path:
            rows = list(self.rows)
            if self.worker.submit('export', lambda cancel: export_records(path, rows)):
                self.refresh_button.setEnabled(False)

    def has_pending_action(self):
        return bool(self.worker.active)

    def prepare_close(self):
        if self.worker.active != 'export':
            self.worker.cancel.set()

    def done(self, result):
        if self.has_pending_action():
            self._close_result = result
            self.prepare_close()
            self.status.setText('Finishing the snapshot export before closing…' if self.worker.active == 'export'
                                else 'Stopping the isolated handle helper before closing…')
            self.close_timer.start()
            return
        self.close_timer.stop()
        self.worker.stop()
        super().done(result)

    def reject(self):
        self.done(QDialog.DialogCode.Rejected)

    def closeEvent(self, event):
        if self.has_pending_action():
            self.done(QDialog.DialogCode.Rejected)
            event.ignore()
            return
        self.worker.stop()
        super().closeEvent(event)


class HandleFinder(HandleInspector):
    def __init__(self, parent=None, *, query=find_handles):
        super().__init__(None, parent, query=query, auto_start=False)
