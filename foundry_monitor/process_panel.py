"""Native process workbench: live instruments, metadata tables and reviewed actions."""
from __future__ import annotations

from collections import deque
from datetime import datetime
import csv
import io
import json
import os
from pathlib import Path
import tempfile

import psutil
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView,
    QInputDialog, QLineEdit, QMessageBox, QTableView,
    QTabWidget, QVBoxLayout, QWidget,
)

from final_zero.materials import SurfaceFrame
from final_zero.widgets import button, label
from foundry_monitor.process_tools import (
    PRIORITIES, executable_evidence, inspect_process, prepare_process_tree, recorded_action,
)
from foundry_monitor.profile import action_journal_path
from foundry_monitor.worker import QueryWorker
from foundry_monitor.recording import cell
from foundry_monitor.visuals import style_view


class DetailModel(QAbstractTableModel):
    """Large module/thread/maps lists stay virtual, with typed numeric sorting."""
    def __init__(self, columns, parent=None):
        super().__init__(parent)
        self.columns = columns
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.columns[section][1]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        value = self.rows[index.row()].get(self.columns[index.column()][0])
        if role == Qt.ItemDataRole.UserRole:
            return value if value is not None else -1
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            if value is None:
                return 'Unavailable'
            if isinstance(value, float):
                return f'{value:,.4f}'
            return str(value)
        return None

    def replace(self, rows):
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()


