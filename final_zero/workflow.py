"""A compact instrument driven by the cleaner's real workflow state."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from final_zero.materials import SurfaceFrame


class WorkflowInstrument(SurfaceFrame):
    """Four status positions, with no synthetic progress or animation loop."""

    STEPS = ('SCAN', 'REVIEW', 'ACT', 'RECEIPT')
    POSITIONS = {'idle': 0, 'scanning': 0, 'review': 1, 'working': 2,
                 'receipt': 3, 'attention': 1}

    def __init__(self, parent=None):
        super().__init__('glass', parent)
        self.setObjectName('workflowInstrument')
        self.setMinimumHeight(48)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 5, 12, 5)
        layout.setSpacing(3)
        rail = QHBoxLayout()
        rail.setSpacing(16)
        self.positions = []
        for index, name in enumerate(self.STEPS):
            position = QLabel(f'{index + 1:02d}  {name}')
            position.setAccessibleName(f'Workflow step {index + 1}: {name.title()}')
            rail.addWidget(position, 1)
            self.positions.append(position)
        layout.addLayout(rail)
        self.readout = QLabel()
        self.readout.setWordWrap(True)
        self.readout.setStyleSheet('background: transparent; color: #bfccd5; font-size: 11px;')
        layout.addWidget(self.readout)
        self.stage = 'idle'
        self._signature = None
        self.set_state('idle', 'Ready · scan folders to build a review list.')

    def set_state(self, stage, message, *, step=None):
        if stage not in self.POSITIONS:
            raise ValueError('Unknown cleaner workflow stage.')
        position = self.POSITIONS[stage] if step is None else step
        if position not in range(len(self.STEPS)):
            raise ValueError('Unknown cleaner workflow position.')
        signature = (stage, message, position)
        if signature == self._signature:
            return
        self._signature = signature
        self.stage = stage
        active = '#eda4a4' if stage == 'attention' else (
            '#e2bf73' if stage in ('scanning', 'working') else '#8ce0bc')
        for index, widget in enumerate(self.positions):
            color = active if index == position else '#7e919f'
            edge = active if index == position else '#31434e'
            widget.setStyleSheet(
                f'background: transparent; color: {color}; border: none; '
                f'border-bottom: 2px solid {edge}; padding-bottom: 4px; '
                'font-size: 10px; font-weight: 700; letter-spacing: 1px;'
            )
        self.readout.setText(message)
        self.setAccessibleName(f'Cleaner workflow: {stage}. {message}')
        self.setToolTip(message)
        self._compact()

    def _compact(self):
        expanded = self.width() >= 720 or self.stage == 'attention'
        self.readout.setVisible(expanded)
        self.setMinimumHeight(48 if expanded else 32)

    def resizeEvent(self, event):
        if hasattr(self, 'readout'):
            self._compact()
        super().resizeEvent(event)
