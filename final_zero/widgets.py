"""Reusable native desktop components and a single visual theme."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QPalette, QTextOption
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QScrollArea,
    QStackedWidget, QTableView, QTextEdit, QVBoxLayout, QWidget,
)

from final_zero.models import RecordModel, RecordProxy
from final_zero.materials import SurfaceFrame
from final_zero.controls import MaterialButton, MechanicalSplitter
import brand


STYLESHEET = """
QWidget { color: #edf3f4; font-family: 'Segoe UI'; font-size: 13px; }
QMainWindow, QDialog { background: #0c1218; }
QMenuBar { background: #0a1015; color: #b8c7d1; border-bottom: 1px solid #24333f; padding: 2px 6px; font-weight: 600; }
QMenuBar::item { background: transparent; padding: 5px 11px; border-radius: 4px; }
QMenuBar::item:selected { background: #182b36; color: #40d9c7; }
QMenuBar::item:pressed { background: #12222b; color: #7cecca; }
QFrame#sidebar { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #161c23,stop:1 #10151b); border-right: 1px solid #38414a; }
QFrame#card, QFrame#detail { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #27313c,stop:0.12 #202a35,stop:1 #18222d); border: 1px solid #3c4754; border-bottom: 2px solid #090e14; border-radius: 10px; }
QFrame#hero { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #2c4848,stop:0.48 #1d3439,stop:1 #18272d); border: 1px solid #58746b; border-bottom: 2px solid #0a171b; border-radius: 10px; }
QFrame#makerPlaque { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #29333d,stop:0.45 #1b242d,stop:1 #11181f); border: 1px solid #455461; border-bottom: 2px solid #070b0f; border-radius: 6px; }
QFrame#telemetryRibbon { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #112428,stop:0.35 #0f1920,stop:1 #0d151b); border: 1px solid #29414a; border-left: 3px solid #40d9c7; border-radius: 5px; }
QFrame#controlDeck { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #162129,stop:1 #0f171d); border: 1px solid #2b3b47; border-bottom: 2px solid #070c10; border-radius: 6px; }
QLabel { background: transparent; }
QLabel#muted { color: #b4c5cf; }
QLabel#eyebrow { color: #40d9c7; font-size: 11px; font-weight: 700; }
QLabel#title { font-size: 24px; font-weight: 600; }
QLabel#sectionTitle { font-size: 17px; font-weight: 600; color: #eef6fa; }
QLabel#metric { font-size: 29px; font-weight: 650; }
QPushButton { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #32404e,stop:0.15 #23303d,stop:1 #17212b); border: 1px solid #485b6d; border-bottom: 2px solid #080d13; border-radius: 5px; padding: 6px 13px; font-weight: 600; color: #e6f0f5; }
QPushButton:hover { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #3c4f61,stop:1 #223242); border-color: #40d9c7; color: #ffffff; }
QPushButton:pressed { background: #121c26; }
QPushButton:focus { border: 2px solid #40d9c7; }
QPushButton:disabled { color: #647585; background: #141c24; border-color: #24303c; }
QPushButton#primary { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #5ce6d5,stop:0.15 #38ccb9,stop:1 #209c8d); color: #051c19; border-color: #7bf0e2; border-bottom-color: #0b3b35; font-weight: 700; }
QPushButton#primary:hover { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #7cf2e4,stop:1 #32baa9); color: #041513; }
QPushButton#primary:disabled { background: #1d3635; color: #6c918e; border-color: #264543; }
QPushButton#danger { color: #ffdcd5; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #592622,stop:1 #381614); border-color: #9e4438; border-bottom-color: #1c0908; font-weight: 700; }
QPushButton#danger:hover { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #73302a,stop:1 #4a1c19); border-color: #ff694c; color: #ffffff; }
QPushButton#danger:disabled { color: #755e5c; background: #1e1719; border-color: #36282b; }
QPushButton#nav { text-align: left; background: transparent; border: 1px solid transparent; padding: 11px 14px; font-weight: 500; }
QPushButton#nav:hover { background: #1d2b3e; }
QPushButton#nav:checked { background: #254139; color: #f1fbf6; border-color: #3b6558; font-weight:600; }
QLineEdit, QPlainTextEdit, QTextEdit, QListWidget, QSpinBox, QComboBox {
 background: #091116; color: #e8f1f5; border: 1px solid #384956; border-top: 2px solid #050a0d; border-bottom: 1px solid #4a5f6e; border-radius: 5px; padding: 6px 10px; selection-background-color: #1f5452;
}
QComboBox { padding-right: 22px; font-weight: 600; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #17222b,stop:1 #0d151b); }
QComboBox:hover { border-color: #40d9c7; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right; width: 20px; border-left: 1px solid #2b3b47; background: #131d25; border-top-right-radius: 4px; border-bottom-right-radius: 4px; }
QComboBox QAbstractItemView { background: #0d151c; color: #e8f1f5; border: 1px solid #40d9c7; selection-background-color: #193d3b; selection-color: #ffffff; outline: 0; padding: 4px; }
QLineEdit:focus, QPlainTextEdit:focus, QListWidget:focus, QComboBox:focus { border-color: #40d9c7; background: #0b151b; }
QTableView { background: #0b1116; alternate-background-color: #0f171e; border: 1px solid #2a3945; border-radius: 4px; gridline-color: #1c2832; selection-background-color: #193b42; selection-color: #f3fff9; }
QTableView::item { padding: 6px 10px; border: none; }
QHeaderView::section { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #222f3a,stop:1 #162028); color: #b8c7d1; padding: 8px 10px; border: none; border-right: 1px solid #2f3e4b; border-bottom: 2px solid #081016; font-weight: 700; font-size: 12px; }
QSplitter::handle { background: #16222c; height: 6px; border-top: 1px solid #293845; border-bottom: 1px solid #080d12; }
QSplitter::handle:hover { background: #264c4a; border-color: #40d9c7; }
QProgressBar { border: none; border-radius: 3px; background: #243244; min-height: 5px; max-height: 5px; }
QProgressBar::chunk { background: #40d9c7; border-radius: 3px; }
QCheckBox { spacing: 9px; padding: 4px 0; }
QCheckBox::indicator, QTableView::indicator { width: 17px; height: 17px; border: 1px solid #71869e; border-radius: 4px; background: #182333; }
QCheckBox::indicator:checked, QTableView::indicator:checked { background: #40d9c7; border: 1px solid #d7fff1; image: url('CHECK_ICON_PATH'); }
QStatusBar { background: #0a1016; color: #9eb2c0; border-top: 1px solid #253441; font-weight: 600; padding: 2px 6px; }
QStatusBar::item { border: none; }
QMenu { background: #101922; color: #e6f0f5; border: 1px solid #384d5e; padding: 5px; }
QMenu::item { padding: 7px 22px; border-radius: 3px; }
QMenu::item:selected { background: #193e3c; color: #40d9c7; }
QMenu::item:disabled { color: #617180; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: #0a1015; width: 10px; border: none; margin: 0; }
QScrollBar::handle:vertical { background: #364754; border: 1px solid #4c6070; border-radius: 4px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: #40d9c7; border-color: #7cecca; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #0a1015; height: 10px; border: none; margin: 0; }
QScrollBar::handle:horizontal { background: #364754; border: 1px solid #4c6070; border-radius: 4px; min-width: 28px; }
QScrollBar::handle:horizontal:hover { background: #40d9c7; border-color: #7cecca; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QTextEdit#receiptPaper { background: #e6e1d2; color: #243039; border: 1px solid #b4ac95; padding: 16px; font-family: 'Consolas'; }
QTabWidget::pane { border: 1px solid #2b3b47; background: #0c1319; border-radius: 6px; top: -1px; }
QTabBar::tab { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1c2630,stop:1 #111820); color: #9ab0be; padding: 9px 18px; margin-right: 3px; border: 1px solid #2b3b47; border-bottom: none; border-top-left-radius: 5px; border-top-right-radius: 5px; font-weight: 700; }
QTabBar::tab:hover { background: #1e2d38; color: #dceaf2; border-color: #3f5666; }
QTabBar::tab:selected { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1a3536,stop:0.4 #122328,stop:1 #0c1319); color: #e8fbf8; border-color: #386b68; border-top: 2px solid #40d9c7; }
QToolTip { background: #111c26; color: #f0f7fa; border: 1px solid #40d9c7; padding: 6px 8px; }
QLabel#inspectorStatus { color:#a5efd1; background:#10251f; border:1px solid #4c7767; border-radius:3px; padding:5px 8px; font-size:11px; font-weight:600; }
QLabel#inspectorHint { color:#c4d0d5; font-size:12px; }
"""


def apply_theme(app):
    stylesheet = STYLESHEET.replace('CHECK_ICON_PATH', (brand.BRAND_DIR / 'checkmark.svg').as_posix())
    # Replacing the global style repolishes every existing widget. Reusing the
    # same theme for another native surface must not rebuild all open windows.
    if app.property('finalzeroTheme') == stylesheet and app.styleSheet() == stylesheet:
        return
    # The offscreen Windows plugin may start without the system font database.
    # Register installed Segoe and Consolas fonts for identical typography in QA renders.
    if os.name == 'nt' and not app.property('finalzeroFontsLoaded'):
        for filename in ('segoeui.ttf', 'segoeuib.ttf', 'seguisb.ttf', 'consola.ttf', 'consolab.ttf'):
            font = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts' / filename
            if font.is_file():
                QFontDatabase.addApplicationFont(str(font))
        app.setProperty('finalzeroFontsLoaded', True)
    app.setStyle('Fusion')
    palette = QPalette()
    for role, color in ((QPalette.ColorRole.Window, '#0f141e'),
                        (QPalette.ColorRole.WindowText, '#edf3fc'),
                        (QPalette.ColorRole.Base, '#151e2c'),
                        (QPalette.ColorRole.AlternateBase, '#192435'),
                        (QPalette.ColorRole.Text, '#edf3fc'),
                        (QPalette.ColorRole.Button, '#233145'),
                        (QPalette.ColorRole.ButtonText, '#edf3fc'),
                        (QPalette.ColorRole.Highlight, '#2c5355'),
                        (QPalette.ColorRole.HighlightedText, '#ffffff')):
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(stylesheet)
    app.setProperty('finalzeroTheme', stylesheet)


def label(text='', *, kind='', wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(kind)
    widget.setWordWrap(wrap)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def button(text, callback, *, kind='', tooltip=''):
    widget = MaterialButton(text)
    widget.setObjectName(kind)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.clicked.connect(callback)
    if tooltip:
        widget.setToolTip(tooltip)
    return widget


def card(title='', *, kind='card'):
    frame = SurfaceFrame('vault' if kind == 'hero' else 'graphite')
    frame.setObjectName(kind)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(10)
    if title:
        layout.addWidget(label(title, kind='sectionTitle'))
    return frame, layout


class Page(QWidget):
    def __init__(self, title, description):
        super().__init__()
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(20, 14, 20, 14)
        self.layout.setSpacing(10)
        self.page_title = title
        station = {'Programs':'cast', 'Startup':'switchboard', 'Archive & restore':'vault',
                   'Activity':'paper', 'Registry repair':'precision', 'Schedule':'instrument',
                   'Review leftover folders':'cast', 'Force remove registration':'cast',
                   'Final Zero Rewind':'vault', 'Delete archived copies':'vault',
                   'Receipt library':'paper', 'Recorded items':'paper', 'Explorer commands':'precision',
                   'Clean files':'alloy', 'Settings':'precision'}.get(title,'alloy')
        self.setProperty('station', station)
        self.header_frame = SurfaceFrame('alloy' if station == 'paper' else station)
        self.header_frame.setObjectName('panelHeader')
        self.header = QHBoxLayout(self.header_frame)
        self.header.setContentsMargins(18, 9, 14, 9)
        titles = QVBoxLayout()
        titles.setSpacing(6)
        titles.addWidget(label(title, kind='title', wrap=True))
        titles.addWidget(label(description, kind='muted', wrap=True))
        self.header.addLayout(titles, 1)
        self.layout.addWidget(self.header_frame)


class DetailText(QTextEdit):
    def __init__(self, text):
        super().__init__()
        self.setReadOnly(True)
        self.setFrameStyle(QFrame.Shape.NoFrame)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        self.setStyleSheet('background: transparent; border: none; padding: 0; color: #c4d0d7; font-family:Consolas; font-size:12px;')
        self.setPlainText(text)

    def setText(self, text):
        self.setPlainText(text)

    def text(self):
        return self.toPlainText()


class DataPage(Page):
    filtersReset = Signal()

    def __init__(self, title, description, columns, *, checkable=False, empty='Nothing here yet.'):
        super().__init__(title, description)
        self.work_frame = SurfaceFrame('graphite' if self.property('station') == 'paper' else self.property('station'))
        self.work_frame.setObjectName('moduleFrame')
        self.work_layout = QVBoxLayout(self.work_frame)
        self.work_layout.setContentsMargins(12, 12, 12, 12)
        self.work_layout.setSpacing(8)
        self.layout.addWidget(self.work_frame, 1)
        self.tool_deck = SurfaceFrame('graphite')
        self.tool_deck.setObjectName('toolDeck')
        self.tools = QHBoxLayout(self.tool_deck)
        self.tools.setContentsMargins(8, 6, 8, 6)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Search this list…')
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName(f'Search {title}')
        self.tools.addWidget(self.search, 1)
        self.work_layout.addWidget(self.tool_deck)
        self.model = RecordModel(columns, checkable=checkable, parent=self)
        self.proxy = RecordProxy(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy.setSortRole(RecordModel.SORT_ROLE)
        self.filter_timer = QTimer(self)
        self.filter_timer.setSingleShot(True)
        self.filter_timer.setInterval(120)
        self.filter_timer.timeout.connect(lambda: self.proxy.set_query(self.search.text()))
        self.search.textChanged.connect(lambda: self.filter_timer.start())
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        for index, col in enumerate(columns):
            preferred = {'name': 230, 'publisher': 160, 'version': 90, 'install_date': 110,
                         'state': 105, 'kind': 100, 'reason': 190, 'when': 160}.get(col.key, 160)
            self.table.setColumnWidth(index, 105 if col.size else preferred)
        self.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.empty = label(empty, kind='muted', wrap=True)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.table)
        self.filtered_empty = QWidget()
        filtered_layout = QVBoxLayout(self.filtered_empty)
        filtered_layout.addStretch(1)
        self.filtered_message = label('', kind='muted', wrap=True)
        self.filtered_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        filtered_layout.addWidget(self.filtered_message)
        self.clear_filter_btn = button('Clear search and filters', self.clear_filters)
        filtered_layout.addWidget(self.clear_filter_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        filtered_layout.addStretch(1)
        self.stack.addWidget(self.filtered_empty)
        inspector_title = {'Programs':'PROGRAM SERVICE', 'Startup':'STARTUP CONTROL',
                           'Archive & restore':'RECOVERY RECORD', 'Activity':'ACTION RECORD',
                           'Registry repair':'REFERENCE INSPECTOR'}.get(title, 'SELECTION INSPECTOR')
        self.detail_frame, detail_layout = card('', kind='detail')
        detail_layout.addWidget(label(inspector_title, kind='eyebrow'))
        self.detail_frame.material = 'paper' if self.property('station') == 'paper' else 'glass'
        self.detail_title = label('Select a row', kind='sectionTitle', wrap=True)
        self.detail_status = label('No selection', kind='inspectorStatus', wrap=True)
        self.detail_hint = label('', kind='inspectorHint', wrap=True)
        self.detail_body = DetailText('The full path, source, and action details will appear here.')
        station = self.property('station')
        if station == 'paper':
            self.table.setStyleSheet('QTableView {background:#e6dfce; alternate-background-color:#dad2bf; color:#303b40; selection-background-color:#c9bc97; selection-color:#19262b;} QHeaderView::section {background:#bdb39b; color:#29343b; border-bottom:2px solid #8c8069;}')
            self.detail_frame.setStyleSheet('QLabel {color:#394247;}')
            self.detail_body.setStyleSheet('background:transparent; border:none; padding:0; color:#394247; font-family:Consolas;')
        elif station in ('cast', 'switchboard', 'vault', 'precision'):
            base, alternate, header = {
                'cast':('#211e1b','#29251f','#403a30'),
                'switchboard':('#10252d','#162f38','#294651'),
                'vault':('#0e2028','#152a32','#2b3d43'),
                'precision':('#18252e','#1d2d37','#34454f'),
            }[station]
            self.table.setStyleSheet(f'QTableView {{background:{base}; alternate-background-color:{alternate};}} QHeaderView::section {{background:{header};}}')
        detail_layout.addWidget(self.detail_title)
        detail_layout.addWidget(self.detail_status)
        detail_layout.addWidget(self.detail_hint)
        detail_layout.addWidget(self.detail_body, 1)
        self.detail_actions = QVBoxLayout()
        detail_layout.addLayout(self.detail_actions)
        self.detail_scroll = QScrollArea()
        self.detail_scroll.setWidgetResizable(True)
        self.detail_scroll.setWidget(self.detail_frame)
        self.detail_scroll.setMinimumWidth(230)
        self.detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.splitter = MechanicalSplitter()
        self.display_frame = SurfaceFrame('paper' if station == 'paper' else 'glass')
        self.display_frame.setObjectName('displayWell')
        display_layout = QVBoxLayout(self.display_frame)
        display_layout.setContentsMargins(7, 7, 7, 7)
        display_layout.addWidget(self.stack)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.splitter.addWidget(self.display_frame)
        self.splitter.addWidget(self.detail_scroll)
        self.splitter.setStretchFactor(0, 4)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([740, 260])
        self.splitter.setChildrenCollapsible(False)
        self.work_layout.addWidget(self.splitter, 1)
        action_deck = SurfaceFrame('graphite')
        action_deck.setObjectName('actionDeck')
        action_layout = QVBoxLayout(action_deck)
        action_layout.setContentsMargins(8, 6, 8, 6)
        action_layout.setSpacing(4)
        self.footer = QHBoxLayout()
        self.summary = label('0 items', kind='muted')
        action_layout.addWidget(self.summary)
        self.footer.addStretch(1)
        action_layout.addLayout(self.footer)
        self.work_layout.addWidget(action_deck)
        self.model.modelReset.connect(self._empty_state)
        self.proxy.rowsInserted.connect(self._empty_state)
        self.proxy.rowsRemoved.connect(self._empty_state)
        self.proxy.modelReset.connect(self._empty_state)
        self.proxy.layoutChanged.connect(self._empty_state)
        self.search.textChanged.connect(self._empty_state)
        self.table.selectionModel().selectionChanged.connect(self._detail)
        self.context_actions = []
        self.table.doubleClicked.connect(self.inspect_selection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.open_context_menu)
        from PySide6.QtGui import QAction, QKeySequence
        inspect = QAction('Inspect selected', self.table)
        inspect.setShortcuts([QKeySequence(Qt.Key.Key_Return), QKeySequence(Qt.Key.Key_Enter)])
        inspect.triggered.connect(self.inspect_selection)
        self.table.addAction(inspect)

    def open_context_menu(self, point):
        from PySide6.QtWidgets import QApplication, QMenu
        index = self.table.indexAt(point)
        if index.isValid() and not self.table.selectionModel().isRowSelected(index.row(), index.parent()):
            self.table.selectRow(index.row())
        rows = self.selected()
        menu = QMenu(self)
        inspect = menu.addAction('Inspect details', self.inspect_selection)
        inspect.setEnabled(bool(rows))
        path = str((rows[0].get('path') or rows[0].get('src') or rows[0].get('detail') or rows[0].get('name', '')) if rows else '')
        copy = menu.addAction('Copy path or command', lambda: QApplication.clipboard().setText(path))
        copy.setEnabled(bool(path))
        if self.model.checkable:
            menu.addSeparator()
            menu.addAction('Check selected rows', lambda: self.model.check_rows([self.proxy.mapToSource(i).row() for i in self.table.selectionModel().selectedRows()]))
            menu.addAction('Clear checks', lambda: self.model.check_rows(self.model.checked, False))
        if self.context_actions:
            menu.addSeparator()
            for control in self.context_actions:
                action = menu.addAction(control.text(), control.click)
                action.setEnabled(control.isEnabled())
        menu.exec(self.table.viewport().mapToGlobal(point))

    def resizeEvent(self, event):
        if hasattr(self, 'detail_scroll'):
            self.detail_scroll.setVisible(self.width() >= 880 and bool(self.selected()))
        super().resizeEvent(event)

    def inspect_selection(self):
        self._detail()
        if self.selected():
            self.inspector = TextDialog(self, self.detail_title.text(), self.detail_body.text())
            self.inspector.show()

    def _empty_state(self, *args):
        total = self.model.rowCount()
        filtered_out = total > 0 and not self.proxy.rowCount()
        self.filtered_message.setText(f'No matching items.\n{total:,} item(s) are loaded; the current search or filters hide them.')
        self.stack.setCurrentIndex(2 if filtered_out else (1 if self.proxy.rowCount() else 0))
        self._detail()

    def clear_filters(self):
        self.search.clear()
        self.filter_timer.stop()
        self.proxy.set_query('')
        self.proxy.set_predicate(None)
        self.filtersReset.emit()
        self._empty_state()
        self.search.setFocus()

    def selected(self):
        return [self.model.rows[self.proxy.mapToSource(i).row()]
                for i in self.table.selectionModel().selectedRows()]

    def visible_source_rows(self):
        return [self.proxy.mapToSource(self.proxy.index(i, 0)).row() for i in range(self.proxy.rowCount())]

    def _detail(self, *args):
        rows = self.selected()
        self.detail_scroll.setVisible(self.width() >= 880 and bool(rows))
        if not rows:
            self.detail_title.setText('Select a row')
            self.detail_body.setText('Choose an item to inspect its paths and action details.')
            return
        row = rows[0]
        self.detail_status.setText(f'{len(rows)} selected' if len(rows) > 1 else str(row.get('state') or ('Installed program' if self.page_title == 'Programs' else 'Selected for inspection')))
        hint = {
            'Programs': 'Use the registered uninstaller first, then review leftover folders. Force removal is an advanced fallback.',
            'Startup': ('Disabling affects the next Windows startup. It does not stop an already running process.'
                        if row.get('kind') in ('registry', 'disabled') else 'This source is inspection-only here. Manage its behavior through Windows settings.'),
            'Archive & restore': ('This archived copy is available to restore.' if row.get('restorable') else 'No currently restorable copy is recorded for this item.'),
            'Activity': 'This is a record of what happened. Permanently deleted items have no Final Zero recovery copy.',
            'Registry repair': 'Only checked references are repaired. A valid registry export must be saved before removal.',
        }.get(self.page_title, 'Review the selected item before choosing an action.')
        self.detail_hint.setText(hint)
        self.detail_title.setText(str(row.get('name') or row.get('path') or row.get('src') or 'Selection'))
        fields = [('Original', 'src'), ('Path', 'path'), ('Archive', 'dest'),
                  ('Status', 'state'), ('Reason', 'reason'), ('Publisher', 'publisher'),
                  ('Version', 'version'), ('Installed', 'install_date'),
                  ('Command', 'detail'), ('Location', 'install_location'), ('Date', 'when')]
        self.detail_body.setText('\n\n'.join(f'{title}\n{row[key]}' for title, key in fields if row.get(key)))


class TextDialog(QDialog):
    def __init__(self, parent, title, text):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(820, 600)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 18)
        layout.addWidget(label(title, kind='sectionTitle'))
        self.body = QTextEdit()
        if 'receipt' in title.casefold():
            self.body.setObjectName('receiptPaper')
        self.body.setReadOnly(True)
        self.body.setPlainText(text)
        layout.addWidget(self.body, 1)
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        controls.rejected.connect(self.reject)
        layout.addWidget(controls)
