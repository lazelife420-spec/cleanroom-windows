"""One native chassis: incremental process view, shared telemetry and Windows tools."""
from __future__ import annotations

import base64
import json
import math
import os
import sys
from pathlib import Path
import time
from uuid import uuid4

from PySide6.QtCore import QByteArray, QItemSelectionModel, QModelIndex, QTimer, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence, QPixmap, QStandardItemModel
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QComboBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QSizePolicy, QTabWidget, QToolButton, QTreeView, QVBoxLayout,
)

import brand
from final_zero.controls import MechanicalSplitter, StatusLamp
from final_zero.materials import MakerPlaque, SurfaceFrame
from final_zero.widgets import apply_theme, button, label
from foundry_monitor import VERSION
from foundry_monitor.backend import ProcessIdentity, ProcessSampler, find_file_users, normalized_executable
from foundry_monitor.process_model import COLUMNS, ProcessFilter, ProcessModel, byte_size, identity_key
from foundry_monitor.replay import ReplayBuffer, SYSTEM_FIELDS, prepare_process
from foundry_monitor.replay_diff import ProcessGenerationKey
from foundry_monitor.trace_lock import TRACE_EXITED, TRACE_LOCKED, TRACE_PID_REUSED, TRACE_STANDBY, TraceLockController
from foundry_monitor.profile import profile_dir as canonical_profile_dir
from foundry_monitor.recording import SessionRecorder, export_records
from foundry_monitor.worker import QueryWorker
from foundry_monitor.visuals import TelemetryBarWidget, percent_tone, set_tone, style_filter_button, style_view

size = byte_size


