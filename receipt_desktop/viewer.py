"""Native Qt receipt viewer, shared by file associations and the desktop."""
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QTabWidget, QTextEdit, QVBoxLayout, QWidget

from final_zero.models import Column
from final_zero.widgets import DataPage, button, label
from final_zero.workers import TaskRunner
from receipt_core.export import build_proof_pack_html
from receipt_core.parse import parse_file
from receipt_core.schema import ReceiptType
from receipt_core.validate import validate
from receipt_desktop.state import ViewerState
import receipts
import brand


class ReceiptViewerApp(QMainWindow):
    def __init__(self, receipt_path=None):
        super().__init__()
        self.setWindowTitle('Final Zero — receipt viewer')
        self.setWindowIcon(QIcon(str(brand.ICON_ICO_PATH)))
        self.resize(1020, 720)
        self.setMinimumSize(660, 460)
        self._state = ViewerState()
        self.runner = TaskRunner(self)
        self.runner.completed.connect(self._completed)
        self.runner.failed.connect(self._failed)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.addWidget(label('RECEIPT', kind='title'))
        layout.addWidget(label('Record · Evidence · Custody · Event · Integrity · Proof · Timestamp', kind='muted', wrap=True))
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.summary = QTextEdit()
        self.summary.setReadOnly(True)
        self.tabs.addTab(self.summary, 'Summary & custody')
        self.items = DataPage('Recorded items', 'Original and archive paths recorded by this receipt.',
            (Column('source_path', 'Original'), Column('archive_path', 'Destination'), Column('size_bytes', 'Size', True), Column('action', 'Action')))
        self.tabs.addTab(self.items, 'Items')
        self.raw = QTextEdit()
        self.raw.setObjectName('receiptPaper')
        self.raw.setReadOnly(True)
        self.tabs.addTab(self.raw, 'Receipt text')
        from PySide6.QtWidgets import QHBoxLayout
        actions = QHBoxLayout()
        for text, callback in [('Open receipt…', self.choose_file), ('Verify copies', self._reverify_custody),
                               ('Copy summary', self._copy_custody), ('Export HTML…', self._export_proof_pack)]:
            actions.addWidget(button(text, callback))
        layout.addLayout(actions)
        self.statusBar().showMessage('Open a receipt to inspect its recorded actions and available copies.')
        if receipt_path:
            QTimer.singleShot(0, lambda: self.load_receipt(receipt_path))

    def load_receipt(self, path):
        if self.runner.task:
            return
        path = Path(path)
        self._state = ViewerState(file_path=str(path))
        if not path.is_file():
            self._failed('load', 'File not found: ' + str(path))
            return
        if not receipts.is_receipt_path(path):
            self._failed('load', 'Not a Final Zero receipt.')
            return
        self.statusBar().showMessage('Reading receipt and checking copies…')
        def work(cancel, progress):
            receipt = parse_file(path)
            return receipt, validate(receipt)
        self.runner.start('load', work)

    def _completed(self, kind, result):
        if kind == 'export':
            self.statusBar().showMessage('HTML proof report saved: ' + str(result))
            return
        receipt, validation = result
        self._state.receipt, self._state.result = receipt, validation
        self._state.error = ''
        self.summary.setPlainText(self._build_custody_summary_text())
        self.raw.setPlainText(receipt.raw_text[:1_000_000])
        self.items.model.replace([vars(a) for a in receipt.artifacts])
        self.setWindowTitle('Final Zero receipt — ' + Path(self._state.file_path).name)
        self.statusBar().showMessage(f'{receipt.artifact_count} recorded item(s) · {validation.custody_status.value.replace("_", " ")}')

    def _failed(self, kind, error):
        self._state.error = error
        self.summary.setPlainText(error)
        self.statusBar().showMessage(error)

    def _build_custody_summary_text(self):
        state = self._state
        if not state.loaded or state.result is None:
            return state.error or 'No receipt loaded.'
        result = state.result
        status = 'Pruned by receipt (custody n/a)' if state.receipt.receipt_type == ReceiptType.PRUNE else result.custody_status.value.replace('_', ' ').title()
        return (f'RECEIPT Custody Summary\n\nStatus: {status}\nTrust: {state.trust_display}\n'
                f'Verified copies: {result.verified_count}/{result.total_count}\nMissing: {result.missing_count}\n\n'
                + '\n'.join(result.errors + result.warnings) + '\n\n' + state.summary)

    def _reverify_custody(self):
        if self._state.loaded and not self.runner.task:
            receipt = self._state.receipt
            self.runner.start('verify', lambda cancel, progress: (receipt, validate(receipt)))

    def _copy_custody(self):
        QApplication.clipboard().setText(self._build_custody_summary_text())
        self.statusBar().showMessage('Custody summary copied.')

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Open Final Zero receipt', filter='Receipts (*.finalzero-receipt *.txt)')
        if path:
            self.load_receipt(path)

    def _export_proof_pack(self):
        if not self._state.loaded or self.runner.task:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Export proof report', 'final-zero-proof.html', 'HTML (*.html)')
        if path:
            receipt, result = self._state.receipt, self._state.result
            def work(cancel, progress):
                Path(path).write_text(build_proof_pack_html(receipt, result=result), encoding='utf-8')
                return path
            self.runner.start('export', work)

    def closeEvent(self, event):
        if self.runner.task:
            self.runner.stop()
            QTimer.singleShot(50, self.close)
            event.ignore()
        else:
            event.accept()
