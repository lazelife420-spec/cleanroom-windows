"""Virtual table storage: no item widgets and no filesystem reads in data()."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, Signal

import main as engine

REASON_TITLES = {'zero-byte': 'Empty file', 'temp': 'Temporary file',
                 'partial-download': 'Unfinished download', 'installer/archive': 'Old installer or archive',
                 'large-file': 'Large file', 'manual-review': 'Added for review', 'duplicate': 'Duplicate content'}


@dataclass(frozen=True)
class Column:
    key: str
    title: str
    size: bool = False


class RecordModel(QAbstractTableModel):
    checkedChanged = Signal()
    SORT_ROLE = Qt.ItemDataRole.UserRole + 1

    def __init__(self, columns, *, checkable=False, parent=None):
        super().__init__(parent)
        self.columns = tuple(columns)
        self.rows = []
        self.checked = set()
        self.checkable = checkable
        self.checked_bytes = 0
        self.search_text = []
        self.sort_column = None
        self.sort_order = Qt.SortOrder.AscendingOrder

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        col = self.columns[index.column()]
        value = self.rows[index.row()].get(col.key, '')
        if role == Qt.ItemDataRole.DisplayRole:
            if col.key == 'reason':
                return REASON_TITLES.get(value, str(value or '—'))
            if col.key == 'when':
                return str(value or '—').replace('T', ' ')[:19]
            return engine.human_size(int(value or 0)) if col.size else str(value or '—')
        if role == self.SORT_ROLE:
            return int(value or 0) if col.size else str(value or '').casefold()
        if role == Qt.ItemDataRole.ToolTipRole:
            return str(self.rows[index.row()].get('path') or self.rows[index.row()].get('src') or value) if index.column() == 0 else str(value)
        if role == Qt.ItemDataRole.CheckStateRole and self.checkable and index.column() == 0:
            return Qt.CheckState.Checked if index.row() in self.checked else Qt.CheckState.Unchecked
        if role == Qt.ItemDataRole.TextAlignmentRole and col.size:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.columns[section].title
        return None

    def flags(self, index):
        flags = super().flags(index)
        if self.checkable and index.column() == 0:
            flags |= Qt.ItemFlag.ItemIsUserCheckable
        return flags

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        if not index.isValid() or not self.checkable or index.column() != 0 or role != Qt.ItemDataRole.CheckStateRole:
            return False
        row = index.row()
        selected = value in (Qt.CheckState.Checked, Qt.CheckState.Checked.value)
        before = row in self.checked
        if selected != before:
            size = int(self.rows[row].get('size') or 0)
            if selected:
                self.checked.add(row)
                self.checked_bytes += size
            else:
                self.checked.discard(row)
                self.checked_bytes -= size
            self.dataChanged.emit(index, index, [Qt.ItemDataRole.CheckStateRole])
            self.checkedChanged.emit()
        return True

    def replace(self, rows):
        self.beginResetModel()
        self.rows = list(rows)
        if self.sort_column is not None:
            self.rows.sort(key=self._sort_key, reverse=self.sort_order == Qt.SortOrder.DescendingOrder)
        self._cache_search()
        self.checked.clear()
        self.checked_bytes = 0
        self.endResetModel()
        self.checkedChanged.emit()

    def _cache_search(self):
        self.search_text = [' '.join(str(row.get(c.key, '')) for c in self.columns).casefold() for row in self.rows]

    def _sort_key(self, row):
        column = self.columns[self.sort_column]
        value = row.get(column.key, '')
        return int(value or 0) if column.size else str(value or '').casefold()

    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        if not 0 <= column < len(self.columns):
            return
        self.beginResetModel()
        self.sort_column, self.sort_order = column, order
        indices = sorted(range(len(self.rows)), key=lambda i: self._sort_key(self.rows[i]),
                         reverse=order == Qt.SortOrder.DescendingOrder)
        self.rows = [self.rows[i] for i in indices]
        self.checked = {new for new, old in enumerate(indices) if old in self.checked}
        self._cache_search()
        self.endResetModel()

    def check_rows(self, rows, checked=True):
        rows = set(rows)
        self.checked = self.checked | rows if checked else self.checked - rows
        self.checked_bytes = sum(int(self.rows[i].get('size') or 0) for i in self.checked)
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, 0), [Qt.ItemDataRole.CheckStateRole])
        self.checkedChanged.emit()

    def checked_records(self):
        return [self.rows[i] for i in sorted(self.checked)]


class RecordProxy(QSortFilterProxyModel):
    """Sort in one Python pass instead of millions of Qt/Python data calls."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.query = ''
        self.predicate = None

    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        self.sourceModel().sort(column, order)
        super().sort(-1)

    def set_query(self, text):
        self.query = text.casefold()
        self.invalidate()

    def filterAcceptsRow(self, row, parent):
        model = self.sourceModel()
        return (self.predicate is None or self.predicate(model.rows[row])) and (not self.query or self.query in model.search_text[row])

    def set_predicate(self, predicate):
        self.predicate = predicate
        self.invalidate()
