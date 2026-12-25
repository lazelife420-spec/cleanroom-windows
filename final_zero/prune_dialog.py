"""Native review of eligible and skipped archive-deletion targets."""
from collections import Counter

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QVBoxLayout

import main as engine
from final_zero.models import Column
from final_zero.widgets import DataPage, button, card, label


class PruneDialog(QDialog):
    def __init__(self, parent, review):
        super().__init__(parent)
        self.review = review
        self.eligible_records = list(review['eligible'])
        self.setWindowTitle('Delete archived copies — review')
        self.resize(1060, 690)
        self.setMinimumSize(760, 540)
        layout = QVBoxLayout(self)
        self.page = DataPage('Delete archived copies',
            'Only eligible archive copies will be permanently removed. Original live files are not deletion targets.',
            (Column('name', 'Item'), Column('state', 'Review'), Column('size', 'Size', True),
             Column('prune_reason', 'Eligibility / skip reason'), Column('dest', 'Archive path')),
            empty='No archived copies selected.')
        self.page.model.replace(review['rows'])
        layout.addWidget(self.page, 1)
        metrics = QHBoxLayout()
        for title, value in [('Selected', f'{review["selected_count"]:,}'),
                             ('Eligible to delete', f'{len(self.eligible_records):,}'),
                             ('Will be skipped', f'{len(review["skipped"]):,}'),
                             ('Eligible size', engine.human_size(review['bytes']))]:
            frame, content = card()
            content.addWidget(label(title, kind='muted'))
            content.addWidget(label(value, kind='sectionTitle'))
            metrics.addWidget(frame, 1)
        layout.insertLayout(0, metrics)
        reasons = Counter(row['prune_reason'] for row in review['skipped'])
        reason_lines = [f'{count:,} skipped: {reason[:150]}' for reason, count in reasons.most_common(3)]
        if len(reasons) > 3:
            reason_lines.append('Additional skip reasons are available in the review table above.')
        self.skipped_summary = label('\n'.join(reason_lines), kind='muted', wrap=True)
        self.skipped_summary.setVisible(bool(reasons))
        layout.addWidget(self.skipped_summary)
        self.confirmation = QLineEdit()
        self.confirmation.setAccessibleName('Type DELETE to confirm archive deletion')
        self.confirmation.setPlaceholderText('Type DELETE to permanently remove eligible archive copies')
        layout.addWidget(self.confirmation)
        self.accept_button = button(f'Delete {len(self.eligible_records):,} eligible item(s)', self.accept, kind='danger')
        self.page.footer.addWidget(button('Cancel', self.reject))
        self.page.footer.addWidget(self.accept_button)
        self.page.summary.setText('This removes recovery copies. It cannot be undone by Final Zero.')
        self.confirmation.textChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.accept_button.setEnabled(bool(self.eligible_records) and self.confirmation.text() == 'DELETE')
