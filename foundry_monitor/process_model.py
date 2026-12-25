"""Native Qt process tree: stable identities, typed sorting and bounded rows."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import os
import time

from PySide6.QtCore import QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QStandardItem, QStandardItemModel

from foundry_monitor.visuals import brush


def identity_key(row):
    return row['pid'], row.get('created'), os.path.normcase(os.path.abspath(row['executable'])) if row.get('executable') else ''


def byte_size(value):
    if value is None:
        return 'Unavailable'
    value = float(value)
    for unit in ('B', 'KiB', 'MiB', 'GiB', 'TiB'):
        if abs(value) < 1024 or unit == 'TiB':
            return f'{value:,.1f} {unit}'
        value /= 1024


COLUMNS = (
    ('name', 'Process'), ('pid', 'PID'), ('cpu_percent', 'CPU % total'), ('rss', 'RAM'),
    ('read_bps', 'Read / s'), ('write_bps', 'Write / s'), ('status', 'State'),
    ('username', 'User'), ('num_threads', 'Threads'), ('num_handles', 'Handles'),
    ('executable', 'Executable'), ('activity', 'Activity'),
)
SORT_ROLE = Qt.ItemDataRole.UserRole + 1
KEY_ROLE = Qt.ItemDataRole.UserRole + 2
ACTIVITY_ROLE = Qt.ItemDataRole.UserRole + 3
NEW_PROCESS_ROLE = Qt.ItemDataRole.UserRole + 4
BUSY_ROLE = Qt.ItemDataRole.UserRole + 5
DISPLAY_ROLE = Qt.ItemDataRole.DisplayRole
ACCESSIBLE_TEXT_ROLE = Qt.ItemDataRole.AccessibleTextRole
USER_ROLE = Qt.ItemDataRole.UserRole
TOOLTIP_ROLE = Qt.ItemDataRole.ToolTipRole
FOREGROUND_ROLE = Qt.ItemDataRole.ForegroundRole
BACKGROUND_ROLE = Qt.ItemDataRole.BackgroundRole
ALIGNMENT_ROLE = Qt.ItemDataRole.TextAlignmentRole
DATA_ROLES = frozenset((DISPLAY_ROLE, ACCESSIBLE_TEXT_ROLE, USER_ROLE, TOOLTIP_ROLE, FOREGROUND_ROLE,
                       BACKGROUND_ROLE, ALIGNMENT_ROLE, SORT_ROLE, KEY_ROLE,
                       ACTIVITY_ROLE, NEW_PROCESS_ROLE, BUSY_ROLE))
CHANGED_ROLES = [DISPLAY_ROLE, ACCESSIBLE_TEXT_ROLE, USER_ROLE, TOOLTIP_ROLE, FOREGROUND_ROLE,
                 BACKGROUND_ROLE, SORT_ROLE, ACTIVITY_ROLE, NEW_PROCESS_ROLE, BUSY_ROLE]


NUMERIC = frozenset(('pid', 'cpu_percent', 'rss', 'read_bps', 'write_bps', 'num_threads', 'num_handles'))
ACTIVITY_LABELS = {'active': 'Active', 'idle': 'Idle', 'suspended': 'Suspended', 'unavailable': 'Unavailable'}
ACTIVITY_TONES = {'active': 'active', 'idle': 'idle', 'suspended': 'paused', 'unavailable': 'unavailable'}
ACTIVITY_FILTERS = frozenset((*ACTIVITY_LABELS, 'all', 'busy', 'new'))
ACTIVE_CPU_PERCENT = 0.1
ACTIVE_IO_BPS = 4096
BUSY_CPU_PERCENT = 10
NEW_PROCESS_SECONDS = 5.0
ACTIVITY_EXPLANATION = (
    'Activity describes the sampled interval, separately from the Windows state. '
    'Active: CPU at least 0.1% of all logical CPUs or combined read/write I/O at least 4 KiB/s. '
    'Idle: all three readings are available and below those thresholds. '
    'Suspended follows the Windows stopped/suspended state. '
    'Unavailable means activity cannot yet be determined; it does not mean idle.')


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def activity_for(row):
    """Classify observed work, never infer it just from Windows 'running'."""
    if str(row.get('status') or '').casefold() in ('stopped', 'suspended'):
        return 'suspended'
    if row.get('pid') == 0:
        return 'idle' if _number(row.get('cpu_idle_percent')) is not None else 'unavailable'
    cpu, read, write = (_number(row.get(name)) for name in ('cpu_percent', 'read_bps', 'write_bps'))
    if ((cpu is not None and cpu >= ACTIVE_CPU_PERCENT) or
            (read or 0) + (write or 0) >= ACTIVE_IO_BPS):
        return 'active'
    return 'idle' if all(value is not None for value in (cpu, read, write)) else 'unavailable'


def _cpu_tone(row, value):
    if row.get('pid') == 0:
        return 'idle' if _number(row.get('cpu_idle_percent')) is not None else 'unavailable'
    if value is None:
        return 'unavailable'
    return ('danger' if value >= 25 else 'warning' if value >= BUSY_CPU_PERCENT
            else 'active' if value >= ACTIVE_CPU_PERCENT else 'idle')


@dataclass(eq=False)
class Node:
    row: dict = field(default_factory=dict)
    parent: Node | None = None
    children: list = field(default_factory=list)
    position: int = 0
    items: list = field(default_factory=list)
    values: list = field(default_factory=list)


def cell_values(row, name, key):
    value = row.get(name)
    if name in ('cpu_percent', 'rss', 'read_bps', 'write_bps'):
        value = _number(value)
    activity = row.get('activity', 'unavailable')
    foreground = background = None
    tooltip = str(value) if value is not None else 'Windows did not provide this value.'
    if name in ('username', 'executable') and row.get('metadata_state') == 'pending':
        rendered = 'Identity warming…'
    elif name == 'cpu_percent':
        rendered = (f"{row['cpu_idle_percent']:.2f}% idle" if _number(row.get('cpu_idle_percent')) is not None
                    else f'{value:.2f}' if value is not None else '—')
        tone = _cpu_tone(row, value)
        foreground = brush(tone)
        background = brush(tone, background=True) if tone in ('warning', 'danger') else None
        tooltip = ('Share of all logical CPUs during the sampled interval. The first sample and unavailable counters '
                   'have no reading. Amber starts at 10%; coral at 25%. These indicate CPU usage, not danger. '
                   'The System Idle Process reports unused CPU time and is never classified as busy.')
    elif name in ('rss', 'read_bps', 'write_bps'):
        rendered = byte_size(value) if value is not None else '—'
        threshold = 256 * 2**20 if name == 'rss' else ACTIVE_IO_BPS
        foreground = brush('unavailable' if value is None else 'info' if value >= threshold else 'idle')
        emphasis = 2**30 if name == 'rss' else 2**20
        background = brush('info', background=True) if value is not None and value >= emphasis else None
        tooltip = ('Resident working-set bytes. Blue emphasizes amount, not memory pressure or danger.' if name == 'rss'
                   else 'Bytes per second during the sampled interval. Blue emphasizes throughput, not device saturation or danger.')
    elif name == 'activity':
        rendered = ACTIVITY_LABELS[activity] + (' · New' if row.get('activity_new') else '')
        foreground = brush(ACTIVITY_TONES[activity])
        background = brush(ACTIVITY_TONES[activity], background=True)
        tooltip = ACTIVITY_EXPLANATION
        if row.get('activity_new'):
            tooltip += ' New means first observed within five seconds after the initial inventory, not proof of its start time.'
    else:
        rendered = str(value) if value is not None and value != '' else 'Unavailable'
        if name == 'name':
            foreground = brush('new' if row.get('activity_new') else ACTIVITY_TONES[activity])
            background = brush('new', background=True) if row.get('activity_new') else None
        elif name == 'status':
            foreground = brush('paused' if activity == 'suspended' else 'idle' if value else 'unavailable')
            tooltip = 'Windows-reported process state. Running does not establish sampled CPU or I/O activity.'
    return {
        DISPLAY_ROLE: rendered, ACCESSIBLE_TEXT_ROLE: rendered,
        SORT_ROLE: (-1 if value is None else value) if name in NUMERIC else str(value or '').casefold(),
        USER_ROLE: row, KEY_ROLE: key,
        TOOLTIP_ROLE: tooltip, FOREGROUND_ROLE: foreground, BACKGROUND_ROLE: background,
        ACTIVITY_ROLE: activity, NEW_PROCESS_ROLE: bool(row.get('activity_new')),
        BUSY_ROLE: bool(row.get('activity_busy')),
        ALIGNMENT_ROLE: int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter) if name in NUMERIC else None,
    }


class ProcessModel(QStandardItemModel):
    """Keep stable native rows while Python delivers one bounded telemetry frame.

    Do not override index/data/parent/rowCount: accessibility and painting must
    read QStandardItemModel's C++ storage without crossing into Python.
    """
    batchChanged = Signal()

    def __init__(self, parent=None, *, clock=time.monotonic):
        super().__init__(0, len(COLUMNS), parent)
        self.setHorizontalHeaderLabels([title for _, title in COLUMNS])
        self.root, self.nodes, self.tree, self._topology = Node(), {}, True, None
        self._clock = clock
        self._has_baseline = False
        self._observed, self._new_until = {}, {}
        self._activity_counts = dict.fromkeys(ACTIVITY_FILTERS, 0)

    def activity_counts(self):
        """Counts of live rows; busy/new overlap activity classes, never add them."""
        return dict(self._activity_counts)

    def _decorate_records(self, records):
        now = self._clock()
        observed, new_until = {}, {}
        counts = dict.fromkeys(ACTIVITY_FILTERS, 0)
        for pid, row in records.items():
            generation = row.get('created')
            previous = self._observed.get(pid)
            # Metadata warming can supply a previously unknown creation time.
            # Only two known, different generations establish PID reuse here.
            added = pid not in self._observed or (generation is not None and previous is not None and generation != previous)
            until = now + NEW_PROCESS_SECONDS if self._has_baseline and added else self._new_until.get(pid, 0)
            if until > now:
                new_until[pid] = until
            observed[pid] = generation if generation is not None else previous
            row['activity'] = activity_for(row)
            row['activity_new'] = until > now
            cpu = _number(row.get('cpu_percent'))
            row['activity_busy'] = row['activity'] == 'active' and cpu is not None and cpu >= BUSY_CPU_PERCENT
            counts[row['activity']] += 1
            counts['new'] += row['activity_new']
            counts['busy'] += row['activity_busy']
        counts['all'] = len(records)
        self._observed, self._new_until, self._activity_counts = observed, new_until, counts
        self._has_baseline = self._has_baseline or bool(records)

    def index_for_key(self, key):
        node = self.nodes.get(tuple(key))
        return node.items[0].index() if node is not None else QModelIndex()

    def _parent_item(self, node):
        return self.invisibleRootItem() if node is self.root else node.items[0]

    def _new_node(self, row):
        node = Node(row=row)
        key = identity_key(row)
        for name, _ in COLUMNS:
            item = QStandardItem()
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            values = cell_values(row, name, key)
            for role, value in values.items():
                if value is not None:
                    item.setData(value, role)
            node.items.append(item)
            node.values.append(values)
        return node

    def _patch_topology(self, records, parents):
        keys = {pid: identity_key(row) for pid, row in records.items()}
        survivors = set(self.nodes).intersection(keys.values())
        for key in survivors:
            node = self.nodes[key]
            previous = identity_key(node.parent.row) if node.parent is not self.root else None
            if previous != keys.get(parents[node.row['pid']]):
                return False
        for parent in (self.root, *(self.nodes[key] for key in survivors)):
            indices = [index for index, node in enumerate(parent.children) if identity_key(node.row) not in survivors]
            while indices:
                end = start = indices.pop()
                while indices and indices[-1] == start - 1:
                    start = indices.pop()
                self._parent_item(parent).removeRows(start, end - start + 1)
                del parent.children[start:end + 1]
                for position in range(start, len(parent.children)):
                    parent.children[position].position = position
        self.nodes = {key: node for key, node in self.nodes.items() if key in survivors}
        new_nodes = {pid: self._new_node(records[pid]) for pid, key in keys.items() if key not in survivors}
        tops = []
        for pid, node in sorted(new_nodes.items()):
            parent = new_nodes.get(parents[pid])
            if parent is not None:
                node.parent, node.position = parent, len(parent.children)
                parent.children.append(node)
                parent.items[0].appendRow(node.items)
            else:
                tops.append((pid, node))
        self.nodes.update({keys[pid]: node for pid, node in new_nodes.items()})
        by_pid = {node.row['pid']: node for node in self.nodes.values()}
        for pid, node in tops:
            parent = by_pid.get(parents[pid], self.root)
            position = next((index for index, child in enumerate(parent.children) if child.row['pid'] > pid), len(parent.children))
            node.parent = parent
            parent.children.insert(position, node)
            for index in range(position, len(parent.children)):
                parent.children[index].position = index
            self._parent_item(parent).insertRow(position, node.items)
        return True

    def _update_rows(self, records):
        dirty = set()
        previous = self.blockSignals(True)
        try:
            for row in records.values():
                key = identity_key(row)
                node = self.nodes[key]
                if node.row == row:
                    continue
                node.row = row
                dirty.add(node)
                for index, (name, _) in enumerate(COLUMNS):
                    values = cell_values(row, name, key)
                    for role, value in values.items():
                        if node.values[index].get(role) != value:
                            node.items[index].setData(value, role)
                    node.values[index] = values
        finally:
            self.blockSignals(previous)
        for parent in (self.root, *self.nodes.values()):
            positions = [index for index, node in enumerate(parent.children) if node in dirty]
            if positions:
                self.dataChanged.emit(parent.children[positions[0]].items[0].index(),
                    parent.children[positions[-1]].items[-1].index(), CHANGED_ROLES)

    def set_records(self, rows, *, tree=True):
        records = {int(row['pid']): dict(row) for row in rows[:10_000]}
        self._decorate_records(records)
        parents = {}
        for pid, row in records.items():
            candidate = records.get(row.get('ppid')) if tree else None
            if (not candidate or candidate['pid'] == pid or not candidate.get('created') or
                    not row.get('created') or candidate['created'] > row['created']):
                parents[pid] = None
                continue
            seen, ancestor = {pid}, candidate
            for _ in range(64):
                if ancestor['pid'] in seen:
                    candidate = None
                    break
                seen.add(ancestor['pid'])
                ancestor = records.get(ancestor.get('ppid'))
                if ancestor is None:
                    break
            else:
                candidate = None
            parents[pid] = candidate['pid'] if candidate else None
        topology = tuple((identity_key(row), parents[pid]) for pid, row in sorted(records.items()))
        self.tree = bool(tree)
        if topology == self._topology or (self._topology is not None and self._patch_topology(records, parents)):
            self._update_rows(records)
            self._topology = topology
            self.batchChanged.emit()
            return False
        # Keep the native columns/header alive across a generation reset.
        # clear() temporarily removes them and loses hidden columns and widths.
        # The outer reset is the only public transaction; native row mutations
        # still manage their own internal indexes with signals briefly blocked.
        self.beginResetModel()
        previous = self.blockSignals(True)
        try:
            self.removeRows(0, self.rowCount())
            self.root = Node()
            self.nodes = {identity_key(row): self._new_node(row) for row in records.values()}
            by_pid = {node.row['pid']: node for node in self.nodes.values()}
            for pid in sorted(records):
                node = by_pid[pid]
                parent = by_pid.get(parents[pid], self.root)
                node.parent, node.position = parent, len(parent.children)
                parent.children.append(node)
                if parent is not self.root:
                    parent.items[0].appendRow(node.items)
            for node in self.root.children:
                self.invisibleRootItem().appendRow(node.items)
        finally:
            self.blockSignals(previous)
            self.endResetModel()
        self._topology = topology
        self.batchChanged.emit()
        return True


class ProcessFilter(QSortFilterProxyModel):
    def __init__(self, parent=None, *, sort_locked=False):
        super().__init__(parent)
        self.query = ''
        self.activity = 'all'
        self.sort_locked = bool(sort_locked)
        self.setSortRole(SORT_ROLE)
        self.setRecursiveFilteringEnabled(True)
        self.setAutoAcceptChildRows(False)
        # A telemetry frame may update many sibling groups. Re-sorting and
        # recursively filtering after each dataChanged multiplies Qt callbacks.
        # Invalidate once when the entire coherent frame has been delivered;
        # when sort_locked is enabled, preserve visible row positions across live
        # ticks by re-evaluating filter predicates without re-sorting.
        self.setDynamicSortFilter(False)

    def setSourceModel(self, model):
        previous = self.sourceModel()
        if isinstance(previous, ProcessModel):
            try:
                previous.batchChanged.disconnect(self._on_batch_changed)
            except (RuntimeError, TypeError):
                pass
        super().setSourceModel(model)
        if isinstance(model, ProcessModel):
            model.batchChanged.connect(self._on_batch_changed)

    def _on_batch_changed(self):
        if self.sort_locked:
            if hasattr(self, 'beginFilterChange') and hasattr(self, 'endFilterChange'):
                self.beginFilterChange()
                self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
            else:
                self.invalidateFilter()
        else:
            self.invalidate()

    def set_sort_locked(self, locked):
        locked = bool(locked)
        if self.sort_locked == locked:
            return
        self.sort_locked = locked
        if not locked:
            self.invalidate()

    def resync_sort(self):
        self.invalidate()

    def set_query(self, text):
        self.query = str(text).strip().casefold()
        self._on_batch_changed()

    def set_activity(self, activity):
        activity = str(activity).strip().casefold() or 'all'
        if activity not in ACTIVITY_FILTERS:
            raise ValueError('Unknown process activity filter.')
        if activity != self.activity:
            self.activity = activity
            self._on_batch_changed()

    def matches_row(self, row):
        """Direct match only; Qt separately retains matching descendants' parents."""
        if self.activity == 'new' and not row.get('activity_new'):
            return False
        if self.activity == 'busy' and not row.get('activity_busy'):
            return False
        if self.activity in ACTIVITY_LABELS and row.get('activity') != self.activity:
            return False
        if not self.query:
            return True
        if self.query.startswith('pid:'):
            return str(row['pid']) == self.query[4:].strip()
        return self.query in ' '.join(str(row.get(key) or '') for key in ('name', 'pid', 'executable', 'username')).casefold()

    def filterAcceptsRow(self, source_row, source_parent):
        if not self.query and self.activity == 'all':
            return True
        index = self.sourceModel().index(source_row, 0, source_parent)
        if self.activity != 'all':
            matches = (index.data(NEW_PROCESS_ROLE) if self.activity == 'new' else
                       index.data(BUSY_ROLE) if self.activity == 'busy' else
                       index.data(ACTIVITY_ROLE) == self.activity)
            if not matches:
                return False
        if not self.query:
            return True
        row = index.data(USER_ROLE)
        return self.matches_row(row)
