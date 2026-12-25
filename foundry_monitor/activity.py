"""Bounded native view of this application's process and service action records."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import QDialog, QVBoxLayout

from final_zero.materials import SurfaceFrame
from final_zero.widgets import button, label
from foundry_monitor.process_panel import DetailTable


def read_activity(path):
    path = Path(path)
    try:
        with path.open('rb') as stream:
            length = path.stat().st_size
            start = max(0, length - 512 * 1024)
            stream.seek(start)
            if start:
                stream.readline()
            data = stream.read(512 * 1024)
    except FileNotFoundError:
        return [], 'No process or service actions have been recorded yet.'
    rows, invalid = [], 0
    for line in data.decode('utf-8', errors='replace').splitlines():
        try:
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError('Invalid record')
            target = event.get('target') or {}
            rows.append({'at': event.get('at', ''), 'kind': event.get('kind', 'process'),
                'target': event.get('service') or f"PID {target.get('pid', '?')} · {target.get('executable', '')}",
                'action': event.get('action', ''), 'state': event.get('state', ''),
                'detail': json.dumps(event, ensure_ascii=False)})
        except (ValueError, TypeError, AttributeError):
            invalid += 1
    return list(reversed(rows[-1000:])), f'Latest {min(1000, len(rows)):,} records · {invalid} incomplete records skipped. Requests and outcomes are shown separately.'


class ActivityDialog(QDialog):
    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path = Path(path)
        self.setWindowTitle('Shadow State — Activity records')
        self.resize(1100, 650)
        root = QVBoxLayout(self)
        panel = SurfaceFrame('vault')
        layout = QVBoxLayout(panel)
        layout.addWidget(label('ACTION LEDGER', kind='title'))
        self.status = label('', kind='muted', wrap=True)
        layout.addWidget(self.status)
        self.table = DetailTable([('at', 'Recorded time'), ('kind', 'Kind'), ('target', 'Target'),
            ('action', 'Action'), ('state', 'Outcome'), ('detail', 'Record details')])
        layout.addWidget(self.table)
        layout.addWidget(button('Refresh records', self.refresh))
        root.addWidget(panel)
        self.refresh()

    def refresh(self):
        try:
            rows, status = read_activity(self.path)
            self.table.model.replace(rows)
            self.status.setText(status)
        except OSError as error:
            self.status.setText(f'Activity records unavailable: {error}')