class MonitorWindow(QMainWindow):
    def __init__(self, *, sampler=None, focus_exe=None, enable_tray=True, profile_dir=None, enable_replay=True):
        super().__init__()
        qapp = QApplication.instance()
        if qapp is not None:
            apply_theme(qapp)
        self.setWindowTitle('Shadow State — The Proof Foundry')
        icon_path = brand.BRAND_DIR / 'shadow-state-icon.ico'
        if not icon_path.is_file():
            icon_path = brand.BRAND_DIR / 'foundry-monitor-icon.ico'
        self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1280, 820)
        self.setMinimumSize(900, 580)
        self.profile = Path(profile_dir) if profile_dir else canonical_profile_dir()
        if sampler is None and sys.platform == 'win32':
            from foundry_monitor.windows_processes import WindowsProcessSampler
            sampler = WindowsProcessSampler()
        self.sampler = sampler or ProcessSampler()
        self.worker = QueryWorker(self)
        self.worker.finished.connect(self._completed)
        self.io_worker = QueryWorker(self)
        self.io_worker.finished.connect(self._completed)
        self.rows, self.by_identity, self._dialogs = [], {}, []
        self.last_sample = None
        self.last_error = ''
        self.paused = False
        self.enable_replay = bool(enable_replay)
        self._manual_process_refresh = False
        self._process_view_dirty = False
        self.replay = ReplayBuffer() if self.enable_replay else None
        self.replay_worker = QueryWorker(self) if self.enable_replay else None
        if self.replay_worker is not None:
            self.replay_worker.finished.connect(self._replay_completed)
        self.overview = None
        self.replay_errors = {'system': '', 'process': ''}
        self.replay_io_error = ''
        self.focus_exe = normalized_executable(focus_exe) if focus_exe else ''
        self._focus_applied = False
        self._focus_pid = None
        self._explicit_quit = self._closing = False
        self._shutdown_complete = False
        self.recorder = None
        self._record_reported = False
        self._selection_to_restore = None
        self._expanded_to_restore = []
        self._detail_mode = 'selection'
        root = SurfaceFrame('instrument')
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 12, 14, 8)
        header = SurfaceFrame('precision')
        heading = QHBoxLayout(header)
        heading.setContentsMargins(10, 6, 12, 6)
        heading.setSpacing(6)
        emblem_path = brand.BRAND_DIR / 'shadow-state-emblem-32.png'
        if emblem_path.is_file():
            self.emblem_label = QLabel()
            self.emblem_label.setFixedSize(34, 34)
            self.emblem_label.setStyleSheet(
                'background: #091016; border: 1px solid #384b58; border-radius: 6px; padding: 2px;'
            )
            self.emblem_label.setPixmap(QPixmap(str(emblem_path)))
            self.emblem_label.setScaledContents(True)
            heading.addWidget(self.emblem_label)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title_label = label('SHADOW STATE', kind='title')
        title_label.setMinimumWidth(128)
        title_label.setStyleSheet('color: #E6F0F5; font-size: 15px; font-weight: 800; padding-right: 2px;')
        title_row.addWidget(title_label)
        tagline_pill = label('NOTHING RUNS UNSEEN', kind='eyebrow')
        tagline_pill.setMinimumWidth(134)
        tagline_pill.setStyleSheet(
            'background: #0d2625; color: #40D9C7; border: 1px solid #266962;'
            ' border-radius: 3px; padding: 2px 6px; font-size: 9px; font-weight: 800;'
        )
        title_row.addWidget(tagline_pill)
        title_row.addStretch()
        titles.addLayout(title_row)
        subtitle_label = label('PROCESS & HARDWARE FORENSICS · THE PROOF FOUNDRY', kind='muted')
        subtitle_label.setStyleSheet('color: #8296A4; font-size: 9.5px; font-weight: 700;')
        titles.addWidget(subtitle_label)
        heading.addLayout(titles)
        heading.addStretch()
        self.header_readings = label('WAITING', kind='eyebrow')
        self.header_readings.setStyleSheet(
            'color: #40D9C7; background: #0b161b; border: 1px solid #28404b;'
            ' border-radius: 4px; padding: 3px 8px; font-size: 10.5px; font-weight: 800;'
        )
        heading.addWidget(self.header_readings)
        self.cpu_reading = QToolButton()
        self.cpu_reading.setText('CPU —')
        self.cpu_reading.setMinimumWidth(68)
        self.cpu_reading.setToolTip('Open CPU cores. Colors show total utilization: amber ≥70%, coral ≥90%.')
        self.cpu_reading.clicked.connect(lambda: self._open_performance(1))
        self.ram_reading = QToolButton()
        self.ram_reading.setText('RAM —')
        self.ram_reading.setMinimumWidth(68)
        self.ram_reading.setToolTip('Open memory overview. Colors show physical RAM use: amber ≥70%, coral ≥90%.')
        self.ram_reading.clicked.connect(lambda: self._open_performance(0))
        self.disk_reading = QToolButton()
        self.disk_reading.setText('DISK —')
        self.disk_reading.setMinimumWidth(84)
        self.disk_reading.setToolTip('Open disk instruments. Shows combined read/write transfer rate.')
        self.disk_reading.clicked.connect(lambda: self._open_performance(2))
        self.net_reading = QToolButton()
        self.net_reading.setText('NET —')
        self.net_reading.setMinimumWidth(84)
        self.net_reading.setToolTip('Open network instruments. Shows combined receive/send transfer rate.')
        self.net_reading.clicked.connect(lambda: self._open_performance(3))
        for reading in (self.cpu_reading, self.ram_reading, self.disk_reading, self.net_reading):
            reading.setCursor(Qt.CursorShape.PointingHandCursor)
            reading.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            set_tone(reading, 'unavailable', badge=True)
            heading.addWidget(reading)
        version_badge = label(f'v{VERSION}', kind='eyebrow')
        version_badge.setStyleSheet(
            'color: #9BB0BD; background: #101921; border: 1px solid #2B3B47;'
            ' border-radius: 4px; padding: 3px 7px; font-size: 10px; font-weight: 700;'
        )
        heading.addWidget(version_badge)
        self.status_lamp = StatusLamp(self)
        heading.addWidget(self.status_lamp)
        layout.addWidget(header)
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName('Monitor workspaces')
        self.tabs.currentChanged.connect(self._tab_changed)
        layout.addWidget(self.tabs, 1)
        self.process_page = SurfaceFrame('instrument')
        process_page = self.process_page
        process_page.setProperty('station', 'instrument')
        process_layout = QVBoxLayout(process_page)
        process_layout.setContentsMargins(10, 8, 10, 8)
        process_layout.setSpacing(6)
        deck = QFrame()
        deck.setObjectName('controlDeck')
        deck_layout = QVBoxLayout(deck)
        deck_layout.setContentsMargins(8, 6, 8, 6)
        deck_layout.setSpacing(5)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText('Filter name, PID, user or executable · pid:123 for exact PID')
        self.search.setAccessibleName('Filter processes')
        self.search.setClearButtonEnabled(True)
        controls.addWidget(self.search, 1)
        self.layout_mode = QComboBox()
        self.layout_mode.addItems(['Process tree', 'Flat list'])
        self.layout_mode.setAccessibleName('Process layout')
        controls.addWidget(self.layout_mode)
        self.interval = QComboBox()
        self.interval.setAccessibleName('Process sampling interval')
        for text, value in [('0.5 seconds', 500), ('1 second', 1000), ('2 seconds', 2000), ('5 seconds', 5000)]:
            self.interval.addItem(text, value)
        self.interval.setCurrentIndex(1)
        controls.addWidget(self.interval)
        self.pause_button = button('Pause', self.toggle_pause)
        controls.addWidget(self.pause_button)
        controls.addWidget(button('Refresh', lambda: self.refresh(force=True)))
        self.sort_lock_button = button('Order: Locked', self.toggle_sort_lock)
        self.sort_lock_button.setToolTip('Keep row positions stable while live values update; click column headers or Re-sort to reorder.')
        controls.addWidget(self.sort_lock_button)
        self.resync_sort_button = button('Re-sort', self.resync_process_sort)
        self.resync_sort_button.setToolTip('Re-apply the active column sort order once.')
        controls.addWidget(self.resync_sort_button)
        deck_layout.addLayout(controls)
        filters = QHBoxLayout()
        filters.setSpacing(6)
        self.activity_buttons = {}
        self.activity_group = QButtonGroup(self)
        self.activity_group.setExclusive(True)
        for key, title, tone, hint in (
            ('all', 'All', 'info', 'Show every process in the sampled inventory.'),
            ('active', 'Working', 'active', 'Measured CPU ≥0.1% total or combined I/O ≥4 KiB/s. Running alone does not mean working.'),
            ('busy', 'Heavy CPU', 'warning', 'CPU ≥10% of the whole machine. High usage does not imply an unsafe process.'),
            ('suspended', 'Suspended', 'paused', 'Windows reports a stopped or suspended process.'),
            ('new', 'New', 'new', 'Newly observed in the last five seconds after the first inventory. This is not a launch-time claim.'),
            ('unavailable', 'Unknown', 'unavailable', 'Not enough counter data to classify activity; wait for a baseline or inspect the process.'),
        ):
            control = QToolButton()
            control.setText(title)
            control.setCheckable(True)
            control.setChecked(key == 'all')
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            control.setToolTip(hint + ' Counts cover the whole sample; text search is combined with the chosen filter.')
            control.setAccessibleName(title + ' process filter')
            control.setProperty('filterTitle', title)
            style_filter_button(control, tone)
            control.clicked.connect(lambda checked=False, activity=key: self._filter_activity(activity))
            self.activity_group.addButton(control)
            self.activity_buttons[key] = control
            filters.addWidget(control)
        filters.addStretch()
        deck_layout.addLayout(filters)
        process_layout.addWidget(deck)

        ribbon = QFrame()
        ribbon.setObjectName('telemetryRibbon')
        ribbon_layout = QHBoxLayout(ribbon)
        ribbon_layout.setContentsMargins(10, 5, 10, 5)
        ribbon_layout.setSpacing(12)
        self.instrument_status = label('Waiting for the first sample…', kind='eyebrow')
        ribbon_layout.addWidget(self.instrument_status, 1)
        self.top_consumers = label('TOP · awaiting telemetry', kind='muted')
        self.top_consumers.setStyleSheet(
            'color: #8ce3d7; background: #081218; border: 1px solid #1f3542;'
            ' border-radius: 4px; padding: 2px 9px; font-size: 11px; font-weight: 700;'
        )
        ribbon_layout.addWidget(self.top_consumers)
        self.process_count = label('No inventory yet', kind='muted')
        self.process_count.setStyleSheet('color: #B8C9D4; font-size: 11.5px; font-weight: 600;')
        ribbon_layout.addWidget(self.process_count)
        process_layout.addWidget(ribbon)

        self.splitter = MechanicalSplitter()
        self.splitter.setOrientation(Qt.Orientation.Vertical)
        self.model = ProcessModel(self)
        self.trace_lock = TraceLockController()
        self.proxy = ProcessFilter(self, sort_locked=True)
        self.proxy.setSourceModel(self.model)
        self.model.modelAboutToBeReset.connect(self._remember_selection)
        self.processes = QTreeView()
        self.processes.setAccessibleName('Live processes')
        self.processes.setModel(self.proxy)
        self.processes.setUniformRowHeights(True)
        self.processes.setMinimumHeight(88)
        self.processes.setAlternatingRowColors(True)
        style_view(self.processes)
        self.processes.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.processes.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.processes.setSortingEnabled(True)
        self.processes.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        self.processes.header().sortIndicatorChanged.connect(lambda *_: self.proxy.resync_sort())
        self.processes.header().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, width in enumerate((220, 75, 95, 110, 105, 105, 100, 160, 75, 75, 360, 155)):
            self.processes.setColumnWidth(column, width)
        if len(COLUMNS) > 11:
            self.processes.header().moveSection(self.processes.header().visualIndex(11), 1)
        self.processes.header().setStretchLastSection(True)
        for column in (7, 8, 9):
            self.processes.setColumnHidden(column, True)
        self.processes.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.processes.customContextMenuRequested.connect(self._process_menu)
        self.processes.doubleClicked.connect(lambda *_: self.inspect_selected())
        self.processes.selectionModel().selectionChanged.connect(self._new_selection)
        self.splitter.addWidget(self.processes)

        self.forensic_deck = SurfaceFrame('glass')
        self.forensic_deck.setObjectName('metricWell')
        self.forensic_deck.setMinimumHeight(90)
        self.forensic_deck.setMaximumHeight(130)
        forensic_layout = QHBoxLayout(self.forensic_deck)
        forensic_layout.setContentsMargins(8, 5, 8, 5)
        forensic_layout.setSpacing(10)

        bay1 = QFrame()
        bay1.setMinimumWidth(220)
        bay1.setMaximumWidth(285)
        bay1.setStyleSheet('QFrame { background: #080f14; border: 1px solid #22323e; border-radius: 5px; }')
        bay1_layout = QVBoxLayout(bay1)
        bay1_layout.setContentsMargins(9, 5, 9, 5)
        bay1_layout.setSpacing(2)
        bay1_top = QHBoxLayout()
        bay1_top.setSpacing(6)
        self.forensic_header = label('TARGET IDENTITY', kind='eyebrow')
        self.forensic_header.setStyleSheet('border: none; background: transparent; color: #7e95a4; font-size: 9.5px; font-weight: 800;')
        self.forensic_badge = label('STANDBY', kind='eyebrow')
        self.forensic_badge.setMinimumWidth(78)
        self.forensic_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        set_tone(self.forensic_badge, 'unavailable', badge=True)
        bay1_top.addWidget(self.forensic_header, 1)
        bay1_top.addWidget(self.forensic_badge)
        bay1_layout.addLayout(bay1_top)
        self.forensic_title = label('No target locked', kind='sectionTitle')
        self.forensic_title.setStyleSheet('border: none; background: transparent; color: #e8f1f6; font-size: 12.5px; font-weight: 800;')
        bay1_layout.addWidget(self.forensic_title)
        self.forensic_lineage = label('Select any process row to engage live hardware & lineage telemetry.', kind='muted', wrap=True)
        self.forensic_lineage.setStyleSheet('border: none; background: transparent; color: #9ab0be; font-size: 10.5px;')
        bay1_layout.addWidget(self.forensic_lineage, 1)
        forensic_layout.addWidget(bay1)

        bay2 = QFrame()
        bay2.setMinimumWidth(265)
        bay2.setMaximumWidth(350)
        bay2.setStyleSheet('QFrame { background: #080f14; border: 1px solid #22323e; border-radius: 5px; }')
        bay2_layout = QVBoxLayout(bay2)
        bay2_layout.setContentsMargins(9, 5, 9, 5)
        bay2_layout.setSpacing(2)
        bay2_title = label('LIVE RESOURCE GAUGES', kind='eyebrow')
        bay2_title.setStyleSheet('border: none; background: transparent; color: #7e95a4; font-size: 9.5px; font-weight: 800;')
        bay2_layout.addWidget(bay2_title)
        gauge_grid = QGridLayout()
        gauge_grid.setContentsMargins(0, 0, 0, 0)
        gauge_grid.setHorizontalSpacing(10)
        gauge_grid.setVerticalSpacing(2)
        self.gauge_cpu = TelemetryBarWidget('CPU', '—', 0.0, 'unavailable')
        self.gauge_ram = TelemetryBarWidget('RAM', '—', 0.0, 'unavailable')
        self.gauge_io = TelemetryBarWidget('I/O', '—', 0.0, 'unavailable')
        self.gauge_handles = TelemetryBarWidget('HANDLES', '—', 0.0, 'unavailable')
        gauge_grid.addWidget(self.gauge_cpu, 0, 0)
        gauge_grid.addWidget(self.gauge_ram, 0, 1)
        gauge_grid.addWidget(self.gauge_io, 1, 0)
        gauge_grid.addWidget(self.gauge_handles, 1, 1)
        bay2_layout.addLayout(gauge_grid, 1)
        forensic_layout.addWidget(bay2)

        bay3_layout = QVBoxLayout()
        bay3_layout.setContentsMargins(0, 0, 0, 0)
        bay3_layout.setSpacing(3)
        bay3_top = QHBoxLayout()
        bay3_top.setSpacing(6)
        self.forensic_trace_label = label('EXECUTABLE & FORENSIC TRACE', kind='eyebrow')
        self.forensic_trace_label.setStyleSheet('color: #7e95a4; font-size: 9.5px; font-weight: 800;')
        bay3_top.addWidget(self.forensic_trace_label, 1)
        self.inspect_replay_button = button('Inspect in Replay', self.inspect_locked_in_replay)
        self.inspect_replay_button.setEnabled(False)
        self.inspect_replay_button.setVisible(self.enable_replay)
        bay3_top.addWidget(self.inspect_replay_button)
        bay3_layout.addLayout(bay3_top)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setMinimumHeight(58)
        self.detail.setAccessibleName('Selected process summary and lookup results')
        self.detail.setPlaceholderText('Select a process. Open Inspector for threads, modules, memory regions, windows and reviewed controls.')
        self.detail.setStyleSheet(
            'QPlainTextEdit { background: #080d12; color: #dce8f0; font-family: "Consolas", "Segoe UI";'
            ' font-size: 11px; border: 1px solid #293946; border-left: 3px solid #40d9c7;'
            ' border-radius: 5px; padding: 4px 8px; }'
        )
        bay3_layout.addWidget(self.detail, 1)
        forensic_layout.addLayout(bay3_layout, 1)

        self.splitter.addWidget(self.forensic_deck)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, False)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setSizes([465, 118])
        process_layout.addWidget(self.splitter, 1)
        self.process_empty = label('Waiting for the first process inventory.', kind='muted', wrap=True)
        process_layout.addWidget(self.process_empty)
        actions = QHBoxLayout()
        self.inspect_button = button('Open inspector', self.inspect_selected, kind='primary')
        self.trace_lock_button = button('Lock trace', self.toggle_trace_lock)
        self.trace_lock_button.setEnabled(False)
        self.trace_jump_button = button('Locate', self.jump_to_locked_row)
        self.trace_jump_button.setEnabled(False)
        self.file_button = button('Find file users…', self.find_file)
        self.cancel_query = button('Cancel lookup', lambda: self.io_worker.cancel.set())
        self.cancel_query.setEnabled(False)
        self.record_button = button('Record samples…', self.toggle_recording)
        self.export_button = button('Export snapshot…', self.export_snapshot)
        self.terminate_button = button('Terminate…', self.terminate_selected, kind='danger')
        for widget in (
            self.inspect_button,
            self.trace_lock_button,
            self.trace_jump_button,
            self.file_button,
            self.cancel_query,
            self.record_button,
            self.export_button,
        ):
            actions.addWidget(widget)
        actions.addStretch()
        actions.addWidget(self.terminate_button)
        process_layout.addLayout(actions)
        self.tabs.addTab(process_page, 'Processes')
        from foundry_monitor.tray import MonitorTray
        from foundry_monitor.performance import PerformancePage
        from foundry_monitor.system_panel import SystemWorkspace
        self.tray = MonitorTray(self, prefs_path=self.profile / 'preferences.json', enable_tray=enable_tray)
        self.tray.quitRequested.connect(self.request_quit)
        self.tray.performanceRequested.connect(lambda: self.tabs.setCurrentWidget(self.performance_page))
        self.tray.snapshotReady.connect(self._telemetry)
        self.performance_page = PerformancePage(self.tray, self)
        self.tabs.addTab(self.performance_page, 'Performance')
        self.system_workspace = SystemWorkspace(self)
        self.tray.pauseChanged.connect(self.set_paused)
        self.system_workspace.focusPidRequested.connect(self.focus_pid)
        self.tabs.addTab(self.system_workspace, 'System tools')
        self.overview = None
        if self.replay is not None:
            from foundry_monitor.replay_panel import OverviewPage
            self.overview = OverviewPage(self.replay, self)
            self.overview.pauseRequested.connect(self.toggle_pause)
            self.overview.recordRequested.connect(self.toggle_recording)
            self.overview.saveRequested.connect(self.save_incident)
            self.overview.openRequested.connect(self.open_incident)
            self.overview.exportRequested.connect(self.export_incident)
            self.overview.retentionChanged.connect(self._replay_retention)
            self.tabs.addTab(self.overview, 'Overview & Diff')
            self.tray.set_replay_collection(True)
        self.statusBar().addPermanentWidget(MakerPlaque(self))
        self.statusBar().showMessage('Local inspection. Process and service changes require review.')
        self._build_menus()
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.health = QTimer(self)
        self.health.setInterval(500)
        self.health.timeout.connect(self._health)
        self.health.start()
        self.search.textChanged.connect(self._search_changed)
        self.layout_mode.currentIndexChanged.connect(self._render_processes)
        self.interval.currentIndexChanged.connect(self._interval_changed)
        self._restore_view()
        self._selection_changed()
        QTimer.singleShot(0, self.refresh)

    def _build_menus(self):
        file_menu = self.menuBar().addMenu('&File')
        if self.overview is not None:
            file_menu.addAction('Open incident…', self.open_incident)
        file_menu.addAction('Export current snapshot…', self.export_snapshot)
        file_menu.addAction('Record process samples…', self.toggle_recording)
        file_menu.addSeparator()
        file_menu.addAction('Quit', self.request_quit)
        view = self.menuBar().addMenu('&View')
        view.addAction('Refresh', lambda: self.refresh(force=True), QKeySequence('F5'))
        if self.overview is not None:
            view.addAction('Overview & Replay', lambda: self.tabs.setCurrentWidget(self.overview))
        view.addAction('Find process', lambda: (self.tabs.setCurrentWidget(self.process_page), self.search.setFocus()), QKeySequence.StandardKey.Find)
        view.addAction('Expand process tree', self.processes.expandAll)
        view.addAction('Collapse process tree', self.processes.collapseAll)
        columns = view.addMenu('Process columns')
        self.column_actions = []
        for position, (_, title) in enumerate(COLUMNS):
            action = QAction(title, self)
            action.setCheckable(True)
            action.setChecked(not self.processes.isColumnHidden(position))
            action.setEnabled(position != 0)
            action.toggled.connect(lambda checked, index=position: self.processes.setColumnHidden(index, not checked))
            columns.addAction(action)
            self.column_actions.append(action)
        tools = self.menuBar().addMenu('&Tools')
        tools.addAction('Customize tray graphs…', self.tray.customize)
        tools.addAction('Find processes using a file…', self.find_file)
        tools.addAction('Find Windows handles…', self.find_handles)
        self.dump_action = tools.addAction('Capture selected process dump…', self.capture_dump)
        tools.addAction('Open activity records', self.open_activity)

    def _open_performance(self, section):
        self.tabs.setCurrentWidget(self.performance_page)
        self.performance_page.tabs.setCurrentIndex(section)

    def _search_changed(self, text):
        previous = self.selected_row()
        key = identity_key(previous) if previous else None
        self.proxy.set_query(text)
        self._finish_filter_change(key)

    def _filter_activity(self, activity):
        previous = self.selected_row()
        key = identity_key(previous) if previous else None
        self.proxy.set_activity(activity)
        self.activity_buttons[activity].setChecked(True)
        self._finish_filter_change(key)

    def _finish_filter_change(self, previous_key):
        current = self.selected_row()
        if previous_key is not None and (not current or identity_key(current) != previous_key):
            self.processes.clearSelection()
            self.processes.setCurrentIndex(QModelIndex())
        self._update_process_summary()
        self._selection_changed()

    def _update_process_summary(self):
        counts = self.model.activity_counts()
        for key, control in self.activity_buttons.items():
            control.setText(f"{control.property('filterTitle')} {counts.get(key, 0)}")
        total = len(self.model.nodes)
        matches = (total if not self.proxy.query and self.proxy.activity == 'all' else
                   sum(self.proxy.matches_row(node.row) for node in self.model.nodes.values()))
        suffix = ' · tree includes parents for context' if self.layout_mode.currentIndex() == 0 else ''
        self.process_count.setText(f'{matches:,} matches / {total:,} sampled{suffix}')
        if self.rows:
            cpu_candidates = [
                r for r in self.rows
                if r.get('pid') not in (0, None) and isinstance(r.get('cpu_percent'), (int, float)) and math.isfinite(r['cpu_percent'])
            ]
            ram_candidates = [
                r for r in self.rows
                if isinstance(r.get('rss'), (int, float)) and math.isfinite(r['rss'])
            ]
            top_cpu = max(cpu_candidates, key=lambda r: r['cpu_percent'], default=None)
            top_ram = max(ram_candidates, key=lambda r: r['rss'], default=None)
            cpu_part = f"TOP CPU: {top_cpu['name'][:18]} ({top_cpu['cpu_percent']:.1f}%)" if top_cpu else "TOP CPU: —"
            ram_part = f"TOP RAM: {top_ram['name'][:18]} ({size(top_ram['rss'])})" if top_ram else "TOP RAM: —"
            self.top_consumers.setText(f"{cpu_part}   │   {ram_part}")
        else:
            self.top_consumers.setText('TOP · awaiting telemetry')
        self.process_empty.setVisible(matches == 0)
        if total:
            self.process_empty.setText('No process matches these filters. Choose All and clear the search to restore the full inventory.')
        else:
            self.process_empty.setText('No process inventory available yet. Refresh to retry; unavailable data is never shown as zero activity.')

    def selected_row(self):
        indices = self.processes.selectionModel().selectedRows()
        return indices[0].data(Qt.ItemDataRole.UserRole) if indices else None

    def _key(self, row):
        return identity_key(row)

    def _remember_selection(self):
        row = self.selected_row()
        self._selection_to_restore = identity_key(row) if row else None
        self._expanded_to_restore = [key for key in self.model.nodes
            if self.processes.isExpanded(self.proxy.mapFromSource(self.model.index_for_key(key)))]

    def _select_key(self, key):
        index = self.proxy.mapFromSource(self.model.index_for_key(key))
        if not index.isValid():
            return False
        parent = index.parent()
        while parent.isValid():
            self.processes.expand(parent)
            parent = parent.parent()
        self.processes.selectionModel().select(index, QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows)
        self.processes.setCurrentIndex(index)
        self.processes.scrollTo(index)
        return True

    def select_pid(self, pid):
        row = next((row for row in self.rows if row['pid'] == pid), None)
        return bool(row and self._select_key(identity_key(row)))

    def _render_processes(self):
        self._process_view_dirty = False
        previous = self.selected_row()
        previous_key = identity_key(previous) if previous else None
        changed = self.model.set_records(self.rows, tree=self.layout_mode.currentIndex() == 0)
        self.processes.setRootIsDecorated(self.layout_mode.currentIndex() == 0)
        if changed:
            for key in self._expanded_to_restore:
                self.processes.setExpanded(self.proxy.mapFromSource(self.model.index_for_key(key)), True)
            if self._selection_to_restore:
                self._select_key(self._selection_to_restore)
        current = self.selected_row()
        if previous_key and (previous_key not in self.model.nodes or not current or identity_key(current) != previous_key):
            # Qt may select an adjacent row after removal or when a live row
            # stops matching an activity filter. Never retarget reviewed controls.
            self.processes.clearSelection()
            self.processes.setCurrentIndex(QModelIndex())
            self._selection_to_restore = None
        if self._focus_pid is not None and self.select_pid(self._focus_pid):
            self._focus_pid = None
        if self.focus_exe and not self._focus_applied:
            row = next((row for row in self.rows if normalized_executable(row['executable']) == self.focus_exe), None)
            if row and self._select_key(identity_key(row)):
                self._focus_applied = True
        self._update_process_summary()
        self._selection_changed()

    def _selection_changed(self, *args):
        row = self.selected_row()
        available = bool(row and row.get('identity_available'))
        self.inspect_button.setEnabled(available)
        self.inspect_button.setToolTip('Open live details for this process.' if available else
            'Select a process with a verified identity. Windows may restrict access, or identity metadata may still be warming.')
        self.terminate_button.setEnabled(available and not self.io_worker.active and row['pid'] > 4 and row['pid'] != os.getpid())
        self.terminate_button.setToolTip('Review termination; unsaved work may be lost.' if self.terminate_button.isEnabled()
            else 'Select an accessible process other than Monitor or a system process; wait for active work to finish.')
        self.export_button.setEnabled(bool(self.rows) and not self.io_worker.active)
        if hasattr(self, 'dump_action'):
            self.dump_action.setEnabled(available)
        if row:
            activity = row.get('activity', 'unavailable')
            badge_tone = {'active': 'active', 'idle': 'idle', 'suspended': 'paused'}.get(activity, 'unavailable')
            if row.get('activity_new'):
                badge_tone = 'new'
            self.forensic_badge.setText(str(activity).upper())
            set_tone(self.forensic_badge, badge_tone, badge=True)
            self.forensic_title.setText(f"{row['name']}  [PID {row['pid']}]")
            parent_pid = row.get('ppid')
            parent_row = next((r for r in self.rows if r.get('pid') == parent_pid), None)
            parent_desc = f"{parent_row['name'][:16]} ({parent_pid})" if parent_row else str(parent_pid if parent_pid is not None else '—')
            children_count = sum(1 for r in self.rows if r.get('ppid') == row['pid'] and r.get('pid') != row['pid'])
            short_user = str(row.get('username') or 'System').split('\\')[-1]
            self.forensic_lineage.setText(
                f"Parent: {parent_desc} · Children: {children_count}\n"
                f"User: {short_user} · {'Verified' if available else 'Restricted'}"
            )
            cpu_val = row.get('cpu_percent')
            if row.get('pid') == 0 or not isinstance(cpu_val, (int, float)) or not math.isfinite(cpu_val):
                self.gauge_cpu.set_metric('—', 0.0, 'unavailable')
            else:
                cpu_ratio = min(1.0, math.sqrt(min(100.0, max(0.0, float(cpu_val))) / 100.0))
                cpu_tone = 'danger' if cpu_val >= 25 else 'warning' if cpu_val >= 10 else 'active'
                self.gauge_cpu.set_metric(f"{cpu_val:.1f}%", cpu_ratio, cpu_tone)
            rss_val = row.get('rss')
            if isinstance(rss_val, (int, float)) and math.isfinite(rss_val) and rss_val >= 0:
                ram_ratio = min(1.0, math.sqrt(min(float(2 * 1024**3), float(rss_val)) / float(2 * 1024**3)))
                self.gauge_ram.set_metric(size(rss_val), ram_ratio, 'info')
            else:
                self.gauge_ram.set_metric('—', 0.0, 'unavailable')
            read_bps, write_bps = row.get('read_bps'), row.get('write_bps')
            if isinstance(read_bps, (int, float)) or isinstance(write_bps, (int, float)):
                io_total = (read_bps if isinstance(read_bps, (int, float)) and math.isfinite(read_bps) else 0.0) + (
                    write_bps if isinstance(write_bps, (int, float)) and math.isfinite(write_bps) else 0.0
                )
                io_ratio = min(1.0, math.log10(max(1.0, float(io_total))) / 8.0) if io_total > 0 else 0.0
                self.gauge_io.set_metric(f"{size(io_total)}/s", io_ratio, 'active' if io_total > 0 else 'idle')
            else:
                self.gauge_io.set_metric('—', 0.0, 'unavailable')
            handles_val = row.get('num_handles')
            threads_val = row.get('num_threads')
            if isinstance(handles_val, (int, float)) or isinstance(threads_val, (int, float)):
                h_num = int(handles_val) if isinstance(handles_val, (int, float)) and math.isfinite(handles_val) else 0
                t_num = int(threads_val) if isinstance(threads_val, (int, float)) and math.isfinite(threads_val) else 0
                h_ratio = min(1.0, math.sqrt(min(5000.0, float(h_num + t_num * 15)) / 5000.0))
                self.gauge_handles.set_metric(f"{h_num:,} · {t_num}T", h_ratio, 'info')
            else:
                self.gauge_handles.set_metric('—', 0.0, 'unavailable')
        else:
            self.forensic_badge.setText('STANDBY')
            set_tone(self.forensic_badge, 'unavailable', badge=True)
            self.forensic_title.setText('No target locked')
            self.forensic_lineage.setText('Select any process row to engage live hardware & lineage telemetry.')
            self.gauge_cpu.set_metric('—', 0.0, 'unavailable')
            self.gauge_ram.set_metric('—', 0.0, 'unavailable')
            self.gauge_io.set_metric('—', 0.0, 'unavailable')
            self.gauge_handles.set_metric('—', 0.0, 'unavailable')
        self._sync_trace_lock_ui()
        if self._detail_mode != 'selection':
            self.detail.show()
            return
        self.detail.show()
        if self.trace_lock.is_locked:
            return
        if row:
            self.detail.setPlainText(f"{row['name']} · PID {row['pid']} · parent {row.get('ppid')}\n"
                f"{row.get('executable') or 'Executable unavailable'}\n"
                f"{row.get('username') or 'User unavailable'} · {row.get('status', 'Unknown')} · "
                f"RAM {size(row.get('rss'))} · threads {row.get('num_threads', 'Unavailable')} · "
                f"handles {row.get('num_handles', 'Unavailable')}")
        elif self.detail.toPlainText() and not self.worker.active:
            self.detail.clear()

    def toggle_sort_lock(self):
        locked = not self.proxy.sort_locked
        self.proxy.set_sort_locked(locked)
        self.sort_lock_button.setText('Order: Locked' if locked else 'Order: Live')

    def resync_process_sort(self):
        self.proxy.resync_sort()

    def lock_trace_row(self, row):
        if not row:
            return
        self.trace_lock.lock(row, sampled_at=self.last_sample)
        self._selection_changed()

    def unlock_trace(self):
        if not self.trace_lock.is_locked:
            return
        self.trace_lock.unlock()
        self._selection_changed()

    def toggle_trace_lock(self):
        if self.trace_lock.is_locked:
            self.unlock_trace()
            return
        row = self.selected_row()
        if row:
            self.lock_trace_row(row)

    def _find_proxy_index_for_row(self, row):
        if not row:
            return None
        index = self.proxy.mapFromSource(self.model.index_for_key(identity_key(row)))
        return index if index.isValid() else None

    def jump_to_locked_row(self):
        row = self.trace_lock.active_row
        if not row:
            return
        index = self._find_proxy_index_for_row(row)
        if index is None and (self.proxy.query or self.proxy.activity != 'all'):
            self.search.clear()
            self._filter_activity('all')
            index = self._find_proxy_index_for_row(row)
        if index is None:
            return
        self._select_key(identity_key(row))
        self.processes.scrollTo(index)
        self.processes.setFocus()

    def _set_gauges_from_row(self, row):
        cpu_val = row.get('cpu_percent')
        cpu_tone = percent_tone(cpu_val)
        if cpu_tone == 'unavailable':
            self.gauge_cpu.set_metric('—', 0.0, 'unavailable')
        else:
            self.gauge_cpu.set_metric(f"{cpu_val:.1f}%", min(1.0, float(cpu_val) / 100.0), cpu_tone)
        rss_val = row.get('rss')
        if rss_val is None or percent_tone(rss_val) == 'unavailable':
            self.gauge_ram.set_metric('—', 0.0, 'unavailable')
        else:
            ram_cap = 8 * 1024**3
            self.gauge_ram.set_metric(size(rss_val), min(1.0, float(rss_val) / ram_cap), 'info')
        rbps, wbps = row.get('read_bps'), row.get('write_bps')
        if rbps is None and wbps is None:
            self.gauge_io.set_metric('—', 0.0, 'unavailable')
        else:
            io_total = max(0.0, float(rbps or 0)) + max(0.0, float(wbps or 0))
            self.gauge_io.set_metric(f"{size(io_total)}/s", min(1.0, io_total / (100 * 1024**2)), 'active' if io_total > 0 else 'idle')
        h_val, t_val = row.get('num_handles'), row.get('num_threads')
        if h_val is None and t_val is None:
            self.gauge_handles.set_metric('—', 0.0, 'unavailable')
        else:
            h_text = f"{int(h_val):,}" if isinstance(h_val, int) else '—'
            t_text = f"{int(t_val)}T" if isinstance(t_val, int) else '—'
            self.gauge_handles.set_metric(f"{h_text} · {t_text}", min(1.0, float(h_val or 0) / 10000.0), 'info')

    def _on_replay_tab(self):
        return getattr(self, 'overview', None) is not None and self.tabs.currentWidget() is self.overview

    def inspect_locked_in_replay(self, row=None):
        if self.overview is None:
            return
        spec = self.trace_lock.replay_lookup_spec() if row is None and self.trace_lock.is_locked else None
        if spec is None:
            candidate = row or self.selected_row()
            if not candidate:
                return
            gen = ProcessGenerationKey.from_row(candidate, 'live')
            spec = {
                'pid': int(candidate['pid']),
                'name': candidate.get('name') or '',
                'executable': candidate.get('executable') or '',
                'generation_key': gen.key,
                'identity_quality': gen.quality,
                'last_frame_id': None,
            }
        self.tabs.setCurrentWidget(self.overview)
        if not self.overview.focus_target_in_replay(spec):
            self.statusBar().showMessage(
                f"No retained replay frame contains {spec['name']} [PID {spec['pid']}]."
            )

    def _sync_trace_lock_ui(self):
        state = self.trace_lock.state
        selected = self.selected_row()
        on_replay = self._on_replay_tab()
        if hasattr(self, 'inspect_replay_button'):
            self.inspect_replay_button.setEnabled(
                self.overview is not None and (state.target is not None or selected is not None)
            )
        if on_replay:
            if hasattr(self, 'dump_action'):
                self.dump_action.setEnabled(False)
            self.terminate_button.setEnabled(False)
            self.inspect_button.setEnabled(False)
        if state.status == TRACE_STANDBY or state.target is None:
            self.forensic_header.setText('TARGET IDENTITY')
            self.trace_lock_button.setText('Lock trace')
            self.trace_lock_button.setEnabled(selected is not None and not on_replay)
            self.trace_jump_button.setEnabled(False)
            return
        self.trace_lock_button.setText('Unlock trace')
        self.trace_lock_button.setEnabled(True)
        if state.status == TRACE_LOCKED and state.live_row is not None:
            row = state.live_row
            self.forensic_header.setText('TRACE LOCKED · TARGET IDENTITY')
            self.forensic_badge.setText('LOCKED')
            set_tone(self.forensic_badge, 'active', badge=True)
            self.forensic_title.setText(f"{row['name']}  [PID {row['pid']}]")
            parent_text = f"parent {row.get('ppid')}" if row.get('ppid') is not None else 'parent —'
            user_text = row.get('username') or 'User unavailable'
            gen_text = state.target.generation.key
            note_suffix = f' · {state.note}' if state.note else ''
            self.forensic_lineage.setText(f"{parent_text} · {user_text} · gen {gen_text}{note_suffix}")
            self._set_gauges_from_row(row)
            in_source = self.model.index_for_key(identity_key(row)).isValid()
            self.trace_jump_button.setEnabled(in_source)
            if selected is None:
                self.inspect_button.setEnabled(bool(row.get('identity_available')))
            if self._detail_mode == 'selection':
                self.detail.setPlainText(
                    f"[TRACE LOCKED] {row['name']} · PID {row['pid']} · parent {row.get('ppid')}\n"
                    f"{row.get('executable') or 'Executable unavailable'}\n"
                    f"{user_text} · {row.get('status', 'Unknown')} · "
                    f"RAM {size(row.get('rss'))} · threads {row.get('num_threads', 'Unavailable')} · "
                    f"handles {row.get('num_handles', 'Unavailable')}"
                )
            return
        self.trace_jump_button.setEnabled(False)
        for gauge in (self.gauge_cpu, self.gauge_ram, self.gauge_io, self.gauge_handles):
            gauge.set_metric('—', 0.0, 'unavailable')
        if state.status == TRACE_PID_REUSED:
            self.forensic_header.setText('TRACE LOCK · PID REUSED')
            self.forensic_badge.setText('PID REUSED')
            set_tone(self.forensic_badge, 'danger', badge=True)
            self.forensic_title.setText(f"{state.target.name}  [PID {state.target.pid}] · PID Reused")
            self.forensic_lineage.setText(state.note)
            prefix = 'PID REUSED · LOCK HELD ON EXITED GENERATION'
        else:
            self.forensic_header.setText('TRACE LOCK · PROCESS EXITED')
            self.forensic_badge.setText('EXITED')
            set_tone(self.forensic_badge, 'warning', badge=True)
            self.forensic_title.setText(f"{state.target.name}  [PID {state.target.pid}] · Exited")
            self.forensic_lineage.setText(state.note)
            prefix = 'PROCESS EXITED'
        if self._detail_mode == 'selection':
            last = state.last_row or {}
            self.detail.setPlainText(
                f"[{prefix}] {state.target.name} · PID {state.target.pid}\n"
                f"{state.note}\n"
                f"Pinned executable: {last.get('executable') or state.target.executable or 'Unavailable'}"
            )

    def _new_selection(self, *args):
        self._detail_mode = 'selection'
        self._selection_changed()

    def refresh(self, *, force=False):
        if self._closing or self.worker.active or (self.paused and not force):
            return
        if hasattr(self, 'system_workspace') and self.tabs.currentWidget() is self.system_workspace and force:
            self.system_workspace.refresh()
        if (self.isVisible() and (self.replay is not None or self.tabs.currentWidget() is self.process_page)) or self._recording() or force:
            self._manual_process_refresh = bool(self.paused and force)
            self.worker.submit('processes', self._sample_processes)

    def _sample_processes(self, cancel):
        result = self.sampler.sample(cancel)
        if self.replay is not None and not cancel.is_set():
            result['_replay_prepared'] = prepare_process(result)
        return result

    def showEvent(self, event):
        super().showEvent(event)
        if hasattr(self, 'timer'):
            self.refresh()

    def _tab_changed(self, *args):
        if hasattr(self, 'tabs') and self.tabs.currentWidget() is self.process_page and self._process_view_dirty:
            self._render_processes()
        if self._on_replay_tab():
            self.overview.refresh()
        self._selection_changed()
        if hasattr(self, 'tray'):
            self.refresh(force=True)
            self._health()

    def _interval_changed(self):
        if hasattr(self, 'timer'):
            self.timer.setInterval(self.interval.currentData())

    def toggle_pause(self):
        self.set_paused(not self.paused)

    def set_paused(self, paused):
        if self.paused == bool(paused):
            return
        self.paused = bool(paused)
        if self.paused and self.replay is not None:
            self.replay.mark_gap('process', 'paused')
            self.replay.mark_gap('system', 'paused')
        self.pause_button.setText('Resume' if self.paused else 'Pause')
        self.tray.set_paused(self.paused)
        self.system_workspace.set_paused(self.paused)
        if not self.paused:
            self.refresh()
        self._health()

    def _telemetry(self, snapshot):
        if not self.paused and not self._closing and self.replay is not None:
            try:
                self.replay.add_system(snapshot, interval_ms=self.tray.settings['interval_ms'])
                self.replay_errors['system'] = ''
            except (ValueError, TypeError, OverflowError):
                self.replay_errors['system'] = 'System sample could not be retained; collection is incomplete.'
            self._refresh_overview()
        cpu, ram = snapshot.get('cpu_percent'), snapshot.get('ram_percent')
        for reading, title, value in ((self.cpu_reading, 'CPU', cpu), (self.ram_reading, 'RAM', ram)):
            reading.setText(f'{title} {value:.0f}%' if value is not None else title + ' —')
            set_tone(reading, 'paused' if self.paused else percent_tone(value), badge=True)
            reading.setMinimumWidth(max(72, reading.fontMetrics().horizontalAdvance(reading.text()) + 24))
        disk_r, disk_w = snapshot.get('disk_read_bps'), snapshot.get('disk_write_bps')
        if disk_r is not None or disk_w is not None:
            disk_total = (disk_r or 0) + (disk_w or 0)
            self.disk_reading.setText(f'DISK {size(disk_total)}/s')
            set_tone(self.disk_reading, 'paused' if self.paused else 'active', badge=True)
        else:
            self.disk_reading.setText('DISK —')
            set_tone(self.disk_reading, 'paused' if self.paused else 'unavailable', badge=True)
        self.disk_reading.setMinimumWidth(max(86, self.disk_reading.fontMetrics().horizontalAdvance(self.disk_reading.text()) + 24))
        net_r, net_s = snapshot.get('net_recv_bps'), snapshot.get('net_sent_bps')
        if net_r is not None or net_s is not None:
            net_total = (net_r or 0) + (net_s or 0)
            self.net_reading.setText(f'NET {size(net_total)}/s')
            set_tone(self.net_reading, 'paused' if self.paused else 'info', badge=True)
        else:
            self.net_reading.setText('NET —')
            set_tone(self.net_reading, 'paused' if self.paused else 'unavailable', badge=True)
        self.net_reading.setMinimumWidth(max(84, self.net_reading.fontMetrics().horizontalAdvance(self.net_reading.text()) + 24))
        self._health()

    def _recording(self):
        return self.recorder is not None and not self.recorder.finished.is_set()

    def _health(self):
        latest = self.tray.latest
        system_error = bool(latest and latest.get('error'))
        system_available = bool(latest and any(
            isinstance(latest.get(field), (int, float)) and not isinstance(latest.get(field), bool)
            and math.isfinite(latest[field]) and latest[field] >= 0 for field in SYSTEM_FIELDS))
        retention_error = ' '.join(value for value in self.replay_errors.values() if value)
        telemetry_age = time.monotonic() - latest.get('sampled_at', 0) if latest else None
        if self.paused:
            self.header_readings.setText('PAUSED')
            header_tone = 'paused'
        elif system_error:
            self.header_readings.setText('ERROR')
            header_tone = 'danger'
        elif not system_available:
            self.header_readings.setText('UNAVAILABLE')
            header_tone = 'unavailable'
        elif telemetry_age is None or telemetry_age > max(5, self.tray.settings['interval_ms'] / 1000 * 3):
            self.header_readings.setText('IDLE' if not self.tray.sampler.timer.isActive() else 'WAITING / STALE')
            header_tone = 'unavailable'
        else:
            self.header_readings.setText('LIVE')
            header_tone = 'active'
        set_tone(self.header_readings, header_tone)
        for reading, field in ((self.cpu_reading, 'cpu_percent'), (self.ram_reading, 'ram_percent')):
            set_tone(reading, percent_tone(latest.get(field)) if header_tone == 'active' and latest else header_tone, badge=True)
        if header_tone == 'active' and latest:
            has_disk = latest.get('disk_read_bps') is not None or latest.get('disk_write_bps') is not None
            has_net = latest.get('net_recv_bps') is not None or latest.get('net_sent_bps') is not None
            set_tone(self.disk_reading, 'active' if has_disk else 'unavailable', badge=True)
            set_tone(self.net_reading, 'info' if has_net else 'unavailable', badge=True)
        else:
            set_tone(self.disk_reading, header_tone, badge=True)
            set_tone(self.net_reading, header_tone, badge=True)
        age = time.monotonic() - self.last_sample if self.last_sample is not None else None
        if self.paused:
            text = 'PAUSED · automatic sampling suspended'
        elif self.last_error:
            text = 'UNAVAILABLE · ' + self.last_error
        elif self.io_worker.active:
            text = 'INSPECTING · background lookup in progress'
        elif age is None:
            text = 'WAITING · gathering the first process sample'
        elif age > max(5, self.interval.currentData() / 1000 * 3):
            text = f'LAST SAMPLE · {len(self.rows)} processes · {age:.1f} seconds ago'
        else:
            text = f'LIVE · {len(self.rows)} processes · sampled {age:.1f} seconds ago'
        if self.recorder:
            if self._recording():
                text += f'   ● REC · {self.recorder.rows_written:,} rows · {self.recorder.dropped_samples} missed samples'
            elif not self._record_reported:
                self.record_button.setText('Record samples…')
                self.statusBar().showMessage((self.recorder.error or self.recorder.reason) +
                    f' {self.recorder.rows_written:,} rows; {self.recorder.dropped_samples} missed samples. {self.recorder.path}')
                self._record_reported = True
        self.instrument_status.setText(text)
        set_tone(self.instrument_status, 'paused' if self.paused else 'danger' if self.last_error
                 else 'info' if self.io_worker.active else 'active' if age is not None and age <= max(5, self.interval.currentData() / 1000 * 3)
                 else 'unavailable')
        self.status_lamp.set_state('error' if self.last_error else ('busy' if self.paused or self.worker.active else 'ready'))
        if getattr(self, 'overview', None) is not None:
            state = (
                'PAUSED' if self.paused else
                'ERROR' if self.replay_io_error or retention_error or self.last_error or system_error else
                'UNAVAILABLE' if not system_available or telemetry_age is None or age is None or
                telemetry_age > max(5, self.tray.settings['interval_ms'] / 1000 * 3) or
                age > max(5, self.interval.currentData() / 1000 * 3) else
                'RECORDING' if self._recording() else 'LIVE'
            )
            detail = (
                self.replay_io_error or retention_error or
                ('System collection reported an error; affected counters are unavailable.' if system_error else
                 'System counters are unavailable.' if not system_available else
                 'Process collection is partial or unavailable.' if self.last_error else
                 'Process CSV recording; rolling incident history stays in memory.' if self._recording() else
                 'Rolling history in memory; incident files are saved only on request.')
            )
            self.overview.set_recording(self._recording())
            self.overview.set_collection_state(state, detail)
            if self.tabs.currentWidget() is self.overview:
                replaying = self.overview.is_replay
                self.header_readings.setText(('REPLAY · ' if replaying else '') + state)

    def _completed(self, name, result, error):
        self.cancel_query.setEnabled(self.io_worker.active == 'file-search')
        if error:
            self.statusBar().showMessage(f'{name.capitalize()} failed: {error}')
            if name == 'processes':
                self._manual_process_refresh = False
                self.last_error = error
                if not self.paused and not self._closing and self.replay is not None:
                    self.replay.add_error('process', 'collection_failed')
                    self._refresh_overview()
            self._selection_changed()
            self._health()
            return
        if name == 'processes':
            if (self.paused and not self._manual_process_refresh) or self._closing:
                return
            self._manual_process_refresh = False
            if not self.paused and self.replay is not None:
                try:
                    self.replay.add_process(
                        result,
                        interval_ms=self.interval.currentData(),
                        prepared=result.get('_replay_prepared'),
                    )
                    self.replay_errors['process'] = ''
                except (ValueError, TypeError, OverflowError):
                    self.replay_errors['process'] = 'Process sample could not be retained; collection is incomplete.'
            self.rows = result['rows']
            self.by_identity = {identity_key(row): row for row in self.rows}
            self.last_sample = result['sampled_at']
            self.last_error = ''
            if self.trace_lock.is_locked:
                self.trace_lock.reconcile(
                    self.rows,
                    sampled_at=self.last_sample,
                    truncated=bool(result.get('truncated')),
                )
            self._process_view_dirty = True
            if self.tabs.currentWidget() is self.process_page:
                self._render_processes()
            if self._recording() and not result.get('cached'):
                self.recorder.submit(self.rows)
            if result.get('truncated'):
                self.last_error = 'Process inventory reached its bounded limit; results are partial.'
            if result.get('fallback_warning'):
                self.last_error = result['fallback_warning']
            self._refresh_overview()
        elif name == 'file-search':
            self._detail_mode = 'lookup'
            self.detail.show()
            lines = [result['scope'], f"Inspected {result['inspected']}; unavailable {result['unavailable']}"]
            lines += [f"{row['name']} [{row['pid']}] · {row['path']}" for row in result['rows']]
            if result['cancelled']:
                lines.append('Lookup cancelled; results are partial.')
            self.detail.setPlainText('\n'.join(lines))
        elif name == 'export':
            digest = f" (SHA-256: {result['sha256'][:8]}…)" if result.get('sha256') else ''
            self.statusBar().showMessage(f"Exported {result['rows']:,} rows to {result['path']}{digest}")
        elif name == 'terminate':
            self.statusBar().showMessage(result.get('message', str(result)))
            self.refresh(force=True)
        if name != 'file-search':
            self._selection_changed()
        self._health()

    def inspect_selected(self):
        overview = getattr(self, 'overview', None)
        tabs = getattr(self, 'tabs', None)
        if overview is not None and tabs is not None and tabs.currentWidget() is overview:
            return
        trace_lock = getattr(self, 'trace_lock', None)
        row = self.selected_row() or (trace_lock.active_row if trace_lock is not None else None)
        if not row:
            return
        try:
            identity = ProcessIdentity.from_row(row)
            from foundry_monitor.process_panel import ProcessInspector
            dialog = ProcessInspector(self, identity, journal=self.profile / 'actions.jsonl')
        except Exception as error:
            QMessageBox.warning(self, 'Process unavailable', str(error))
            return
        dialog.diagnosticsRequested.connect(self.capture_identity_dump)
        self._track_dialog(dialog)

    def _track_dialog(self, dialog):
        self._dialogs.append(dialog)
        dialog.finished.connect(lambda *_: self._dialogs.remove(dialog) if dialog in self._dialogs else None)
        dialog.finished.connect(dialog.deleteLater)
        dialog.show()

    def find_handles(self):
        from foundry_monitor.handle_panel import HandleFinder
        dialog = HandleFinder(self)
        dialog.focusPidRequested.connect(self.focus_pid)
        self._track_dialog(dialog)

    def capture_dump(self):
        if self._on_replay_tab():
            return
        row = self.selected_row()
        if not row:
            self.statusBar().showMessage('Select a process before capturing its diagnostic dump.')
            return
        try:
            identity = ProcessIdentity.from_row(row)
        except ValueError as error:
            QMessageBox.warning(self, 'Process unavailable', str(error))
            return
        self.capture_identity_dump(identity)

    def capture_identity_dump(self, identity):
        from foundry_monitor.diagnostics_panel import DumpDialog
        self._track_dialog(DumpDialog(self, identity, journal=self.profile / 'actions.jsonl'))

    def terminate_selected(self):
        if self._on_replay_tab():
            return
        row = self.selected_row()
        if not row or self.io_worker.active:
            return
        try:
            identity = ProcessIdentity.from_row(row)
        except ValueError as error:
            QMessageBox.warning(self, 'Process unavailable', str(error))
            return
        answer = QMessageBox.warning(self, 'Terminate this process?',
            f"{row['name']} [PID {identity.pid}]\n{identity.executable}\n\n"
            'Unsaved work can be lost. The process identity and Windows critical status will be checked again.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if answer == QMessageBox.StandardButton.Yes:
            from foundry_monitor.process_tools import recorded_action
            self.io_worker.submit('terminate', lambda cancel: recorded_action(identity, 'terminate', None, self.profile / 'actions.jsonl'))
            self._selection_changed()

    def find_file(self):
        if self.io_worker.active:
            self.statusBar().showMessage('Wait for the current lookup or reviewed action to finish.')
            return
        path, _ = QFileDialog.getOpenFileName(self, 'Find accessible regular-file handles')
        if path:
            self.tabs.blockSignals(True)
            self.tabs.setCurrentWidget(self.process_page)
            self.tabs.blockSignals(False)
            if self.io_worker.submit('file-search', lambda cancel: find_file_users(path, cancel)):
                self.cancel_query.setEnabled(True)

    def focus_pid(self, pid):
        self._focus_pid = int(pid)
        self._filter_activity('all')
        self.search.setText('pid:' + str(pid))
        self.tabs.setCurrentWidget(self.process_page)
        self.select_pid(pid)
        self.refresh(force=True)

    def _process_menu(self, point):
        row = self.selected_row()
        if not row:
            return
        menu = QMenu(self)
        menu.addAction('Open inspector', self.inspect_selected).setEnabled(bool(row.get('identity_available')))
        if self.trace_lock.is_same_target(row):
            menu.addAction('Unlock trace', self.unlock_trace)
        else:
            menu.addAction('Lock trace onto this process', lambda r=row: self.lock_trace_row(r))
        if getattr(self, 'overview', None) is not None:
            menu.addAction('Inspect in Replay', lambda r=row: self.inspect_locked_in_replay(r))
        menu.addAction('Capture diagnostic dump…', self.capture_dump).setEnabled(bool(row.get('identity_available')))
        menu.addAction('Copy PID', lambda: QApplication.clipboard().setText(str(row['pid'])))
        if row.get('executable'):
            menu.addAction('Copy executable path', lambda: QApplication.clipboard().setText(row['executable']))
            menu.addAction('Open executable folder', lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(row['executable']).parent))))
        menu.exec(self.processes.viewport().mapToGlobal(point))

    def toggle_recording(self):
        if self._recording():
            self.recorder.stop()
            self.record_button.setText('Finishing recording…')
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Record process samples to a new CSV', 'shadow-state-samples.csv', 'CSV (*.csv)')
        if not path:
            return
        try:
            self.recorder = SessionRecorder(path)
        except OSError as error:
            QMessageBox.warning(self, 'Recording could not start', str(error))
            return
        self._record_reported = False
        self.record_button.setText('Stop recording')
        self.statusBar().showMessage('Recording process metadata locally; pauses and missed samples remain explicit. Limit: 200,000 rows / 64 MiB.')
        self.refresh(force=True)

    def export_snapshot(self):
        if self._on_replay_tab():
            self.overview.request_export()
            return
        if self.io_worker.active:
            self.statusBar().showMessage('Wait for the current action/export to finish.')
            return
        title, rows = 'processes', [dict(row) for row in self.rows]
        if self.tabs.currentWidget() is self.system_workspace:
            title, rows = self.system_workspace.export_rows()
        elif self.tabs.currentWidget() is self.performance_page:
            rows, title = [dict(sample) for sample in self.tray.history], 'performance'
        if not rows:
            self.statusBar().showMessage('There are no sampled records to export yet.')
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Export a new snapshot', f'shadow-state-{title}.csv', 'CSV (*.csv);;JSON (*.json)')
        if path:
            self.io_worker.submit('export', lambda cancel: export_records(path, rows, scope=title))

    def open_activity(self):
        from foundry_monitor.activity import ActivityDialog
        if not hasattr(self, '_activity_dialog'):
            self._activity_dialog = ActivityDialog(self.profile / 'actions.jsonl', self)
        else:
            self._activity_dialog.refresh()
        self._activity_dialog.show()
        self._activity_dialog.raise_()
        self._activity_dialog.activateWindow()

    def _refresh_overview(self):
        if getattr(self, 'overview', None) is not None and self.tabs.currentWidget() is self.overview and not self.overview.imported:
            self.overview.refresh()

    def _replay_retention(self, seconds):
        if self.replay is not None:
            self.replay.set_retention(seconds)
            self._refresh_overview()

    def _replay_io(self, name, operation, *, cancellable=False):
        if self.replay_worker is None or self._closing or self.replay_worker.active:
            self.statusBar().showMessage('An incident operation is already running. Wait for it to finish.')
            return False
        self.replay_io_error = ''
        return self.replay_worker.submit(name, lambda cancel: operation(cancel) if cancellable else operation())

    def save_incident(self, payload):
        if self.replay_worker is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Save a new local incident', 'incident.ssincident', 'Shadow State incident (*.ssincident)')
        if path:
            from foundry_monitor.replay_storage import save_incident
            self._replay_io('incident-save', lambda cancel: save_incident(
                path,
                payload.materialize(cancel=cancel) if hasattr(payload, 'materialize') else payload,
                cancel=cancel,
            ), cancellable=True)

    def open_incident(self):
        if self.replay_worker is None or self.replay_worker.active or self.overview is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, 'Open and verify incident', '', 'Shadow State incident/report (*.ssincident *.json)')
        if path:
            from foundry_monitor.replay_storage import load_incident
            self._replay_io('incident-open', lambda cancel: load_incident(path, cancel=cancel), cancellable=True)

    def export_incident(self, payload):
        if self.replay_worker is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Export a new checksum-verified report', 'incident-report.json', 'JSON report (*.json)')
        if path:
            from foundry_monitor.replay_storage import export_report
            self._replay_io('incident-report', lambda cancel: export_report(
                path,
                payload.materialize(cancel=cancel) if hasattr(payload, 'materialize') else payload,
                cancel=cancel,
            ), cancellable=True)

    def _replay_completed(self, name, result, error):
        if error:
            self.replay_io_error = 'Incident operation failed; the current view was preserved.'
            self.statusBar().showMessage(error)
        elif name == 'incident-open' and self.overview is not None:
            self.overview.set_incident(result, validated=True)
            self.tabs.setCurrentWidget(self.overview)
            self.statusBar().showMessage('Incident verified and reopened. Historical rows are read-only.')
        elif isinstance(result, dict) and 'path' in result:
            self.statusBar().showMessage(f"Saved {result['path']} · SHA-256 {result['sha256']}")
        self._health()

    def _restore_view(self):
        path = self.profile / 'view-layout.json'
        try:
            if not path.exists():
                return
            if path.stat().st_size > 64 * 1024:
                raise ValueError('View settings are too large.')
            state = json.loads(path.read_text(encoding='utf-8'))
            for name, restore in [('geometry', self.restoreGeometry), ('splitter', self.splitter.restoreState)]:
                if isinstance(state.get(name), str):
                    restore(QByteArray(base64.b64decode(state[name], validate=True)))
            if isinstance(state.get('header'), str):
                self._restore_columns(state)
            self.layout_mode.setCurrentIndex(1 if state.get('flat') else 0)
            if state.get('interval_ms') in (500, 1000, 2000, 5000):
                self.interval.setCurrentIndex(self.interval.findData(state['interval_ms']))
            retention = state.get('replay_retention_seconds', 300)
            if self.replay is not None and getattr(self, 'overview', None) is not None and retention in (60, 300, 600, 1800, 3600):
                self.replay.set_retention(retention)
                self.overview.retention.blockSignals(True)
                self.overview.retention.setCurrentIndex(self.overview.retention.findData(retention))
                self.overview.retention.blockSignals(False)
            self.processes.setColumnHidden(0, False)
            for i, action in enumerate(self.column_actions):
                action.setChecked(not self.processes.isColumnHidden(i))
            if not any(screen.availableGeometry().intersects(self.frameGeometry()) for screen in QApplication.screens()):
                self.move(QApplication.primaryScreen().availableGeometry().topLeft())
        except (OSError, ValueError, TypeError, KeyError) as error:
            self.statusBar().showMessage(f'Saved view could not be restored: {error}')

    def _restore_columns(self, state):
        names = [name for name, _ in COLUMNS]
        saved_names = state.get('columns', [name for name in names if name != 'activity'])
        if (not isinstance(saved_names, list) or not saved_names or len(saved_names) > 64 or
                any(not isinstance(name, str) for name in saved_names) or len(set(saved_names)) != len(saved_names)):
            raise ValueError('Invalid saved column names.')
        # Restoring an 11-column Qt header directly into a 12-column view can
        # leave invalid hidden-section bookkeeping in its next saveState().
        # Decode into a matching temporary header, then apply by stable name.
        saved = QHeaderView(Qt.Orientation.Horizontal)
        saved.setModel(QStandardItemModel(0, len(saved_names), saved))
        try:
            if not saved.restoreState(QByteArray(base64.b64decode(state['header'], validate=True))):
                raise ValueError('Invalid saved column layout.')
            if saved.count() != len(saved_names):
                raise ValueError('Saved column count does not match its names.')
            order = [saved_names[saved.logicalIndex(i)] for i in range(saved.count())]
            for logical, name in enumerate(saved_names):
                if name not in names:
                    continue
                hidden = saved.isSectionHidden(logical)
                if hidden:
                    saved.setSectionHidden(logical, False)
                index = names.index(name)
                self.processes.setColumnWidth(index, max(40, min(4000, saved.sectionSize(logical))))
                self.processes.setColumnHidden(index, hidden and index != 0)
            order = [name for name in order if name in names]
            for name in names:
                if name not in order:
                    order.insert(1 if name == 'activity' else len(order), name)
            header = self.processes.header()
            for position, name in enumerate(order):
                header.moveSection(header.visualIndex(names.index(name)), position)
            sort = saved.sortIndicatorSection()
            if 0 <= sort < len(saved_names) and saved_names[sort] in names:
                self.processes.sortByColumn(names.index(saved_names[sort]), saved.sortIndicatorOrder())
        finally:
            saved.deleteLater()

    def _save_view(self):
        path = self.profile / 'view-layout.json'
        state = {name: base64.b64encode(bytes(value)).decode('ascii') for name, value in
                 [('geometry', self.saveGeometry()), ('header', self.processes.header().saveState()), ('splitter', self.splitter.saveState())]}
        state.update(
            flat=self.layout_mode.currentIndex() == 1,
            interval_ms=self.interval.currentData(),
            columns=[name for name, _ in COLUMNS],
            schema=2,
            replay_retention_seconds=self.replay.retention_seconds if self.replay is not None else 300,
        )
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(path.name + '.' + uuid4().hex + '.tmp')
            with temporary.open('x', encoding='utf-8') as stream:
                json.dump(state, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            self.statusBar().showMessage(f'View settings were not saved: {error}')

    def request_quit(self):
        self._explicit_quit = True
        self.close()

    def closeEvent(self, event):
        if not self._closing and not self._explicit_quit and self.tray.request_close():
            event.ignore()
            return
        self._closing = True
        for dialog in list(self._dialogs):
            prepare = getattr(dialog, 'prepare_close', None)
            if prepare is not None:
                prepare()
        replay_worker = getattr(self, 'replay_worker', None)
        pending = (
            (replay_worker is not None and bool(replay_worker.active))
            or self.io_worker.active in ('terminate', 'export')
            or self.system_workspace.has_pending_action()
        )
        pending |= not self.system_workspace.shutdown()
        pending |= any(dialog.has_pending_action() for dialog in self._dialogs)
        if self._recording():
            self.recorder.stop()
            pending = True
        if pending:
            if replay_worker is not None and hasattr(replay_worker, 'cancel'):
                replay_worker.cancel.set()
            self.statusBar().showMessage('Finishing active work and saving records, then closing…')
            QTimer.singleShot(100, self.close)
            event.ignore()
            return
        self._save_view()
        self.timer.stop()
        self.health.stop()
        self.worker.stop()
        self.io_worker.stop()
        if replay_worker is not None:
            replay_worker.stop()
        self.system_workspace.shutdown()
        for dialog in list(self._dialogs):
            dialog.close()
        if hasattr(self, '_activity_dialog'):
            self._activity_dialog.close()
        self.tray.stop()
        self._shutdown_complete = True
        event.accept()