class DetailTable(QWidget):
    def __init__(self, columns, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 5, 4, 4)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Filter this inspection table…')
        self.search.setAccessibleName('Filter inspection table')
        layout.addWidget(self.search)
        self.model = DetailModel(columns, self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy.setSortRole(Qt.ItemDataRole.UserRole)
        self.search.textChanged.connect(self.proxy.setFilterFixedString)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        style_view(self.table)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        # The native stylesheet adds header padding. Qt's default 100-pixel
        # columns clip headings such as "Granted access" before any rows load.
        # Measure headers once, without resizing against potentially huge data.
        self.table.ensurePolished()
        header = self.table.horizontalHeader()
        for index in range(len(columns)):
            self.table.setColumnWidth(index, max(190 if index == 0 else 110, header.sectionSizeHint(index)))
        layout.addWidget(self.table)


class ProcessGraph(SurfaceFrame):
    def __init__(self, title, color, *, percent=False, parent=None):
        super().__init__('glass', parent)
        self.setObjectName('displayWell')
        self.title, self.color, self.percent = title, QColor(color), percent
        self.values = deque(maxlen=180)
        self.setMinimumHeight(115)
        self.setAccessibleName(title + ' history')

    def append(self, value):
        self.values.append(value)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QLinearGradient
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = self.rect().adjusted(13, 33, -13, -15)
        bg = QLinearGradient(area.topLeft(), area.bottomLeft())
        bg.setColorAt(0.0, QColor('#060f15'))
        bg.setColorAt(1.0, QColor('#0a161e'))
        painter.fillRect(area, bg)
        painter.setPen(QColor('#e6eeeb'))
        values = list(self.values)
        latest = values[-1] if values else None
        finite_vals = [v for v in values if v is not None]
        observed_peak = max(finite_vals) if finite_vals else None
        unit = '%' if self.percent else ' MiB'
        text = 'Awaiting a valid sample' if latest is None else f'{latest:.2f}{unit}'
        painter.drawText(self.rect().adjusted(13, 8, -13, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, f'{self.title} · {text}')
        if observed_peak is not None:
            painter.setPen(QColor('#85abbd'))
            painter.drawText(self.rect().adjusted(13, 8, -13, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight, f'PEAK {observed_peak:.2f}{unit}')
        painter.setPen(QPen(QColor('#12232d'), 1, Qt.PenStyle.DotLine))
        for part in (0.125, 0.375, 0.625, 0.875):
            y = area.top() + area.height() * part
            painter.drawLine(area.left(), round(y), area.right(), round(y))
        painter.setPen(QPen(QColor('#1c323f'), 1))
        for part in (0.25, 0.5, 0.75, 1):
            y = area.top() + area.height() * part
            painter.drawLine(area.left(), round(y), area.right(), round(y))
        for step in (0.2, 0.4, 0.6, 0.8):
            x = area.left() + area.width() * step
            painter.drawLine(round(x), area.top(), round(x), area.bottom())
        painter.setPen(QPen(QColor('#2c4454'), 1))
        painter.drawRect(area)
        maximum = 100 if self.percent else max(1.0, (observed_peak or 1.0) * 1.1)
        path, area_path, drawing = QPainterPath(), QPainterPath(), False
        start_x = last_x = last_y = None
        for index, value in enumerate(values):
            if value is None:
                if drawing and last_x is not None and start_x is not None:
                    area_path.lineTo(last_x, area.bottom())
                    area_path.lineTo(start_x, area.bottom())
                    area_path.closeSubpath()
                drawing = False
                continue
            x = area.right() - (len(values) - 1 - index) * area.width() / 179
            y = area.bottom() - min(1, max(0, value / maximum)) * area.height()
            if drawing:
                path.lineTo(x, y)
                area_path.lineTo(x, y)
            else:
                path.moveTo(x, y)
                area_path.moveTo(x, area.bottom())
                area_path.lineTo(x, y)
                start_x = x
                drawing = True
            last_x, last_y = x, y
        if drawing and last_x is not None and start_x is not None:
            area_path.lineTo(last_x, area.bottom())
            area_path.lineTo(start_x, area.bottom())
            area_path.closeSubpath()
        grad = QLinearGradient(area.topLeft(), area.bottomLeft())
        top_c = QColor(self.color)
        top_c.setAlpha(72)
        bot_c = QColor(self.color)
        bot_c.setAlpha(6)
        grad.setColorAt(0.0, top_c)
        grad.setColorAt(1.0, bot_c)
        painter.fillPath(area_path, grad)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        glow_c = QColor(self.color)
        glow_c.setAlpha(55)
        painter.setPen(QPen(glow_c, 3.6))
        painter.drawPath(path)
        painter.setPen(QPen(self.color, 1.9))
        painter.drawPath(path)
        if last_x is not None and last_y is not None:
            last_pt = QPointF(last_x, last_y)
            halo = QColor(self.color)
            halo.setAlpha(65)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(last_pt, 5.5, 5.5)
            painter.setBrush(self.color.lighter(145))
            painter.drawEllipse(last_pt, 2.6, 2.6)


class ProcessInspector(QDialog):
    """Close requests wait for mutations; read-only work is cooperatively stopped."""
    actionFinished = Signal(object)
    diagnosticsRequested = Signal(object)

    def __init__(self, parent, identity, *, auto_start=True, journal=None):
        super().__init__(parent)
        self.identity = identity
        self.journal = Path(journal) if journal else action_journal_path()
        self.setWindowTitle(f'Shadow State — {Path(identity.executable).name} [{identity.pid}]')
        self.resize(1160, 790)
        self.setMinimumSize(860, 600)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.worker = QueryWorker(self)
        self.worker.finished.connect(self._completed)
        self._close_pending = False
        self._previous_sample = None
        self._summary = {}
        self._paused = False
        self._alive = True
        self._awaiting_tree = False
        self._reviewing = False
        self._last_details = None
        self._last_evidence = None
        self._handle_dialogs = []
        root = QVBoxLayout(self)
        header = SurfaceFrame('precision')
        header.setObjectName('panelHeader')
        head = QVBoxLayout(header)
        head.addWidget(label(f'{Path(identity.executable).name}  ·  PID {identity.pid}', kind='title'))
        head.addWidget(label(identity.executable, kind='muted', wrap=True))
        root.addWidget(header)
        controls = QHBoxLayout()
        self.refresh_button = button('Refresh inspection', self.refresh_details)
        self.pause_button = button('Pause instruments', self.toggle_pause)
        self.evidence_button = button('Verify executable', self.verify_executable)
        self.handles_button = button('Inspect handles…', self.open_handles)
        self.dump_button = button('Capture diagnostic dump…', lambda: self.diagnosticsRequested.emit(self.identity))
        self.interval = QComboBox()
        for name, value in [('0.5 s', 500), ('1 s', 1000), ('2 s', 2000), ('5 s', 5000)]:
            self.interval.addItem(name, value)
        self.interval.setCurrentIndex(1)
        self.interval.setAccessibleName('Process sampling interval')
        self.interval.currentIndexChanged.connect(lambda: self.timer.setInterval(self.interval.currentData()))
        for widget in (self.refresh_button, self.pause_button, self.interval, self.evidence_button, self.handles_button, self.dump_button):
            controls.addWidget(widget)
        controls.addStretch()
        root.addLayout(controls)
        graphs = QHBoxLayout()
        self.cpu_graph = ProcessGraph('CPU · total machine capacity', '#77e3bd', percent=True)
        self.memory_graph = ProcessGraph('Resident memory · rolling scale', '#d4bd80')
        graphs.addWidget(self.cpu_graph)
        graphs.addWidget(self.memory_graph)
        root.addLayout(graphs)
        self.status = label('Waiting for verified process metadata…', kind='eyebrow', wrap=True)
        root.addWidget(self.status)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.overview = DetailTable([('field', 'Process property'), ('value', 'Observed value')])
        self.tabs.addTab(self.overview, 'Overview')
        specs = {
            'threads': ('Threads', [('id', 'Thread ID'), ('user_time', 'User seconds'), ('system_time', 'Kernel seconds')]),
            'modules': ('Modules', [('name', 'Module'), ('address', 'Base address'), ('bytes', 'Image bytes'), ('path', 'Full path')]),
            'memory': ('Memory map', [('address', 'Base address'), ('bytes', 'Region bytes'), ('state', 'State'), ('type', 'Type'), ('protection', 'Protection')]),
            'windows': ('Windows', [('handle', 'HWND'), ('parent', 'Parent HWND'), ('thread', 'Thread ID'), ('class', 'Class'), ('title', 'Top-level caption'), ('visible', 'Visible'), ('rectangle', 'Rectangle')]),
            'files': ('Files (partial)', [('path', 'Accessible regular-file handle')]),
            'connections': ('Connections', [('local', 'Local endpoint'), ('remote', 'Remote endpoint'), ('state', 'State'), ('family', 'Family'), ('type', 'Type')]),
        }
        self.tables = {}
        for name, (title, columns) in specs.items():
            table = DetailTable(columns)
            self.tables[name] = table
            self.tabs.addTab(table, title)
        self.evidence = DetailTable([('field', 'Executable property'), ('value', 'Verified value')])
        self.evidence.model.replace([{'field': 'Verification', 'value': 'Choose Verify executable to compute SHA-256 and check cached Windows trust. No file upload or reputation request occurs.'}])
        self.tabs.addTab(self.evidence, 'Executable')
        self.reputation_button = button('Open VirusTotal hash report…', self.open_reputation_report)
        self.reputation_button.setEnabled(False)
        self.evidence.layout().addWidget(self.reputation_button)
        self.outcome = label('', kind='muted', wrap=True)
        self.outcome.setAccessibleName('Last reviewed process action outcome')
        root.addWidget(self.outcome)
        footer = QHBoxLayout()
        self.action = QComboBox()
        for name, value in [('Set priority…', 'priority'), ('Set CPU affinity…', 'affinity'),
                            ('Suspend process…', 'suspend'), ('Resume process…', 'resume'),
                            ('Terminate process…', 'terminate'), ('Terminate reviewed tree…', 'terminate_tree')]:
            self.action.addItem(name, value)
        self.action.setAccessibleName('Reviewed process action')
        self.apply_button = button('Review action…', self.review_action)
        footer.addWidget(self.action)
        footer.addWidget(self.apply_button)
        footer.addStretch()
        footer.addWidget(button('Copy view', self.copy_view))
        footer.addWidget(button('Export inspection…', self.export_inspection))
        self.close_button = button('Close', self.close)
        footer.addWidget(self.close_button)
        root.addLayout(footer)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.sample)
        if auto_start:
            self.timer.start()
            QTimer.singleShot(0, self.refresh_details)

    def has_pending_action(self):
        return self.worker.active == 'action' or any(dialog.has_pending_action() for dialog in self._handle_dialogs)

    def open_handles(self):
        from foundry_monitor.handle_panel import HandleInspector
        dialog = HandleInspector(self.identity, self)
        self._handle_dialogs.append(dialog)
        dialog.finished.connect(lambda *_: self._handle_dialogs.remove(dialog) if dialog in self._handle_dialogs else None)
        dialog.finished.connect(dialog.deleteLater)
        parent = self.parentWidget()
        if parent is not None and hasattr(parent, 'focus_pid'):
            dialog.focusPidRequested.connect(parent.focus_pid)
        dialog.show()

    def can_close(self):
        return not self.has_pending_action()

    def prepare_close(self):
        for dialog in self._handle_dialogs:
            dialog.prepare_close()

    def copy_view(self):
        view = self.tabs.currentWidget()
        if not isinstance(view, DetailTable):
            return
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter='\t', lineterminator='\n')
        writer.writerow([title for key, title in view.model.columns])
        selected = sorted({index.row() for index in view.table.selectionModel().selectedRows()})
        for row in selected or range(view.proxy.rowCount()):
            writer.writerow([cell(view.proxy.index(row, col).data()) for col in range(view.proxy.columnCount())])
        QApplication.clipboard().setText(buffer.getvalue())
        self.status.setText('Copied the selected rows, or the filtered view when no rows are selected.')

    def export_inspection(self):
        if self._last_details is None:
            self.status.setText('Refresh inspection before exporting a snapshot.')
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Export this process inspection',
            f'process-{self.identity.pid}-inspection.json', 'JSON inspection (*.json)')
        if not path:
            return
        snapshot = dict(self._last_details)
        snapshot['identity'] = {'pid': self.identity.pid, 'created': self.identity.created,
                                'executable': self.identity.executable}
        snapshot['executable_evidence'] = self._last_evidence
        snapshot['scope'] = 'Process metadata only; regular-file handles are partial. No process memory contents, environment or command-line arguments were read.'
        temporary = None
        try:
            target = Path(path)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=target.parent,
                                             prefix='.monitor-inspection-', suffix='.tmp', delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(snapshot, stream, indent=2, ensure_ascii=False)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        except Exception as error:
            self.status.setText(f'Inspection export failed: {error}')
        else:
            self.status.setText(f'Inspection snapshot saved: {path}')
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink(missing_ok=True)

    def _submit(self, name, operation):
        if self.worker.submit(name, operation):
            self.apply_button.setEnabled(False)
            self.refresh_button.setEnabled(False)
            self.evidence_button.setEnabled(False)
            return True
        return False

    def refresh_details(self):
        if self._submit('details', lambda cancel: inspect_process(self.identity, cancel)):
            self.status.setText('Inspecting threads, loader modules, memory regions and windows…')

    def sample(self):
        if not self._paused and self._alive and not self._awaiting_tree and not self._reviewing:
            self._submit('sample', lambda cancel: inspect_process(self.identity, cancel, extended=False))

    def toggle_pause(self):
        self._paused = not self._paused
        self._previous_sample = None
        self.pause_button.setText('Resume instruments' if self._paused else 'Pause instruments')
        self.status.setText('Instruments paused. The process itself was not suspended.' if self._paused else 'Instruments resumed.')

    def verify_executable(self):
        if self._submit('evidence', lambda cancel: executable_evidence(self.identity, cancel)):
            self.status.setText('Hashing the executable and verifying cached Windows trust…')

    def open_reputation_report(self):
        evidence = self._last_evidence or {}
        digest = evidence.get('sha256', '')
        if len(digest) != 64 or any(character not in '0123456789abcdefABCDEF' for character in digest):
            return
        answer = QMessageBox.question(self, 'Open the VirusTotal report?',
            'Your browser will send this verified SHA-256 hash to VirusTotal. The file will not be uploaded. '
            'A report may not exist, and any displayed verdict comes from VirusTotal.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Yes:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl('https://www.virustotal.com/gui/file/' + digest.lower()))

    def _confirm(self, title, text, details=''):
        box = QMessageBox(QMessageBox.Icon.Warning, title, text,
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, self)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if details:
            box.setDetailedText(details)
        previous = self._reviewing
        self._reviewing = True
        try:
            return box.exec() == QMessageBox.StandardButton.Yes
        finally:
            self._reviewing = previous

    def review_action(self):
        # Native modal dialogs run a nested Qt event loop. Prevent the graph
        # timer from taking the worker slot while a reviewed action is pending.
        self._reviewing = True
        try:
            self._review_action()
        finally:
            self._reviewing = False

    def _review_action(self):
        if self.worker.active or not self._alive:
            return
        action, value = self.action.currentData(), None
        if action == 'terminate_tree':
            self._awaiting_tree = True
            self._submit('tree-plan', lambda cancel: prepare_process_tree(self.identity))
            self.status.setText('Preparing the exact process generations for tree review…')
            return
        if action == 'priority':
            value, accepted = QInputDialog.getItem(self, 'Process priority', 'Choose a priority. High priority can reduce responsiveness.', list(PRIORITIES), 2, False)
            if not accepted:
                return
        if action == 'affinity':
            current = ','.join(map(str, self._summary.get('cpu_affinity') or []))
            text, accepted = QInputDialog.getText(self, 'CPU affinity',
                f'Logical processor indices, separated by commas (0–{(psutil.cpu_count() or 1) - 1}). Windows processor-group restrictions apply.', text=current)
            if not accepted:
                return
            try:
                value = [int(part.strip()) for part in text.split(',') if part.strip()]
                if not value:
                    raise ValueError()
            except ValueError:
                self.status.setText('Enter at least one numeric processor index, separated by commas.')
                return
        consequences = {'suspend': 'This pauses execution and can block work in other applications. Use Resume process to continue it, including after reopening Monitor.',
                        'resume': 'This allows the selected process to execute again.',
                        'terminate': 'Unsaved work in this process can be lost. Termination cannot be undone.',
                        'priority': 'This changes how Windows schedules the process.',
                        'affinity': 'This limits the logical processors on which the process may run.'}[action]
        if self._confirm(f'{action.replace("_", " ").capitalize()} this process?',
                f'{Path(self.identity.executable).name} [PID {self.identity.pid}]\n\n{consequences}',
                self.identity.executable + (f'\nRequested value: {value}' if value is not None else '')):
            self._start_action(action, value)

    def _start_action(self, action, value=None, plan=None):
        accepted = self._submit('action', lambda cancel: recorded_action(self.identity, action, value, self.journal, reviewed_tree=plan))
        self.status.setText('Applying the reviewed action. Closing waits for its recorded outcome…' if accepted else
                           'The action did not start because another inspection is active. Review it again when inspection finishes.')

    def _completed(self, name, result, error):
        self.apply_button.setEnabled(self._alive)
        self.refresh_button.setEnabled(True)
        self.evidence_button.setEnabled(self._alive)
        if name == 'tree-plan':
            self._awaiting_tree = False
        if error:
            self.status.setText(f'{name.capitalize()} unavailable: {error}')
            if name in ('sample', 'details'):
                self._alive = False
                self.apply_button.setEnabled(False)
                self.cpu_graph.append(None)
                self.memory_graph.append(None)
            if name == 'action':
                self.outcome.setText(error)
                self.actionFinished.emit({'state': 'failed', 'message': error})
            if self._close_pending:
                self.close()
            return
        if name in ('sample', 'details'):
            if name == 'sample' and self._paused:
                return
            self._alive = True
            self._summary = result['summary']
            self.apply_button.setEnabled(True)
            cpu = result['summary'].get('cpu_times') or {}
            total = cpu.get('user', 0) + cpu.get('system', 0) if cpu else None
            now = result['sampled_at']
            usage = None
            if self._previous_sample and total is not None:
                then, previous = self._previous_sample
                if previous is not None and total >= previous and now > then:
                    usage = min(100, (total - previous) / (now - then) / (psutil.cpu_count() or 1) * 100)
            self._previous_sample = (now, total)
            memory = result['summary'].get('memory') or {}
            self.cpu_graph.append(usage)
            self.memory_graph.append(memory['rss'] / (1024 ** 2) if memory.get('rss') is not None else None)
            values = result['summary']
            priority = values.get('priority')
            overview = [
                ('Process ID', self.identity.pid),
                ('Created', datetime.fromtimestamp(self.identity.created).astimezone().isoformat(timespec='seconds')),
                ('Executable', self.identity.executable), ('Name', values.get('name')),
                ('Owner', values.get('username')), ('State', values.get('status')),
                ('Parent process ID', values.get('parent_pid')),
                ('Priority', next((name for name, code in PRIORITIES.items() if code == priority), priority)),
                ('Logical processor affinity', ', '.join(map(str, values.get('cpu_affinity') or [])) or 'Unavailable'),
                ('Threads', values.get('threads')), ('Total handles', values.get('handles')),
                ('User CPU seconds', cpu.get('user')), ('Kernel CPU seconds', cpu.get('system')),
            ]
            labels = {'rss': 'Resident memory', 'vms': 'Virtual size', 'private': 'Private commit',
                      'pagefile': 'Pagefile usage', 'peak_wset': 'Peak working set', 'peak_pagefile': 'Peak pagefile usage',
                      'paged_pool': 'Paged kernel pool', 'nonpaged_pool': 'Nonpaged kernel pool', 'num_page_faults': 'Page faults'}
            overview += [(labels.get(key, key.replace('_', ' ').capitalize()),
                          f'{value:,}' + (' bytes' if key != 'num_page_faults' else ''))
                         for key, value in memory.items()]
            self.overview.model.replace([{'field': name, 'value': value} for name, value in overview])
            if name == 'details':
                self._last_details = result
                for key, table in self.tables.items():
                    table.model.replace(result.get(key, []))
                warnings = result['unavailable'] + result['partial']
                self.status.setText('Inspection refreshed. ' + (' · '.join(warnings) if warnings else 'Metadata is available.'))
        elif name == 'evidence':
            self._last_evidence = result
            self.reputation_button.setEnabled(True)
            facts = [('Executable', result['path']), ('File bytes', result['bytes']), ('SHA-256', result['sha256'])]
            facts += [(key.replace('_', ' ').capitalize(), value) for key, value in result['signature'].items()]
            facts += [(key, value) for key, value in result['version'].items()]
            self.evidence.model.replace([{'field': name, 'value': value} for name, value in facts])
            self.tabs.setCurrentWidget(self.evidence)
            self.status.setText('Executable verification complete. Cached trust is not a malware verdict.')
        elif name == 'tree-plan':
            details = '\n'.join(f'PID {item.pid} · created {item.created}\n{item.executable}' for item in result.members)
            if self._confirm('Terminate this reviewed process tree?',
                    f'{len(result.members)} process generation(s) will be checked again before termination. Unsaved work can be lost. New or changed descendants require another review.', details):
                self._start_action('terminate_tree', plan=result)
        elif name == 'action':
            self.status.setText(result['message'])
            self.outcome.setText(result['message'])
            self.actionFinished.emit(result)
            if result.get('action') in ('terminate', 'terminate_tree') and result.get('state') == 'completed':
                self._alive = False
                self.apply_button.setEnabled(False)
            elif not self._close_pending:
                QTimer.singleShot(0, self.refresh_details)
        if self._close_pending:
            self.close()

    def closeEvent(self, event):
        self.prepare_close()
        if self.has_pending_action():
            self._close_pending = True
            self.timer.stop()
            self.status.setText('Finishing the reviewed action and saving its outcome before closing…')
            QTimer.singleShot(100, self.close)
            event.ignore()
            return
        self.timer.stop()
        self.worker.stop()
        for dialog in list(self._handle_dialogs):
            dialog.close()
        super().closeEvent(event)

    def done(self, result):
        self.prepare_close()
        if self.has_pending_action():
            self._close_pending = True
            self.timer.stop()
            QTimer.singleShot(100, self.close)
            return
        self.timer.stop()
        self.worker.stop()
        for dialog in list(self._handle_dialogs):
            dialog.close()
        super().done(result)
