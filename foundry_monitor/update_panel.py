"""Explicit availability discovery, separate from the cached update-history view."""
from datetime import datetime

from PySide6.QtWidgets import QMessageBox

from final_zero.models import Column
from final_zero.widgets import DataPage, button, label
from foundry_monitor.updates import discover_updates
from foundry_monitor.worker import QueryWorker


class UpdateDiscoveryPage(DataPage):
    def __init__(self, parent=None, *, query=discover_updates):
        super().__init__('Available updates',
            'Inspect the configured Windows Update source. Searches never download or install updates.',
            [Column('name', 'Update'), Column('kb', 'KB articles'), Column('kind', 'Type'),
             Column('severity', 'Severity'), Column('bytes', 'Maximum download', True), Column('downloaded', 'Already downloaded')],
            empty='Choose cached availability or explicitly check the configured online source.')
        if parent is not None:
            self.setParent(parent)
        self.header_frame.material = self.work_frame.material = 'precision'
        self.query, self.closed = query, False
        self.worker = QueryWorker(self)
        self.worker.finished.connect(self._completed)
        self.status = label('NOT SEARCHED · availability is separate from installed update history', kind='eyebrow', wrap=True)
        self.layout.insertWidget(1, self.status)
        self.cached = button('Cached availability', lambda: self.start_search(False))
        self.online = button('Check online…', self.review_online, kind='primary')
        self.cancel = button('Cancel search', lambda: self.worker.cancel.set())
        self.cancel.setEnabled(False)
        for widget in (self.cached, self.online, self.cancel):
            self.tools.addWidget(widget)

    def review_online(self):
        if self.worker.active or self.closed:
            return
        answer = QMessageBox.question(self, 'Check update availability?',
            'Windows will contact its configured update service, which may be Microsoft or your organization. '
            'This can use network data and take up to two minutes. Updates will not be downloaded or installed.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Yes:
            self.start_search(True)

    def start_search(self, online):
        if self.closed or self.worker.active:
            return
        if self.worker.submit('availability', lambda cancel: self.query(cancel, online=online)):
            self.cached.setEnabled(False)
            self.online.setEnabled(False)
            self.cancel.setEnabled(True)
            self.status.setText('SEARCHING · configured online source…' if online else 'SEARCHING · locally cached availability…')

    def _completed(self, name, result, error):
        self.cached.setEnabled(not self.closed)
        self.online.setEnabled(not self.closed)
        self.cancel.setEnabled(False)
        if error:
            self.status.setText('UNAVAILABLE · ' + error + (' · previous results are stale' if self.model.rows else ''))
            return
        self.model.replace(result['rows'])
        state = 'CANCELLED' if result.get('cancelled') else 'UNAVAILABLE' if result.get('unavailable') else 'PARTIAL' if result.get('partial') else 'COMPLETE'
        self.status.setText(state + ' · ' + ('; '.join(result.get('warnings', [])) or f"{len(result['rows'])} available updates"))
        stamp = result.get('sampled_at')
        checked = datetime.fromtimestamp(stamp).astimezone().strftime('%Y-%m-%d %H:%M:%S %Z') if stamp else ''
        self.summary.setText(result['scope'] + (' · Checked ' + checked if checked else ''))
        self.empty.setText('; '.join(result.get('warnings', [])) or 'The selected update source returned no available updates.')

    def export_rows(self):
        return 'Available updates', [dict(self.model.rows[self.proxy.mapToSource(self.proxy.index(i, 0)).row()])
                                    for i in range(self.proxy.rowCount())]

    def shutdown(self):
        self.closed = True
        if self.worker.active:
            self.worker.cancel.set()
            self.status.setText('CANCELLING · waiting for the owned query helper to close…')
            return False
        self.worker.stop()
        return True

    def closeEvent(self, event):
        event.accept() if self.shutdown() else event.ignore()
