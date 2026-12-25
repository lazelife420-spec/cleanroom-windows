"""Reviewed program-removal queue, with native controls and explicit outcomes."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QVBoxLayout

from final_zero.models import Column
from final_zero.widgets import DataPage, button, label
from final_zero.workflow import WorkflowInstrument


STATUS_NAMES = {
    'queued': 'Waiting', 'starting': 'Preparing uninstaller', 'running': 'Uninstaller running',
    'awaiting_completion': 'Needs completion check', 'success': 'Registration removed',
    'failed': 'Failed', 'cancelled': 'Stopped', 'blocked': 'Blocked',
    'restart_required': 'Restart required', 'interrupted': 'Interrupted', 'needs_review': 'Review required',
}


class ProgramQueueDialog(QDialog):
    startRequested = Signal()
    stopRequested = Signal()
    retryRequested = Signal(list)
    leftoversRequested = Signal(dict)
    refreshRequested = Signal()

    def __init__(self, parent, queue):
        super().__init__(parent)
        self.setWindowTitle('Final Zero — program removal')
        self.resize(1120, 730)
        self.setMinimumSize(820, 560)
        self._queue = {}
        self._busy = False
        self._queue_running = False
        self._stop_requested = False
        layout = QVBoxLayout(self)
        self.page = DataPage('Programs',
            'Review the queue. Each program uses its own Windows uninstaller, one at a time.',
            (Column('name', 'Program'), Column('state', 'Outcome'),
             Column('message', 'Result / next action')),
            empty='No removal queue has been saved. Select programs in the main window to begin.')
        self.page.detail_actions.addWidget(label(
            'Official uninstallers can remove data and cannot be undone by Final Zero. '
            'Leftover folders are reviewed separately after removal.', kind='muted', wrap=True))
        self.instrument = WorkflowInstrument()
        for position, text in zip(self.instrument.positions, ('01  REVIEW', '02  UNINSTALL', '03  VERIFY', '04  LEFTOVERS')):
            position.setText(text)
        self.page.work_layout.insertWidget(0, self.instrument)
        self.refresh_btn = button('Refresh saved queue', self.refreshRequested.emit)
        self.page.tools.addWidget(self.refresh_btn)
        self.retry_btn = button('Review retry…', self._retry)
        self.leftovers_btn = button('Review leftover folders…', self._leftovers)
        self.page.tools.addWidget(self.retry_btn)
        self.page.footer.addWidget(self.leftovers_btn)
        self.stop_btn = button('Stop queue', self._stop, tooltip=
            'Stop monitoring and leave the current vendor uninstaller running. Later programs will not start.')
        self.start_btn = button('Start reviewed removal', self.startRequested.emit, kind='primary')
        self.page.footer.addWidget(self.stop_btn)
        self.page.footer.addWidget(self.start_btn)
        self.page.footer.addWidget(button('Close', self.close,
            tooltip='Close this view. A running queue continues; use Stop queue to stop it.'))
        self.page.table.selectionModel().selectionChanged.connect(self._sync)
        layout.addWidget(self.page)
        self.set_queue(queue)

    def set_queue(self, queue):
        selected = {row['id'] for row in self.page.selected()}
        self._queue = queue or {}
        rows = [{**item.get('entry', {}), **item, 'name': item.get('entry', {}).get('name', 'Unknown program'),
                     'detail': item.get('entry', {}).get('uninstall_string') or item.get('entry', {}).get('quiet_uninstall_string', ''),
                     'reason': item.get('message', ''),
                     'state': STATUS_NAMES.get(item.get('status'), item.get('status', 'Unknown'))}
                for item in self._queue.get('items', [])]
        # Rendering progress does not change the reviewed entries or selected IDs.
        changed = rows != self.page.model.rows
        if changed:
            self.page.model.replace(rows)
        if selected and changed:
            from PySide6.QtCore import QItemSelectionModel
            selection = self.page.table.selectionModel()
            for row in range(self.page.proxy.rowCount()):
                index = self.page.proxy.index(row, 0)
                source = self.page.proxy.mapToSource(index)
                if self.page.model.rows[source.row()]['id'] in selected:
                    selection.select(index, QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
        self._sync()

    def set_busy(self, busy, *, queue_running=False):
        self._busy = busy
        self._queue_running = bool(busy and queue_running)
        if not busy:
            self._stop_requested = False
        self._sync()

    def _sync(self, *args):
        items = self._queue.get('items', [])
        active = any(item.get('status') in ('starting', 'running', 'awaiting_completion') for item in items)
        interrupted = any(item.get('status') == 'interrupted' for item in items)
        queued = any(item.get('status') == 'queued' for item in items)
        restart = any(item.get('status') == 'restart_required' for item in items)
        selection = self.page.selected()
        self.start_btn.setText('Check active uninstaller' if active else 'Start reviewed removal')
        self.start_btn.setEnabled(bool(items) and not self._busy and (active or queued) and not restart and not interrupted)
        self.refresh_btn.setEnabled(not self._busy)
        self.stop_btn.setEnabled(self._queue_running and not self._stop_requested)
        self.retry_btn.setEnabled(not self._busy and bool(selection) and not active and not restart and not interrupted and all(
            item.get('status') in ('failed', 'blocked', 'cancelled', 'queued') for item in selection))
        self.leftovers_btn.setEnabled(not self._busy and len(selection) == 1 and
            selection[0].get('status') == 'success' and selection[0].get('registration_present') is False)
        finished = sum(item.get('status') not in ('queued', 'starting', 'running') for item in items)
        self.page.summary.setText(f'{len(items)} program(s) · {finished} with an outcome · '
                                  'Registration removal does not prove that all files are gone.')
        message = self._queue.get('message') or 'Review the program names and commands before starting.'
        if interrupted:
            message += ' Refresh the saved queue to check for a recovered completion record. Do not relaunch an unverified uninstaller.'
        if self._queue_running:
            stage, step = 'working', 1
            if self._stop_requested:
                message = 'Stopping the queue. The vendor uninstaller will stay running; later programs will not start.'
        elif active or interrupted or restart or any(i.get('status') in ('failed', 'blocked', 'needs_review') for i in items):
            stage, step = 'attention', 2
        elif queued:
            stage, step = 'review', 0
        elif items:
            stage, step = 'receipt', 3
        else:
            stage, step = 'idle', 0
        self.instrument.set_state(stage, message, step=step)
        self.instrument.setAccessibleName(f'Program removal: {stage}. {message}')

    def _stop(self):
        if not self._queue_running:
            return
        self._stop_requested = True
        self._sync()
        self.stopRequested.emit()

    def _retry(self):
        self.retryRequested.emit([row['id'] for row in self.page.selected()])

    def _leftovers(self):
        selected = self.page.selected()
        if len(selected) == 1 and self.leftovers_btn.isEnabled():
            self.leftoversRequested.emit(selected[0]['entry'])
