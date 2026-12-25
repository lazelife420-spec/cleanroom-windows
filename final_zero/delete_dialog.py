"""A concrete review of files and the chosen deletion method."""
from PySide6.QtWidgets import QComboBox, QDialog, QLineEdit, QVBoxLayout

import main as engine
from final_zero.models import Column
from final_zero.widgets import DataPage, button, label


class DeleteDialog(QDialog):
    def __init__(self, parent, items):
        super().__init__(parent)
        self.setWindowTitle('Delete reviewed files')
        self.resize(940, 610)
        layout = QVBoxLayout(self)
        self.page = DataPage('Delete checked files',
            f'{len(items):,} file(s) · {engine.human_size(sum(int(i.get("size") or 0) for i in items))}. '
            'Review the exact paths below. Files changed since the scan will be skipped.',
            (Column('path', 'Full path'), Column('size', 'Size', True)), empty='No files selected.')
        self.page.model.replace(items)
        layout.addWidget(self.page)
        self.method = QComboBox()
        self.method.addItems(['Send to Windows Recycle Bin', 'Permanently delete — cannot be undone'])
        self.page.footer.addWidget(self.method)
        self.warning = label('', wrap=True)
        layout.addWidget(self.warning)
        self.confirmation = QLineEdit()
        self.confirmation.setPlaceholderText('Type DELETE to allow permanent deletion')
        layout.addWidget(self.confirmation)
        self.accept_button = button('Send to Recycle Bin', self.accept, kind='danger')
        self.page.footer.addWidget(button('Cancel', self.reject))
        self.page.footer.addWidget(self.accept_button)
        self.method.currentIndexChanged.connect(self.refresh)
        self.confirmation.textChanged.connect(self.refresh)
        self.refresh()

    @property
    def permanent(self):
        return self.method.currentIndex() == 1

    def refresh(self):
        self.confirmation.setVisible(self.permanent)
        self.accept_button.setText('Permanently delete files' if self.permanent else 'Send to Recycle Bin')
        self.accept_button.setEnabled(not self.permanent or self.confirmation.text() == 'DELETE')
        self.warning.setText('These files will be permanently removed. Final Zero will keep an action record, '
                             'but no recoverable copy. Type DELETE to continue.' if self.permanent else
                             'Windows keeps these files in the Recycle Bin. Empty it later to reclaim their disk space.')
