"""Native diagnostic bench: bounded PE facts and reviewed local minidumps."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLineEdit, QMessageBox, QVBoxLayout

from final_zero.materials import SurfaceFrame
from final_zero.widgets import button, label
from foundry_monitor.backend import check_identity
from foundry_monitor.dumps import pe_metadata, recorded_dump
from foundry_monitor.process_panel import DetailTable
from foundry_monitor.worker import QueryWorker


class DumpDialog(QDialog):
    actionFinished = Signal(object)

    def __init__(self, parent, identity, *, journal, auto_start=True, operation=recorded_dump):
        super().__init__(parent)
        self.identity, self.journal, self.operation = identity, Path(journal), operation
        self._close_pending = self._reviewing = self._closed = False
        self.setWindowTitle(f'Shadow State — Diagnostics [{identity.pid}]')
        self.resize(960, 650)
        self.setMinimumSize(720, 520)
        self.worker = QueryWorker(self)
        self.worker.finished.connect(self._completed)
        root = QVBoxLayout(self)
        panel = SurfaceFrame('precision')
        layout = QVBoxLayout(panel)
        layout.addWidget(label('DIAGNOSTIC BENCH', kind='title'))
        layout.addWidget(label(f'{Path(identity.executable).name} · PID {identity.pid}', kind='eyebrow'))
        layout.addWidget(label(identity.executable, kind='muted', wrap=True))
        self.properties = DetailTable([('property', 'Executable property'), ('value', 'Declared value')])
        layout.addWidget(self.properties, 1)
        layout.addWidget(label('A normal minidump captures thread stacks and diagnostic context. It can contain passwords, documents and other private data. Save it privately and review before sharing. No upload is performed.', kind='muted', wrap=True))
        layout.addWidget(label('Capture uses a new .dmp file on a local fixed drive, owner-only access, a 60-second limit and a 512 MiB output limit. Full-memory capture is not offered.', kind='muted', wrap=True))
        chooser = QHBoxLayout()
        self.destination = QLineEdit()
        self.destination.setReadOnly(True)
        self.destination.setPlaceholderText('Choose a new diagnostic file…')
        self.destination.setAccessibleName('Diagnostic dump destination')
        chooser.addWidget(self.destination, 1)
        self.choose_button = button('Choose file…', self.choose_file)
        chooser.addWidget(self.choose_button)
        layout.addLayout(chooser)
        self.status = label('Inspect the executable, then choose a private destination to capture diagnostics.', kind='eyebrow', wrap=True)
        layout.addWidget(self.status)
        controls = QHBoxLayout()
        self.refresh_button = button('Refresh file facts', self.refresh_facts)
        self.capture_button = button('Review capture…', self.review_capture, kind='primary')
        self.cancel_button = button('Cancel capture', self.cancel_capture)
        self.close_button = button('Close', self.close)
        for widget in (self.refresh_button, self.capture_button, self.cancel_button):
            controls.addWidget(widget)
        controls.addStretch()
        controls.addWidget(self.close_button)
        layout.addLayout(controls)
        root.addWidget(panel)
        self._sync()
        if auto_start:
            self.refresh_facts()

    def _sync(self):
        busy = bool(self.worker.active) or self._reviewing
        self.choose_button.setEnabled(not busy)
        self.refresh_button.setEnabled(not busy)
        self.capture_button.setEnabled(not busy and bool(self.destination.text()))
        self.cancel_button.setEnabled(self.has_pending_action())

    def has_pending_action(self):
        return self.worker.active == 'dump'

    def can_close(self):
        return not self.has_pending_action()

    def prepare_close(self):
        self.cancel_capture()

    def refresh_facts(self):
        if self._closed or self._reviewing or self.worker.active:
            return
        def inspect(cancel):
            check_identity(self.identity)
            result = pe_metadata(self.identity.executable)
            check_identity(self.identity)
            return result
        if self.worker.submit('facts', inspect):
            self.status.setText('Inspecting the executable header…')
        self._sync()

    def choose_file(self):
        if self.worker.active or self._reviewing:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Choose a new private diagnostic file',
            f'{Path(self.identity.executable).stem}-{self.identity.pid}.dmp', 'Diagnostic minidumps (*.dmp)')
        if path:
            if not Path(path).suffix:
                path += '.dmp'
            self.destination.setText(path)
        self._sync()

    def _confirm(self, path):
        result = QMessageBox.warning(self, 'Capture this process?',
            f'{Path(self.identity.executable).name} [PID {self.identity.pid}]\n{path}\n\n'
            'The diagnostic file can contain private process data. Windows may briefly pause threads while collecting it. '
            'Only this reviewed process will be captured; no upload or full-memory dump is requested.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        return result == QMessageBox.StandardButton.Yes

    def review_capture(self):
        if self._closed or self._reviewing or self.worker.active or not self.destination.text():
            return
        path = self.destination.text()
        self._reviewing = True
        self._sync()
        try:
            approved = self._confirm(path)
            if approved and not self._closed:
                if self.worker.submit('dump', lambda cancel: self.operation(self.identity, path, self.journal, cancel)):
                    self.status.setText('Capturing the reviewed process. Closing will wait for cleanup and the final record…')
                else:
                    self.status.setText('Capture did not start; wait for the active query and review again.')
        finally:
            self._reviewing = False
            self._sync()

    def cancel_capture(self):
        if self.has_pending_action():
            self.worker.cancel.set()
            self.status.setText('Cancelling capture and removing its incomplete output…')

    def _completed(self, name, result, error):
        if self._closed:
            return
        if error:
            self.status.setText('Diagnostics unavailable: ' + error)
            if name == 'dump':
                self.actionFinished.emit({'state': 'failed', 'message': error})
        elif name == 'facts':
            self.properties.model.replace([{'property': key.replace('_', ' ').capitalize(), 'value': value}
                for key, value in result.items()])
            self.status.setText('File declarations loaded. They do not prove which mitigations are active in the running process.')
        else:
            message = result['message']
            if result.get('cleanup_warning'):
                message += ' ' + result['cleanup_warning']
            self.status.setText(message)
            self.actionFinished.emit(result)
        self._sync()
        if self._close_pending:
            self.close()

    def closeEvent(self, event):
        if self.has_pending_action():
            self._close_pending = True
            self.cancel_capture()
            event.ignore()
            return
        self._closed = True
        self.worker.stop()
        super().closeEvent(event)

    def done(self, result):
        # Escape/reject bypass closeEvent in Qt. Keep the dialog owned until
        # cancellation, helper reaping, file cleanup and journaling complete.
        if self.has_pending_action():
            self._close_pending = True
            self.cancel_capture()
            return
        self._closed = True
        self.worker.stop()
        super().done(result)
