"""Native Final Zero workspace: review, act, and inspect the result."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
    QHBoxLayout, QInputDialog, QListWidget, QMainWindow, QMenu, QMessageBox,
    QPlainTextEdit, QProgressBar, QScrollArea, QSpinBox, QStackedWidget,
    QStyle, QVBoxLayout, QWidget, QLineEdit,
)

import brand
import main as engine
import receipts
from final_zero.models import Column
from final_zero.service import FinalZeroService
from final_zero.widgets import DataPage, Page, TextDialog, button, card, label
from final_zero.workers import TaskRunner
from final_zero.advanced import AdvancedTools, SCHEDULE_PAGE, SETTINGS_PAGE

logger = logging.getLogger(__name__)


class FinalZeroWindow(QMainWindow):
    finished = Signal()

    def __init__(self, service=None, *, auto_load=True, enable_tray=True):
        super().__init__()
        self.service = service or FinalZeroService()
        self.setWindowTitle(f'{brand.APP_DISPLAY} — {brand.PROOF_FOUNDRY_SHORT}')
        self.setWindowIcon(QIcon(str(brand.ICON_ICO_PATH)))
        self.resize(1280, 820)
        self.setMinimumSize(920, 600)
        self.state = {}
        self.last_scan = None
        self._workflow_progress = {}
        self._workflow_result = None
        self._workflow_error = ''
        self._dialogs = []
        self._close_pending = False
        self._explicit_quit = False
        self._last_uninstalled_program = None
        self._leftovers_page = None
        self.program_queue_dialog = None
        self.recovery_dialog = None
        self._program_queue_state = {}
        self._scan_after_settings = False
        self._pending_inventory_page = None
        self._excluded_paths = []
        self.runner = TaskRunner(self)
        self.runner.busyChanged.connect(self._busy)
        self.runner.progress.connect(self._progress)
        self.runner.completed.connect(self._completed)
        self.runner.failed.connect(self._failed)
        self._build_shell()
        self._build_home()
        self._build_cleaner()
        self._build_archive()
        self._build_activity()
        self._build_startup()
        self._build_programs()
        self.tools = AdvancedTools(self)
        self.cleaner.context_actions = [self.preview_btn, self.archive_btn, self.delete_btn]
        self.archive.context_actions = [self.restore_btn, self.prune_btn]
        self.startup.context_actions = [self.startup_enable, self.startup_disable]
        self.programs.context_actions = [self.program_uninstall, self.force_btn, self.leftovers_btn]
        self.tools.registry.context_actions = [self.tools.registry_apply]
        self._build_settings()
        from final_zero.layout_state import LayoutMemory
        self.layout_memory = LayoutMemory(self)
        self._build_menu()
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(170)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.hide()
        from final_zero.controls import StatusLamp
        self.status_lamp = StatusLamp(self)
        self.statusBar().addPermanentWidget(self.status_lamp)
        self.statusBar().addPermanentWidget(self.progress_bar)
        from final_zero.materials import MakerPlaque
        self.maker_plaque = MakerPlaque(self)
        self.statusBar().addPermanentWidget(self.maker_plaque)
        self.statusBar().showMessage('Ready. Choose folders, scan, and review before archiving.')
        from final_zero.tray import NativeTray
        self.tray = NativeTray(self)
        if enable_tray:
            self.tray.start()
        self.close_to_tray.setEnabled(self.tray.available)
        self._update_actions()
        if auto_load:
            QTimer.singleShot(0, self.refresh_history)

    def set_demo_mode(self):
        self.setWindowTitle('Final Zero — demo workspace (temporary sample files)')
        self.statusBar().removeWidget(self.maker_plaque)
        self.statusBar().addPermanentWidget(label('DEMO · temporary files', kind='eyebrow'))
        self.statusBar().addPermanentWidget(self.maker_plaque)
        self.maker_plaque.show()

    def _build_shell(self):
        from final_zero.materials import SurfaceFrame
        root = SurfaceFrame('graphite')
        root.setObjectName('machineChassis')
        self.setCentralWidget(root)
        shell = QHBoxLayout(root)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        side = SurfaceFrame('graphite')
        side.setObjectName('sidebar')
        side.setFixedWidth(218)
        nav = QVBoxLayout(side)
        nav.setContentsMargins(17, 25, 17, 20)
        nav.setSpacing(7)
        self.product_nameplate = SurfaceFrame('precision')
        self.product_nameplate.setObjectName('productNameplate')
        product_brand = QHBoxLayout(self.product_nameplate)
        product_brand.setContentsMargins(8, 12, 8, 12)
        product_brand.setSpacing(9)
        self.product_mark = label()
        self.product_mark.setObjectName('finalzeroProductMark')
        self.product_mark.setAccessibleName('Final Zero product emblem')
        self.product_mark.setFixedSize(36, 36)
        dpr = self.devicePixelRatioF()
        mark = QPixmap(str(brand.LOGO_PATH)).scaled(
            round(36*dpr), round(36*dpr), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        mark.setDevicePixelRatio(dpr)
        self.product_mark.setPixmap(mark)
        product_brand.addWidget(self.product_mark)
        product_brand.addWidget(label('FINALZERO', kind='sectionTitle'))
        product_brand.addStretch(1)
        nav.addWidget(self.product_nameplate)
        nav.addSpacing(12)
        from final_zero.controls import PritDial
        self.nav_dial = PritDial()
        self.nav_dial.setFixedSize(124, 124)
        dial_host = QHBoxLayout()
        dial_host.addStretch(1)
        dial_host.addWidget(self.nav_dial)
        dial_host.addStretch(1)
        nav.addLayout(dial_host)
        self.nav_dial_caption = label('', kind='eyebrow')
        self.nav_dial_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nav.addWidget(self.nav_dial_caption)
        self.nav_stats = label('', kind='muted', wrap=True)
        self.nav_stats.setAlignment(Qt.AlignmentFlag.AlignCenter)
        nav.addWidget(self.nav_stats)
        nav.addSpacing(10)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons = []
        entries = (
            ('Home', QStyle.StandardPixmap.SP_ComputerIcon),
            ('Clean files', QStyle.StandardPixmap.SP_FileDialogContentsView),
            ('Archive / restore', QStyle.StandardPixmap.SP_DirIcon),
            ('Activity', QStyle.StandardPixmap.SP_FileDialogDetailedView),
            ('Startup', QStyle.StandardPixmap.SP_MediaPlay),
            ('Programs', QStyle.StandardPixmap.SP_DesktopIcon),
            ('Registry repair', QStyle.StandardPixmap.SP_DialogApplyButton),
            ('Schedule', QStyle.StandardPixmap.SP_FileDialogInfoView),
            ('Settings', QStyle.StandardPixmap.SP_FileDialogListView),
        )
        nav_scroll = QScrollArea()
        self.nav_scroll = nav_scroll
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_host = QWidget()
        nav_items = QVBoxLayout(nav_host)
        nav_items.setContentsMargins(0, 0, 0, 0)
        nav_items.setSpacing(4)
        for i, (title, icon) in enumerate(entries):
            if i in (0, 4, 6):
                nav_items.addSpacing(10)
                nav_items.addWidget(label({0: 'WORKSPACE', 4: 'SYSTEM', 6: 'TOOLS'}[i], kind='eyebrow'))
            b = button(title, lambda checked=False, i=i: self.navigate(i), kind='nav')
            b.setCheckable(True)
            b.setMinimumHeight(40)
            b.setIcon(QIcon(str(brand.BRAND_DIR / f'nav-{i}.svg')))
            self.nav_group.addButton(b, i)
            self.nav_buttons.append(b)
            nav_items.addWidget(b)
        self.nav_buttons[0].setChecked(True)
        self.nav_dial.set_positions(
            [(f'page-{i}', title) for i, (title, icon) in enumerate(entries)])
        self.nav_dial.positionChanged.connect(self.navigate)
        self.nav_dial.positionChanged.connect(
            lambda i: self.nav_dial_caption.setText(entries[i][0].upper()))
        self.nav_dial_caption.setText('HOME')
        nav_items.addStretch(1)
        nav_scroll.setWidget(nav_host)
        nav.addWidget(nav_scroll, 1)
        self.sidebar_footer = QWidget()
        footer = QVBoxLayout(self.sidebar_footer)
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(7)
        footer.addWidget(label('ON THIS COMPUTER', kind='eyebrow'))
        footer.addWidget(label('Your files stay local.\nNo account required.', kind='muted', wrap=True))
        footer.addSpacing(14)
        footer.addWidget(label(f'Version {brand.APP_VERSION}', kind='muted', wrap=True))
        nav.addWidget(self.sidebar_footer)
        shell.addWidget(side)
        self.pages = QStackedWidget()
        main_col = QWidget()
        main_col_layout = QVBoxLayout(main_col)
        main_col_layout.setContentsMargins(0, 0, 0, 0)
        main_col_layout.setSpacing(0)
        main_col_layout.addWidget(self.pages, 1)
        self.receipt_strip = SurfaceFrame('switchboard')
        self.receipt_strip.setObjectName('controlDeck')
        strip = QHBoxLayout(self.receipt_strip)
        strip.setContentsMargins(12, 5, 12, 5)
        strip.setSpacing(10)
        self.receipt_summary = label('No recorded actions yet.', kind='muted')
        strip.addWidget(self.receipt_summary, 1)
        self.receipt_open = button('Latest receipt', self.open_receipt)
        self.receipt_open.setEnabled(False)
        strip.addWidget(self.receipt_open)
        strip.addWidget(button('Recover', lambda: self.navigate(2)))
        main_col_layout.addWidget(self.receipt_strip)
        shell.addWidget(main_col, 1)

    def resizeEvent(self, event):
        if hasattr(self, 'sidebar_footer'):
            self.sidebar_footer.setVisible(self.height() >= 700)
        if hasattr(self, 'cleaner_dial'):
            self.cleaner_dial.setVisible(self.height() >= 700)
        super().resizeEvent(event)

    def _build_home(self):
        self.home = Page('Home', 'Cleanup, recovery, and system tools on this computer.')
        self.home.header.addWidget(button('Settings', lambda: self.navigate(SETTINGS_PAGE)))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(12)
        hero, hero_layout = card(kind='hero')
        self.hero_eyebrow = label('START WITH A READ-ONLY SCAN', kind='eyebrow')
        hero_layout.addWidget(self.hero_eyebrow)
        self.hero_title = label('Review. Clear. Recover.', kind='title', wrap=True)
        hero_layout.addWidget(self.hero_title)
        hero_layout.addWidget(label('Old installers, temporary files, unfinished downloads, and large files. '
                                    'You decide what moves.', kind='muted', wrap=True))
        self.home_paths = label('', kind='muted', wrap=True)
        hero_layout.addWidget(self.home_paths)
        actions = QHBoxLayout()
        self.home_scan = button('Scan my folders', self.home_primary, kind='primary')
        actions.addWidget(self.home_scan)
        actions.addWidget(button('Choose folders', lambda: self.navigate(SETTINGS_PAGE)))
        actions.addStretch(1)
        hero_layout.addLayout(actions)
        body_layout.addWidget(hero)
        metrics = QHBoxLayout()
        self.metric_values = []
        for title, hint in (('FILES TO REVIEW', 'From your latest scan'),
                            ('AVAILABLE TO RESTORE', 'Archived copies on disk'),
                            ('DATA IN ARCHIVE', 'Space moved, not space freed'),
                            ('RECEIPTS ISSUED', 'Proof records on this PC')):
            frame, layout = card()
            frame.material = 'glass'
            frame.setObjectName('metricWell')
            layout.addWidget(label(title, kind='muted'))
            value = label('—', kind='metric')
            layout.addWidget(value)
            layout.addWidget(label(hint, kind='muted', wrap=True))
            self.metric_values.append(value)
            metrics.addWidget(frame, 1)
        body_layout.addLayout(metrics)
        from final_zero.controls import Sparkline
        self.home_sparkline = Sparkline()
        self.home_sparkline.setToolTip('Recorded actions per day, newest on the right.')
        body_layout.addWidget(self.home_sparkline)
        latest, layout = card('Latest recorded action')
        latest.material = 'paper'
        latest.setStyleSheet('QLabel {color:#29353b;}')
        self.home_recent = label('Loading your local history…', kind='muted', wrap=True)
        layout.addWidget(self.home_recent)
        self.home_recovery = label('', kind='muted', wrap=True)
        layout.addWidget(self.home_recovery)
        row = QHBoxLayout()
        self.home_receipt = button('Latest saved receipt', self.open_receipt)
        self.home_receipt.setToolTip('Open the newest saved receipt. It may describe an earlier action; some actions do not create a receipt.')
        row.addWidget(self.home_receipt)
        self._home_recent_page = 3
        self.home_recent_action = button('View activity', self.open_recent_action)
        row.addWidget(self.home_recent_action)
        row.addStretch(1)
        layout.addLayout(row)
        body_layout.addWidget(latest)
        assurance, layout = card('Know exactly what happened')
        self.custody_label = label('Verify that your archived copies are still on disk.', kind='muted', wrap=True)
        layout.addWidget(self.custody_label)
        row = QHBoxLayout()
        self.verify_btn = button('Verify archived copies', lambda: self.refresh_history(verify=True))
        row.addWidget(self.verify_btn)
        row.addWidget(button('View activity', lambda: self.navigate(3)))
        row.addStretch(1)
        layout.addLayout(row)
        body_layout.addWidget(assurance)
        body_layout.addStretch(1)
        scroll.setWidget(body)
        self.home.layout.addWidget(scroll, 1)
        self.pages.addWidget(self.home)
        self._update_paths()

    def _build_cleaner(self):
        self.cleaner = DataPage('Clean files', 'Scan → review → archive or delete. You choose what happens to each selection.', (
            Column('name', 'File'), Column('size', 'Size', True), Column('reason', 'Why it was found'),
            Column('folder', 'Location')), checkable=True,
            empty='Ready when you are.\nScan your folders to find files for review.')
        from final_zero.controls import PritDial
        from final_zero.workflow import WorkflowInstrument
        self.cleaner_workflow = WorkflowInstrument()
        review_top = QHBoxLayout()
        self.cleaner_dial = PritDial()
        review_top.addWidget(self.cleaner_dial, 0, Qt.AlignmentFlag.AlignTop)
        review_top.addWidget(self.cleaner_workflow, 1)
        self.cleaner.work_layout.insertLayout(0, review_top)
        self.scan_btn = button('Scan folders', self.start_scan, kind='primary')
        self.stop_btn = button('Stop scan', self.stop_scan)
        self.stop_btn.hide()
        self.cleaner.header.addWidget(self.scan_btn)
        self.cleaner.header.addWidget(self.stop_btn)
        self.check_visible = button('Check visible', lambda: self.cleaner.model.check_rows(self.cleaner.visible_source_rows()))
        self.clear_checks = button('Clear checks', lambda: self.cleaner.model.check_rows(self.cleaner.model.checked, False))
        self.add_files = button('Add files…', self.add_manual_files)
        self.cleaner.tools.addWidget(self.check_visible)
        self.cleaner.tools.addWidget(self.clear_checks)
        self.cleaner.tools.addWidget(self.add_files)
        self.dedupe = QCheckBox('Separate duplicate files')
        self.dedupe.setToolTip('Compare file content. Every duplicate moved is logged and restorable.')
        filters = QHBoxLayout()
        self.reason_filter = QComboBox()
        for text, value in [('All file categories', ''), ('Temporary files', 'temp'),
                            ('Installers / archives', 'installer/archive'), ('Unfinished downloads', 'partial-download'),
                            ('Large files', 'large-file'), ('Empty files', 'zero-byte'), ('Added manually', 'manual-review')]:
            self.reason_filter.addItem(text, value)
        self.reason_filter.currentIndexChanged.connect(lambda: self.cleaner.proxy.set_predicate(
            (lambda row, reason=self.reason_filter.currentData(): row.get('reason') == reason) if self.reason_filter.currentData() else None))
        self.cleaner.filtersReset.connect(lambda: self.reason_filter.setCurrentIndex(0))
        self.cleaner_dial.set_positions(
            [(f'reason-{i}', self.reason_filter.itemText(i)) for i in range(self.reason_filter.count())])
        self.cleaner_dial.positionChanged.connect(self.reason_filter.setCurrentIndex)
        self.reason_filter.currentIndexChanged.connect(
            lambda i: self.cleaner_dial.set_position(i, emit=False))
        self.cleaner_dial.activated.connect(self._review_first_match)
        self.cleaner_dial.actionRequested.connect(self._cleaner_dial_menu)
        filters.addWidget(self.reason_filter)
        self.category_chips = []
        for i in range(self.reason_filter.count()):
            chip = button('', lambda checked=False, idx=i: self.reason_filter.setCurrentIndex(idx))
            chip.setMinimumHeight(24)
            self.category_chips.append(chip)
            filters.addWidget(chip)
        filters.addStretch(1)
        filters.addWidget(self.dedupe)
        self.cleaner.work_layout.insertLayout(2, filters)
        self.preview_btn = button('Preview receipt', self.preview)
        self.archive_btn = button('Archive checked…', self.archive_checked, kind='primary')
        self.delete_btn = button('Delete checked…', self.delete_checked, kind='danger')
        self.cleaner.footer.addWidget(self.preview_btn)
        self.cleaner.footer.addWidget(self.delete_btn)
        self.cleaner.footer.addWidget(self.archive_btn)
        self.cleaner.model.checkedChanged.connect(self._update_actions)
        self.cleaner.search.textChanged.connect(self._update_actions)
        self.cleaner.detail_actions.addWidget(button('Open file location', lambda: self.open_selected_location(self.cleaner)))
        self.cleaner.detail_actions.addWidget(button('Exclude selected file', self.exclude_selected))
        self._refresh_category_chips()
        self.pages.addWidget(self.cleaner)

    def _refresh_category_chips(self):
        """Show real candidate counts beside each filter category."""
        from collections import Counter
        counts = Counter(row.get('reason') for row in self.cleaner.model.rows)
        for index, chip in enumerate(self.category_chips):
            reason = self.reason_filter.itemData(index)
            label_text = self.reason_filter.itemText(index)
            count = len(self.cleaner.model.rows) if not reason else counts.get(reason, 0)
            chip.setText(f'{label_text} · {count:,}')
            chip.setVisible(bool(count) or not reason)

    def _review_first_match(self, index):
        """Centre press: focus the first row in the dial-selected filter."""
        table = self.cleaner.table
        if table.model().rowCount():
            table.selectRow(0)
            table.setFocus()

    def _cleaner_dial_menu(self, action):
        if action != 'menu':
            return
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        for text, fn in (('Check visible', self.check_visible.click),
                         ('Preview receipt', self.preview),
                         ('Archive checked…', self.archive_checked),
                         ('Delete checked…', self.delete_checked)):
            menu.addAction(text, fn)
        menu.exec(self.cleaner_dial.mapToGlobal(
            self.cleaner_dial.rect().center()))

    def _build_archive(self):
        self.archive = DataPage('Archive & restore', 'A clear inventory of what moved and where it can go back.', (
            Column('name', 'Item'), Column('size', 'Size', True), Column('state', 'Status'),
            Column('when', 'Archived'), Column('src', 'Original location')),
            empty='No archive items match this view.\nChoose All history to see earlier restores and deletions, or archive files to create a recovery copy.')
        self.archive_filter = QComboBox()
        self.archive_filter.setAccessibleName('Archive view')
        for text, mode in [('Restorable copies', 'available'), ('Needs attention', 'attention'),
                           ('Restored items', 'restored'), ('Deleted copies', 'deleted'), ('All history', 'all')]:
            self.archive_filter.addItem(text, mode)
        def filter_archive():
            mode = self.archive_filter.currentData()
            predicates = {
                'available': lambda row: bool(row.get('restorable')),
                'attention': lambda row: row.get('state') in ('Archive copy missing', 'Archive copy changed', 'Destination conflict', 'Pending check'),
                'restored': lambda row: row.get('state') == 'Restored',
                'deleted': lambda row: row.get('state') == 'Deleted from archive',
            }
            self.archive.proxy.set_predicate(predicates.get(mode))
            if hasattr(self, 'tools'):
                self._update_actions()
        self.archive_filter.currentIndexChanged.connect(filter_archive)
        self.archive.filtersReset.connect(lambda: self.archive_filter.setCurrentIndex(self.archive_filter.findData('all')))
        self.archive.tools.addWidget(self.archive_filter)
        filter_archive()
        self.archive_refresh = button('Refresh', self.refresh_history)
        self.archive.header.addWidget(self.archive_refresh)
        self.archive.header.addWidget(button('Rewind a day…', lambda: self.tools.open_rewind()))
        self.archive.header.addWidget(button('Recovery center…', self.open_recovery))
        self.archive.detail_actions.addWidget(button('Open archive location', lambda: self.open_selected_location(self.archive, archived=True)))
        self.restore_btn = button('Restore selected…', self.restore_selected, kind='primary')
        self.prune_btn = button('Delete archived copies…', self.prune_selected, kind='danger')
        self.archive.footer.addWidget(self.prune_btn)
        self.archive.footer.addWidget(self.restore_btn)
        self.archive.table.selectionModel().selectionChanged.connect(self._update_actions)
        self.pages.addWidget(self.archive)

    def _build_activity(self):
        self.activity = DataPage('Activity', 'The actual operation history, including restores and permanent archive deletions.', (
            Column('when', 'When'), Column('action', 'Action'), Column('size', 'Size', True),
            Column('src', 'Original'), Column('dest', 'Destination')),
            empty='No actions recorded yet.\nA scan is read-only; archive and restore operations appear here.')
        self.activity.header.addWidget(button('Refresh', self.refresh_history))
        self.activity_filter = QComboBox()
        self.activity_filter.setAccessibleName('Activity action')
        for text, action in [('All actions', ''), ('Archived', 'archived'), ('Restored', 'restore'),
                             ('Permanently deleted', 'deleted'), ('Recycled', 'trashed'), ('Archive copies deleted', 'prune')]:
            self.activity_filter.addItem(text, action)
        self.activity_filter.currentIndexChanged.connect(lambda: self.activity.proxy.set_predicate(
            (lambda row, action=self.activity_filter.currentData(): row.get('action') == action)
            if self.activity_filter.currentData() else None))
        self.activity.filtersReset.connect(lambda: self.activity_filter.setCurrentIndex(0))
        self.activity.tools.addWidget(self.activity_filter)
        self.export_btn = button('Export proof report…', self.export_audit)
        self.activity.tools.addWidget(self.export_btn)
        self.activity.tools.addWidget(button('Latest receipt', self.open_receipt))
        self.pages.addWidget(self.activity)

    def _build_startup(self):
        self.startup = DataPage('Startup', 'See what launches with Windows. Registry changes keep a backup for re-enabling.', (
            Column('name', 'Program'), Column('state', 'Status'), Column('kind', 'Source'), Column('detail', 'Command or location')),
            empty='Load the Windows startup inventory to get started.')
        self.startup_load = button('Refresh startup', self.load_startup)
        self.startup.header.addWidget(self.startup_load)
        self.startup_filter = QComboBox()
        self.startup_filter.setAccessibleName('Startup source')
        for text, kind in [('All sources', ''), ('Registry entries', 'registry'),
                           ('Startup folders', 'folders'), ('Scheduled tasks', 'tasks'), ('Disabled by Final Zero', 'disabled')]:
            self.startup_filter.addItem(text, kind)
        self.startup_filter.currentIndexChanged.connect(lambda: self.startup.proxy.set_predicate(
            (lambda row, kind=self.startup_filter.currentData(): row.get('kind') == kind)
            if self.startup_filter.currentData() else None))
        self.startup.filtersReset.connect(lambda: self.startup_filter.setCurrentIndex(0))
        self.startup.tools.addWidget(self.startup_filter)
        self.startup_enable = button('Re-enable selected…', lambda: self.change_startup(True))
        self.startup_disable = button('Disable selected…', lambda: self.change_startup(False))
        self.startup.footer.addWidget(self.startup_enable)
        self.startup.footer.addWidget(self.startup_disable)
        self.startup.table.selectionModel().selectionChanged.connect(self._update_actions)
        self.startup.detail_actions.addWidget(label('Computer-wide changes require administrator rights; your own startup entries use your Windows permissions. '
            'Folder shortcuts and scheduled tasks are shown for inspection.', kind='muted', wrap=True))
        self.pages.addWidget(self.startup)

    def _build_programs(self):
        self.programs = DataPage('Programs', 'Review software, remove programs in order, then inspect their leftovers.', (
            Column('name', 'Program'), Column('publisher', 'Publisher'), Column('version', 'Version'),
            Column('size', 'Reported size', True), Column('install_date', 'Installed')),
            empty='Load installed programs to inspect publishers, sizes, and uninstall options.')
        self.programs_load = button('Refresh programs', self.load_programs)
        self.programs.header.addWidget(self.programs_load)
        self.program_queue_btn = button('Removal queue…', self.open_program_queue)
        self.programs.header.addWidget(self.program_queue_btn)
        self.program_filter = QComboBox()
        for text, mode in [('All programs', 'all'), ('Large (1 GB+)', 'large'), ('Installed this month', 'recent'), ('Over a year old', 'old')]:
            self.program_filter.addItem(text, mode)
        def filter_programs():
            import uninstaller
            mode = self.program_filter.currentData()
            self.programs.proxy.set_predicate(None if mode == 'all' else lambda row: bool(uninstaller.filter_programs([row], mode)))
        self.program_filter.currentIndexChanged.connect(filter_programs)
        self.programs.filtersReset.connect(lambda: self.program_filter.setCurrentIndex(0))
        self.programs.tools.addWidget(self.program_filter)
        self.leftovers_btn = button('Find leftover folders…', self.find_leftovers)
        self.programs.tools.addWidget(self.leftovers_btn)
        self.force_btn = button('Force remove…', lambda: self.tools.force_preview(), kind='danger')
        self.force_btn.setParent(self.programs)
        self.force_btn.hide()
        self.program_guidance_btn = button('Local program guidance', self.program_guidance)
        self.program_guidance_btn.setParent(self.programs)
        self.program_guidance_btn.hide()
        self.program_more_menu = QMenu('More program actions', self.programs)
        self.program_more_actions = {}
        for key, title, callback in (
            ('location', 'Open install location', lambda: self.open_selected_location(self.programs)),
            ('guidance', 'Local program guidance', self.program_guidance_btn.click),
            ('force', 'Force remove…', self.force_btn.click),
        ):
            if key == 'force':
                self.program_more_menu.addSeparator()
            self.program_more_actions[key] = self.program_more_menu.addAction(title, callback)
        self.program_more_menu.aboutToShow.connect(self._sync_program_menu)
        self.program_more_btn = button('More actions…', lambda: self.program_more_menu.popup(
            self.program_more_btn.mapToGlobal(self.program_more_btn.rect().bottomLeft())),
            tooltip='Inspect the selected program or review advanced removal options.')
        self.programs.footer.addWidget(self.program_more_btn)
        self.program_uninstall = button('Review removal…', self.uninstall_selected, kind='primary',
                                        tooltip='Review one or more programs before running their official uninstallers in order.')
        self.programs.footer.addWidget(self.program_uninstall)
        self.programs.table.selectionModel().selectionChanged.connect(self._update_actions)
        self.pages.addWidget(self.programs)

    def _sync_program_menu(self):
        rows = self.programs.selected()
        available = not self.runner.task and len(rows) == 1
        self.program_more_actions['location'].setEnabled(available and bool(rows[0].get('install_location')))
        self.program_more_actions['guidance'].setEnabled(available)
        self.program_more_actions['force'].setEnabled(self.force_btn.isEnabled())

    def _build_settings(self):
        self.settings_page = Page('Settings', 'Choose the scope of a scan and where archived files belong.')
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 8, 0)
        locations, layout = card('Scan locations')
        layout.addWidget(label('Only these folders are scanned. The archive is excluded automatically.', kind='muted', wrap=True))
        self.path_list = QListWidget()
        self.path_list.setMinimumHeight(120)
        self.path_list.setMaximumHeight(180)
        self.path_list.addItems([str(p) for p in self.service.config.get('paths', [])])
        layout.addWidget(self.path_list)
        row = QHBoxLayout()
        row.addWidget(button('Add folder…', self.add_scan_folder))
        row.addWidget(button('Remove selected', self.remove_scan_folder))
        row.addStretch(1)
        layout.addLayout(row)
        content_layout.addWidget(locations)
        destination, layout = card('Archive destination')
        layout.addWidget(label('Moving to an archive on the same drive does not free disk space. '
                               'Space is reclaimed when you delete archived copies.', kind='muted', wrap=True))
        row = QHBoxLayout()
        self.archive_edit = QLineEdit(str(self.service.archive_dir))
        self.archive_edit.setAccessibleName('Archive destination')
        row.addWidget(self.archive_edit, 1)
        row.addWidget(button('Browse…', self.choose_archive))
        layout.addLayout(row)
        content_layout.addWidget(destination)
        rules, layout = card('Review rules')
        form = QFormLayout()
        age = self.service.config.get('age_days', {})
        self.temp_age = self._spin(0, 3650, int(age.get('temp', 7)), ' days')
        self.installer_age = self._spin(0, 3650, int(age.get('installers', 30)), ' days')
        self.size_rule = self._spin(1, 1000000, int(self.service.config.get('size_threshold_mb', 200)), ' MB')
        form.addRow('Temporary files older than', self.temp_age)
        form.addRow('Installers older than', self.installer_age)
        form.addRow('Review large files above', self.size_rule)
        layout.addLayout(form)
        self.exclusions = QPlainTextEdit('\n'.join(self.service.config.get('exclude_patterns', [])))
        self.exclusions.setPlaceholderText('Excluded path patterns, one per line (for example: *\\projects\\*)')
        self.exclusions.setAccessibleName('Excluded path patterns')
        self.exclusions.setMaximumHeight(100)
        layout.addWidget(label('Exclusions', kind='muted'))
        layout.addWidget(self.exclusions)
        content_layout.addWidget(rules)
        performance, layout = card('Scanner')
        self.fast_scan = QCheckBox('Use the parallel / incremental scanner')
        self.fast_scan.setChecked(bool(self.service.config.get('performance_scan', False)))
        layout.addWidget(self.fast_scan)
        layout.addWidget(label('The standard scanner is the default. Both scanners run outside the interface thread. '
                               'Incremental mode tracks metadata between scans; unchanged files remain in results.', kind='muted', wrap=True))
        perf = self.service.config.get('performance', {})
        form = QFormLayout()
        self.worker_count = self._spin(0, 32, int(perf.get('max_workers', 0)))
        self.worker_count.setSpecialValueText('Automatic')
        self.memory_limit = self._spin(128, 16384, int(perf.get('memory_limit_mb', 512)), ' MB')
        self.incremental = QCheckBox('Remember unchanged files between scans')
        self.incremental.setChecked(bool(perf.get('incremental', True)))
        form.addRow('Worker threads', self.worker_count)
        form.addRow('Scanner memory limit', self.memory_limit)
        form.addRow(self.incremental)
        layout.addLayout(form)
        row = QHBoxLayout()
        row.addWidget(button('Benchmark scanner…', self.benchmark_scanner))
        row.addWidget(button('Clear scanner caches…', self.clear_scanner_caches))
        layout.addLayout(row)
        content_layout.addWidget(performance)
        from final_zero.tray_preferences import TrayPreferences
        self.tray_preferences = TrayPreferences(self.service.config.get('desktop', {}).get('tray_monitor'))
        content_layout.addWidget(self.tray_preferences)
        desktop, layout = card('Desktop behavior')
        self.close_to_tray = QCheckBox('Close the window to the tray; use Quit to exit')
        self.close_to_tray.setChecked(bool(self.service.config.get('desktop', {}).get('close_to_tray', False)))
        layout.addWidget(self.close_to_tray)
        layout.addWidget(label('If the tray is unavailable, Final Zero stays accessible and closing the window exits normally.', kind='muted', wrap=True))
        layout.addWidget(button('Explorer context menus…', self.open_explorer_menus))
        layout.addWidget(button('App diagnostics', lambda: self.runner.start('diagnostics', lambda cancel, progress: self.service.diagnostics())))
        content_layout.addWidget(desktop)
        content_layout.addStretch(1)
        scroll.setWidget(content)
        self.settings_page.layout.addWidget(scroll, 1)
        self.settings_section = QComboBox()
        sections = {'Scan locations': locations, 'Archive destination': destination,
                    'Review rules': rules, 'Scanner': performance,
                    'Tray monitor': self.tray_preferences, 'Desktop behavior': desktop}
        self.settings_section.addItems(list(sections))
        self.settings_section.setAccessibleName('Settings section')
        self.settings_section.currentTextChanged.connect(
            lambda name: scroll.verticalScrollBar().setValue(sections[name].y()))
        self.settings_page.header.addWidget(self.settings_section)
        row = QHBoxLayout()
        self.settings_status = label(str(self.service.config_path), kind='muted', wrap=True)
        self.settings_page.layout.addWidget(self.settings_status)
        row.addWidget(button('Open data folder', lambda: self.open_location(self.service.config_path.parent)))
        row.addStretch(1)
        row.addWidget(button('Discard changes', self.discard_settings))
        self.save_btn = button('Save settings', self.save_settings, kind='primary')
        row.addWidget(self.save_btn)
        self.save_scan_btn = button('Save and scan', lambda: self.save_settings(scan_after=True))
        row.addWidget(self.save_scan_btn)
        self.settings_page.layout.addLayout(row)
        self.pages.addWidget(self.settings_page)
        from final_zero.settings_draft import SettingsDraft
        self.settings_draft = SettingsDraft(self)

    @staticmethod
    def _spin(minimum, maximum, value, suffix=''):
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        spin.setSuffix(suffix)
        return spin

    def _build_menu(self):
        file_menu = self.menuBar().addMenu('File')
        for text, action in (('Open archive folder', lambda: self.open_location(self.service.archive_dir)),
                             ('Open receipt file…', self.open_receipt_file),
                             ('Open latest receipt', self.open_receipt), ('Export proof report…', self.export_audit),
                             ('Hide to tray', lambda: self.tray.hide_window()),
                             ('Settings', lambda: self.navigate(SETTINGS_PAGE)), ('Exit', self.request_quit)):
            file_menu.addAction(text, action)
        tools_menu = self.menuBar().addMenu('Tools')
        for text, action in (('Registry repair', lambda: self.navigate(6)),
                             ('Recovery center…', self.open_recovery),
                             ('Program removal queue…', self.open_program_queue),
                             ('Shadow State…', self.open_monitor),
                             ('Schedule cleanup', lambda: self.navigate(7)),
                             ('Explorer context menus…', self.open_explorer_menus),
                             ('Rewind a day…', self.tools.open_rewind),
                             ('Verify custody', lambda: self.refresh_history(verify=True)),
                             ('Receipt library…', self.open_receipt_library)):
            tools_menu.addAction(text, action)
        help_menu = self.menuBar().addMenu('Help')
        help_menu.addAction('Diagnostics', lambda: self.runner.start('diagnostics', lambda cancel, progress: self.service.diagnostics()))
        help_menu.addAction('About Final Zero', lambda: self.show_text('About Final Zero',
            f'{brand.APP_DISPLAY} {brand.APP_VERSION}\n{brand.PROOF_FOUNDRY_BYLINE}\n\n'
            'A native Qt / PySide6 desktop app.\nArchive-first cleanup with local history and receipts.'))
        refresh = QAction('Refresh', self)
        refresh.setShortcut(QKeySequence.StandardKey.Refresh)
        refresh.triggered.connect(self.refresh_current)
        self.addAction(refresh)
        find = QAction('Find', self)
        find.setShortcut(QKeySequence.StandardKey.Find)
        find.triggered.connect(self.focus_search)
        self.addAction(find)

    def open_monitor(self):
        from final_zero.companion import launch_monitor
        try:
            launch_monitor()
        except FileNotFoundError:
            filename, _ = QFileDialog.getOpenFileName(self, 'Choose Shadow State', '', 'Shadow State (ShadowState.exe)')
            if filename:
                try:
                    launch_monitor(selected_executable=filename)
                except (OSError, ValueError) as error:
                    self.show_text('Shadow State could not start', str(error))
        except (OSError, ValueError) as error:
            self.show_text('Shadow State could not start', str(error))
    def navigate(self, index):
        self.pages.setCurrentIndex(index)
        self.nav_buttons[index].setChecked(True)
        self.nav_dial.set_position(index, emit=False)
        entries = ('HOME', 'CLEAN FILES', 'ARCHIVE / RESTORE', 'ACTIVITY', 'STARTUP',
                   'PROGRAMS', 'REGISTRY REPAIR', 'SCHEDULE', 'SETTINGS')
        if index < len(entries):
            self.nav_dial_caption.setText(entries[index])
        self.nav_scroll.ensureWidgetVisible(self.nav_buttons[index], 0, 8)
        self._pending_inventory_page = None
        if self.runner.task and (
                (index == 4 and not getattr(self, '_startup_loaded', False))
                or (index == 5 and not getattr(self, '_programs_loaded', False))
                or index == SCHEDULE_PAGE):
            self._pending_inventory_page = index
        if not self.runner.task:
            if index == 4 and not getattr(self, '_startup_loaded', False):
                self.load_startup()
            elif index == 5 and not getattr(self, '_programs_loaded', False):
                self.load_programs()
            elif index == SCHEDULE_PAGE:
                self.tools.load_schedule()

    def _load_pending_inventory(self):
        index = self._pending_inventory_page
        if index is None or self.runner.task or self._close_pending:
            return
        self._pending_inventory_page = None
        if self.pages.currentIndex() == index:
            self.navigate(index)

    def focus_search(self):
        page = self.pages.currentWidget()
        if isinstance(page, DataPage):
            page.search.setFocus()
            page.search.selectAll()

    def refresh_current(self):
        index = self.pages.currentIndex()
        if index == 4:
            self.load_startup()
        elif index == 5:
            self.load_programs()
        elif index == 6:
            self.tools.scan_registry()
        elif index == 7:
            self.tools.load_schedule()
        else:
            self.refresh_history()

    def _update_paths(self):
        paths = self.service.config.get('paths', [])
        self.home_paths.setText(f'{len(paths)} scan {"location" if len(paths) == 1 else "locations"}\n' + '\n'.join(str(p) for p in paths[:3])
                                + (f'\n+ {len(paths) - 3} more' if len(paths) > 3 else ''))

    def _update_actions(self, *args):
        busy = bool(self.runner.task)
        checked = len(self.cleaner.model.checked)
        for b in (self.home_scan, self.scan_btn, self.add_files, self.check_visible, self.clear_checks,
                  self.archive_refresh, self.verify_btn, self.startup_load, self.programs_load, self.export_btn):
            b.setEnabled(not busy)
        self.preview_btn.setEnabled(not busy and checked > 0)
        self.archive_btn.setEnabled(not busy and checked > 0)
        self.delete_btn.setEnabled(not busy and checked > 0)
        self.home_receipt.setEnabled(not busy and bool(self.state.get('latest_receipt')))
        self.dedupe.setEnabled(not busy)
        self.cleaner.table.setEnabled(not busy)
        self.settings_page.setEnabled(not busy)
        self.archive.summary.setText(f'{self.archive.proxy.rowCount():,} shown · {self.archive.model.rowCount():,} history item(s) · '
                                     f'{self.state.get("available_count", 0):,} available to restore')
        self.cleaner.summary.setText(f'{self.cleaner.model.rowCount():,} found · {checked:,} checked · '
                                     f'{engine.human_size(self.cleaner.model.checked_bytes)} selected')
        selected = self.archive.selected()
        available = bool(selected) and all(r.get('restorable') for r in selected)
        self.restore_btn.setEnabled(not busy and available)
        self.prune_btn.setEnabled(not busy and bool(selected))
        rows = self.startup.selected()
        one = rows[0] if len(rows) == 1 else {}
        live_system = self.service.sandbox_root is None
        self.startup_enable.setEnabled(not busy and live_system and one.get('kind') == 'disabled')
        self.startup_disable.setEnabled(not busy and live_system and one.get('kind') == 'registry'
            and one.get('key', '').lower().endswith('currentversion\\run'))
        programs = self.programs.selected()
        self.program_more_btn.setEnabled(not busy and len(programs) == 1)
        self.program_guidance_btn.setEnabled(not busy and len(programs) == 1)
        self.program_uninstall.setEnabled(not busy and live_system and bool(programs)
            and all(p.get('uninstall_string') or p.get('quiet_uninstall_string') for p in programs))
        self.program_queue_btn.setEnabled(not busy or self.runner.kind == 'program-queue-run')
        self.leftovers_btn.setEnabled(not busy and live_system and (len(programs) == 1 or self._last_uninstalled_program is not None))
        self.force_btn.setEnabled(not busy and live_system and len(programs) == 1
            and bool(programs[0].get('hive') and programs[0].get('key') and programs[0].get('subkey')))
        count = self.cleaner.model.rowCount()
        files = f'{count:,} {"file" if count == 1 else "files"}'
        self.home_scan.setText(f'Review {files}' if count else 'Scan my folders')
        self.hero_title.setText(f'{files} ready for review.' if count else 'Review. Clear. Recover.')
        self.hero_eyebrow.setText('REVIEW BEFORE YOU MOVE' if count else 'START WITH A READ-ONLY SCAN')
        self.tools.update_actions()
        self._sync_cleaner_workflow()
        if hasattr(self, 'tray'):
            self.tray.refresh()
        if getattr(self, 'explorer_dialog', None) is not None:
            self.explorer_dialog.update_actions()

    def home_primary(self):
        if self.cleaner.model.rowCount():
            self.navigate(1)
        else:
            self.start_scan()

    def open_recent_action(self):
        self.navigate(self._home_recent_page)
        actions = self.state.get('actions') or []
        page = self.pages.currentWidget()
        if not actions or not isinstance(page, DataPage):
            return
        entry = actions[0]
        page.clear_filters()
        matches = [i for i, row in enumerate(page.model.rows)
                   if (row.get('event_id') == entry['event_id'] if entry.get('event_id') else
                       all(row.get(key) == entry.get(key) for key in ('src', 'dest', 'when', 'action')))]
        if len(matches) == 1:
            index = page.proxy.mapFromSource(page.model.index(matches[0], 0))
            if index.isValid():
                page.table.selectRow(index.row())
                page.table.scrollTo(index)
                page.table.setFocus()

    def _sync_cleaner_workflow(self):
        instrument = self.cleaner_workflow
        kind = self.runner.kind if self.runner.task else ''
        incomplete = self.last_scan is not None and (self.last_scan.get('stopped') or any(
            self.last_scan.get('progress', {}).get(key)
            for key in ('limit_reached', 'summarized_folders', 'skipped_folders')))
        review_text = ('Partial scan · ' if incomplete else '') + (
            f'{self.cleaner.model.rowCount():,} candidates · {len(self.cleaner.model.checked):,} checked · '
            f'{engine.human_size(self.cleaner.model.checked_bytes)} selected')
        if kind == 'scan':
            progress = self._workflow_progress
            instrument.set_state('scanning', f'{progress.get("files_checked", 0):,} files checked · '
                                 f'{progress.get("candidates_found", 0):,} candidates found · nothing moved')
        elif kind in ('archive', 'delete', 'preview', 'manual'):
            message = {'archive': 'Archiving the checked files · waiting for recorded results',
                       'delete': 'Deleting the reviewed files · waiting for recorded results',
                       'preview': 'Preparing a receipt preview · nothing moved',
                       'manual': 'Inspecting the files you added · nothing moved'}[kind]
            instrument.set_state('working', message, step=1 if kind in ('preview', 'manual') else 2)
        elif self._workflow_error:
            instrument.set_state('attention', self._workflow_error)
        elif self.cleaner.model.checked:
            instrument.set_state('review', review_text)
        elif self._workflow_result:
            result = self._workflow_result
            instrument.set_state('receipt' if result['complete'] else 'attention', result['message'])
        elif self.cleaner.model.rowCount():
            instrument.set_state('review', review_text)
        elif self.last_scan is not None:
            instrument.set_state('attention' if incomplete else 'idle',
                'Scan stopped or incomplete · review the locations before trying again.' if incomplete else
                'Scan complete · no candidates found. Adjust the rules or add files to review.')
        else:
            instrument.set_state('idle', 'Ready · scan folders to build a review list. Nothing moves without review.')

    @Slot(bool, str)
    def _busy(self, busy, kind):
        if self.program_queue_dialog is not None:
            self.program_queue_dialog.set_busy(busy, queue_running=kind == 'program-queue-run')
        if self.recovery_dialog is not None:
            self.recovery_dialog.set_busy(busy)
        if busy and kind in ('scan', 'manual', 'preview', 'archive', 'delete'):
            self._workflow_error = ''
            self._workflow_result = None
            if kind == 'scan':
                self._workflow_progress = {}
        if hasattr(self, 'status_lamp'):
            self.status_lamp.set_state('busy' if busy else 'ready')
        self.progress_bar.setVisible(busy)
        self.progress_bar.setRange(0, 0 if busy else 1)
        self.stop_btn.setVisible(busy and kind in ('scan', 'benchmark'))
        if busy:
            descriptions = {'scan': 'Scanning selected folders…', 'archive': 'Archiving checked files…', 'delete': 'Deleting reviewed files…',
                            'restore': 'Restoring selected files…', 'prune': 'Deleting selected archived copies…',
                            'uninstall': 'Waiting for the program’s uninstaller. Complete its Windows dialog.',
                            'program-queue-run': 'Running the reviewed removal queue. Complete the vendor’s Windows dialog.',
                            'recovery-load': 'Checking recovery copies and startup backups…',
                            'recovery-restore': 'Restoring the reviewed recovery items…',
                            'startup': 'Loading Windows startup entries…', 'programs': 'Loading installed programs…',
                            'leftovers': 'Looking for matching leftover folders…',
                            'leftovers-archive': 'Archiving reviewed leftover folders…',
                            'settings': 'Saving settings…', 'preview': 'Preparing receipt preview…',
                            'registry-scan': 'Checking registry references…', 'registry-repair': 'Backing up and repairing checked registry references…',
                            'force-preview': 'Finding force-remove targets…', 'force-apply': 'Applying reviewed force removal…',
                            'schedule-save': 'Registering the Windows schedule…',
                            'verify': 'Checking archived copies…'}
            self.statusBar().showMessage(descriptions.get(kind, 'Loading local data…'))
        self._update_actions()
        if not busy and self._close_pending:
            QTimer.singleShot(0, self.close)

    @Slot(object)
    def _progress(self, progress):
        if 'program_queue' in progress:
            self._set_program_queue(progress['program_queue'])
            self.statusBar().showMessage(progress['program_queue'].get('message', 'Waiting for the program’s uninstaller…'))
            return
        if self.runner.kind == 'recovery-restore':
            self.statusBar().showMessage(str(progress.get('message', 'Restoring reviewed recovery items…')))
            return
        if self.runner.kind == 'scan':
            self._workflow_progress = dict(progress)
            self._sync_cleaner_workflow()
        self.statusBar().showMessage(f'Scanning · {progress.get("files_checked", 0):,} files checked · '
            f'{progress.get("candidates_found", 0):,} candidates · {progress.get("elapsed_s", 0):.1f}s')
        folder = progress.get('current_folder')
        if folder:
            self.cleaner.summary.setToolTip(str(folder))
            self.cleaner.summary.setText(self.cleaner.summary.fontMetrics().elidedText(
                str(folder), Qt.TextElideMode.ElideMiddle, max(120, self.cleaner.summary.width())))

    def start_scan(self):
        if self.runner.task:
            return
        if self.settings_draft.dirty:
            self._review_scan_settings('You have unsaved settings. Choose Save and scan to use them, '
                                       'or Discard changes to keep the saved folders and rules.')
            return
        if not self.service.config.get('paths'):
            self._review_scan_settings('Choose at least one scan folder, then select Save and scan.')
            return
        self.navigate(1)
        self.runner.start('scan', self.service.scan)

    def _review_scan_settings(self, message):
        self.navigate(SETTINGS_PAGE)
        self.settings_section.setCurrentText('Scan locations')
        self.settings_status.setText(message)
        self.statusBar().showMessage(message)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def stop_scan(self):
        if self.runner.kind in ('scan', 'benchmark'):
            self.runner.stop()
            self.statusBar().showMessage('Stopping the scan operation…')
            self.stop_btn.setEnabled(False)

    def refresh_history(self, checked=False, *, verify=False):
        self.runner.start('verify' if verify else 'history', lambda cancel, progress: self.service.snapshot(verify))

    def add_manual_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, 'Add files for archive review')
        if not paths:
            return
        def work(cancel, progress):
            items = []
            for text in paths:
                path = Path(text)
                if path.is_symlink() or not path.is_file():
                    continue
                stat = path.stat()
                items.append({'path': str(path), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns, 'reason': 'manual-review'})
            return items
        self.runner.start('manual', work)

    @staticmethod
    def _candidate_rows(items):
        return [dict(c, name=Path(c['path']).name, folder=str(Path(c['path']).parent)) for c in items]

    def preview(self):
        items = self.cleaner.model.checked_records()
        if items:
            self.runner.start('preview', lambda cancel, progress: self.service.preview(items))

    def exclude_selected(self):
        rows = self.cleaner.selected()
        if not rows or self.runner.task:
            return
        self._excluded_paths = [r['path'] for r in rows]
        patterns = list(dict.fromkeys(self.service.config.get('exclude_patterns', []) + self._excluded_paths))
        self.runner.start('exclude', lambda cancel, progress: self.service.save_settings({'exclude_patterns': patterns}))

    def archive_checked(self):
        if self.runner.task:
            return
        items = self.cleaner.model.checked_records()
        if not items:
            return
        size = sum(int(c.get('size') or 0) for c in items)
        if not self.confirm('Archive checked files?',
            f'Move {len(items):,} file(s), {engine.human_size(size)}, to:\n{self.service.archive_dir}\n\n'
            'The originals move into the archive. Same-drive moves do not free disk space. '
            'Every successful move is recorded for restore.', details='\n'.join(c['path'] for c in items)):
            return
        dedupe = self.dedupe.isChecked()
        self.runner.start('archive', lambda cancel, progress: self.service.archive(items, dedupe))

    def restore_selected(self):
        rows = self.archive.selected()
        if not rows or not all(r.get('restorable') for r in rows) or self.runner.task:
            return
        if self.confirm('Restore selected items?', f'Return {len(rows)} item(s) to their original locations?\n\n'
                        'An existing file at the original path will be preserved with a unique conflict name.',
                        details='\n'.join(r['src'] for r in rows)):
            self.runner.start('restore', lambda cancel, progress: self.service.restore(rows))

    def delete_checked(self):
        items = self.cleaner.model.checked_records()
        if not items or self.runner.task:
            return
        from final_zero.delete_dialog import DeleteDialog
        dialog = DeleteDialog(self, items)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            permanent = dialog.permanent
            self.runner.start('delete', lambda cancel, progress: self.service.delete(items, permanent=permanent))

    def prune_selected(self):
        rows = self.archive.selected()
        if not rows or self.runner.task:
            return
        self.runner.start('prune-preview', lambda cancel, progress: self.service.preview_prune(rows))

    def load_startup(self):
        self.runner.start('startup', lambda cancel, progress: self.service.startup())

    def change_startup(self, enabled):
        rows = self.startup.selected()
        if len(rows) != 1 or self.runner.task:
            return
        action = 'Re-enable' if enabled else 'Disable'
        if self.confirm(f'{action} startup entry?', f'{action} {rows[0]["name"]} at Windows startup?'):
            self.runner.start('startup-change', lambda cancel, progress: self.service.set_startup_enabled(rows[0], enabled))

    def load_programs(self):
        self.runner.start('programs', lambda cancel, progress: self.service.program_inventory())

    def uninstall_selected(self):
        rows = self.programs.selected()
        if not rows or self.runner.task:
            return
        self.runner.start('program-queue-prepare', lambda cancel, progress: self.service.prepare_program_queue(rows))

    def _set_program_queue(self, queue):
        self._program_queue_state = queue or {}
        if self.program_queue_dialog is not None:
            self.program_queue_dialog.set_queue(self._program_queue_state)
        needs_attention = any(item.get('status') in ('running', 'awaiting_completion', 'interrupted', 'restart_required', 'failed', 'blocked', 'needs_review')
                              for item in self._program_queue_state.get('items', []))
        self.program_queue_btn.setText('Review removal results…' if needs_attention else 'Removal queue…')

    def open_program_queue(self):
        if self.program_queue_dialog is not None:
            self.program_queue_dialog.show()
            self.program_queue_dialog.raise_()
        elif not self.runner.task:
            self.runner.start('program-queue-load', lambda cancel, progress: self.service.saved_program_queue())
        elif self.runner.kind == 'program-queue-run':
            self._show_program_queue(self._program_queue_state)

    def _show_program_queue(self, queue):
        self._set_program_queue(queue)
        if self.program_queue_dialog is None:
            from final_zero.programs import ProgramQueueDialog
            dialog = ProgramQueueDialog(self, queue)
            self.program_queue_dialog = dialog
            self._dialogs.append(dialog)
            dialog.startRequested.connect(self._run_program_queue)
            dialog.stopRequested.connect(self._stop_program_queue)
            dialog.retryRequested.connect(self._retry_program_queue)
            dialog.refreshRequested.connect(self._refresh_program_queue)
            dialog.leftoversRequested.connect(self._queue_leftovers)
            def finished():
                if dialog in self._dialogs:
                    self._dialogs.remove(dialog)
                self.program_queue_dialog = None
            dialog.finished.connect(finished)
        self.program_queue_dialog.set_busy(bool(self.runner.task), queue_running=self.runner.kind == 'program-queue-run')
        self.program_queue_dialog.show()
        self.program_queue_dialog.raise_()

    def _run_program_queue(self):
        if self.runner.task:
            return
        active = any(item.get('status') in ('starting', 'running', 'awaiting_completion')
                     for item in self._program_queue_state.get('items', []))
        if active or self.confirm('Start reviewed program removal?',
                'Run the queued official uninstallers, one at a time?\n\n'
                'Complete any Windows or vendor dialogs. Final Zero cannot undo a vendor uninstall. '
                'Stop queue leaves the active uninstaller running and prevents later programs from starting.',
                details='\n'.join(item['entry'].get('name', '') for item in self._program_queue_state.get('items', []))):
            self.runner.start('program-queue-run', self.service.run_program_queue)

    def _stop_program_queue(self):
        if self.runner.kind == 'program-queue-run':
            self.runner.stop()

    def _retry_program_queue(self, item_ids):
        if not self.runner.task and item_ids:
            self.runner.start('program-queue-prepare', lambda cancel, progress: self.service.retry_program_queue(item_ids))

    def _refresh_program_queue(self):
        if not self.runner.task:
            self.runner.start('program-queue-load', lambda cancel, progress: self.service.saved_program_queue())

    def _queue_leftovers(self, program):
        if not self.runner.task:
            self._last_uninstalled_program = program
            self.runner.start('leftovers', lambda cancel, progress: self.service.find_leftovers(program, cancel))

    def open_recovery(self):
        if self.recovery_dialog is not None:
            self.recovery_dialog.show()
            self.recovery_dialog.raise_()
        elif not self.runner.task:
            self._refresh_recovery()

    def _refresh_recovery(self):
        if not self.runner.task:
            from final_zero.recovery import load_recovery
            self.runner.start('recovery-load', lambda cancel, progress: load_recovery(self.service))

    def _restore_recovery(self, rows):
        if self.runner.task or not rows:
            return
        if self.confirm('Restore reviewed recovery items?',
                f'Restore {len(rows)} selected item(s)?\n\n'
                + '\n\n'.join(dict.fromkeys(row.get('explanation', '') for row in rows)),
                details='\n\n'.join(f'{row.get("name", "Recovery item")}\n{row.get("src", "")}' for row in rows)):
            from final_zero.recovery import restore_recovery
            self.runner.start('recovery-restore', lambda cancel, progress: restore_recovery(self.service, rows, cancel, progress))

    def _show_recovery(self, result):
        if self.recovery_dialog is None:
            from final_zero.recovery import RecoveryDialog
            dialog = RecoveryDialog(self, result)
            self.recovery_dialog = dialog
            self._dialogs.append(dialog)
            dialog.refreshRequested.connect(self._refresh_recovery)
            dialog.restoreRequested.connect(self._restore_recovery)
            def finished():
                if dialog in self._dialogs:
                    self._dialogs.remove(dialog)
                self.recovery_dialog = None
            dialog.finished.connect(finished)
        else:
            self.recovery_dialog.set_result(result)
        self.recovery_dialog.set_busy(bool(self.runner.task))
        self.recovery_dialog.show()

    def program_guidance(self):
        rows = self.programs.selected()
        if len(rows) == 1:
            self.runner.start('program-guidance', lambda cancel, progress: self.service.program_guidance(rows[0]))

    def find_leftovers(self):
        if self.runner.task:
            return
        rows = self.programs.selected()
        program = rows[0] if len(rows) == 1 else self._last_uninstalled_program
        if program:
            self.runner.start('leftovers', lambda cancel, progress: self.service.find_leftovers(program, cancel))

    def _show_leftovers(self, result):
        dialog = QDialog(self)
        dialog.setWindowTitle(f'Leftover review — {result["program"]["name"]}')
        dialog.resize(1100, 640)
        layout = QVBoxLayout(dialog)
        page = DataPage('Review leftover folders',
            'Name matches need your review. Close the program first; moving its data can affect it. '
            'Every folder starts unchecked and can be restored after archiving.',
            (Column('name', 'Folder'), Column('size', 'Size', True), Column('path', 'Full path')),
            checkable=True, empty='No matching leftover folders found in the standard application locations.')
        page.detail_actions.addWidget(button('Open folder location', lambda: self.open_selected_location(page)))
        layout.addWidget(page)
        self._leftovers_page = page
        action = button('Archive checked folders…', lambda: self._archive_leftover_selection(page), kind='primary')
        action.setEnabled(False)
        page.model.checkedChanged.connect(lambda: action.setEnabled(bool(page.model.checked) and not self.runner.task))
        page.tools.addWidget(button('Clear checks', lambda: page.model.check_rows(page.model.checked, False)))
        page.footer.addWidget(button('Close', dialog.close))
        delete_action = button('Delete checked folders…', lambda: self._delete_leftover_selection(page), kind='danger')
        delete_action.setEnabled(False)
        page.model.checkedChanged.connect(lambda: delete_action.setEnabled(bool(page.model.checked) and not self.runner.task))
        page.footer.addWidget(delete_action)
        page.footer.addWidget(action)
        page.model.replace(result['rows'])
        page.summary.setText(f'{len(result["rows"])} candidate folder(s). Check only the folders you want to move.')
        self._dialogs.append(dialog)
        def finished():
            if self._leftovers_page is page:
                self._leftovers_page = None
            if dialog in self._dialogs:
                self._dialogs.remove(dialog)
        dialog.finished.connect(finished)
        dialog.show()

    def _archive_leftover_selection(self, page):
        rows = page.model.checked_records()
        if not rows or self.runner.task:
            return
        if self.confirm('Archive reviewed leftover folders?',
            f'Move {len(rows)} selected folder(s) into the Final Zero archive?\n\n'
            'Review the full paths. Program data may still be in use. You can restore successful moves.',
            details='\n'.join(r['path'] for r in rows)):
            self.runner.start('leftovers-archive', lambda cancel, progress: self.service.archive_leftovers(rows))

    def add_scan_folder(self):
        path = QFileDialog.getExistingDirectory(self, 'Add a scan folder')
        existing = [self.path_list.item(i).text() for i in range(self.path_list.count())]
        if path and path not in existing:
            self.path_list.addItem(path)

    def _delete_leftover_selection(self, page):
        rows = page.model.checked_records()
        if not rows or self.runner.task:
            return
        if not self.confirm('Review permanent folder deletion',
            f'Permanently delete {len(rows)} checked leftover folder(s), including all contents?\n\n'
            'There will be no archive or recoverable copy.', details='\n'.join(r['path'] for r in rows)):
            return
        text, ok = QInputDialog.getText(self, 'Delete leftover folders permanently', 'Type DELETE to confirm:')
        if ok and text == 'DELETE':
            self.runner.start('leftovers-delete', lambda cancel, progress: self.service.delete_leftovers(rows))

    def remove_scan_folder(self):
        row = self.path_list.currentRow()
        if row >= 0:
            self.path_list.takeItem(row)

    def choose_archive(self):
        path = QFileDialog.getExistingDirectory(self, 'Choose archive destination', self.archive_edit.text())
        if path:
            self.archive_edit.setText(path)

    def settings_values(self):
        return {'paths': [self.path_list.item(i).text() for i in range(self.path_list.count())],
                   'archive_dir': self.archive_edit.text(),
                   'age_days': {'temp': self.temp_age.value(), 'installers': self.installer_age.value()},
                   'size_threshold_mb': self.size_rule.value(),
                   'exclude_patterns': [p.strip() for p in self.exclusions.toPlainText().splitlines() if p.strip()],
                   'performance_scan': self.fast_scan.isChecked(),
                   'desktop': dict(self.service.config.get('desktop', {}),
                       close_to_tray=self.close_to_tray.isChecked(), tray_monitor=self.tray_preferences.values()),
                   'performance': dict(self.service.config.get('performance', {}),
                       max_workers=self.worker_count.value(), memory_limit_mb=self.memory_limit.value(),
                       incremental=self.incremental.isChecked())}

    def save_settings(self, checked=False, *, scan_after=False):
        if self.runner.task:
            return
        updates = self.settings_values()
        self._scan_after_settings = scan_after
        self.runner.start('settings', lambda cancel, progress: self.service.save_settings(updates))

    def discard_settings(self):
        cfg = self.service.config
        self.path_list.clear()
        self.path_list.addItems(cfg.get('paths', []))
        self.archive_edit.setText(str(self.service.archive_dir))
        age, perf = cfg.get('age_days', {}), cfg.get('performance', {})
        self.temp_age.setValue(int(age.get('temp', 7)))
        self.installer_age.setValue(int(age.get('installers', 30)))
        self.size_rule.setValue(int(cfg.get('size_threshold_mb', 200)))
        self.exclusions.setPlainText('\n'.join(cfg.get('exclude_patterns', [])))
        self.fast_scan.setChecked(bool(cfg.get('performance_scan', False)))
        self.worker_count.setValue(int(perf.get('max_workers', 0)))
        self.memory_limit.setValue(int(perf.get('memory_limit_mb', 512)))
        self.incremental.setChecked(bool(perf.get('incremental', True)))
        self.close_to_tray.setChecked(bool(cfg.get('desktop', {}).get('close_to_tray', False)))
        self.tray_preferences.set_values(cfg.get('desktop', {}).get('tray_monitor'))
        self.settings_draft.capture()
        self.settings_status.setText('Unsaved changes discarded.')

    def open_receipt(self):
        path = self.state.get('latest_receipt')
        if path:
            self.runner.start('receipt', lambda cancel, progress: receipts.read_receipt(path))
        else:
            self.statusBar().showMessage('No receipt exists yet. Completed archive operations create one.')

    def benchmark_scanner(self):
        if self.confirm('Benchmark saved scan folders?', 'Read the saved scan folders twice to compare full and incremental scanning?\n\nFiles will remain unchanged.'):
            self.runner.start('benchmark', lambda cancel, progress: self.service.benchmark(cancel))

    def clear_scanner_caches(self):
        if self.confirm('Clear scan caches?', 'Reset Final Zero’s scan and duplicate metadata caches?\n\nYour files, receipts, and history remain in place.'):
            self.runner.start('cache-clear', lambda cancel, progress: self.service.clear_caches())

    def open_receipt_file(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Open receipt', filter='Final Zero receipts (*.finalzero-receipt *.txt)')
        if path:
            self._open_receipt_viewer(path)

    def _open_receipt_viewer(self, path):
        from receipt_desktop.viewer import ReceiptViewerApp
        viewer = ReceiptViewerApp(str(path))
        viewer.setParent(self, Qt.WindowType.Window)
        viewer.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._dialogs.append(viewer)
        viewer.destroyed.connect(lambda: self._dialogs.remove(viewer) if viewer in self._dialogs else None)
        viewer.show()

    def open_receipt_library(self):
        self.runner.start('receipt-library', lambda cancel, progress: [
            {'name': p.name, 'path': str(p), 'size': p.stat().st_size} for p in receipts.list_receipt_files(receipts.RECEIPT_DIR)])

    def export_audit(self):
        if self.runner.task:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Export proof report', 'final-zero-proof.html', 'HTML report (*.html)')
        if not path:
            return
        def work(cancel, progress):
            import audit
            import cleanup_log_io
            import ledger
            actions = cleanup_log_io.read_entries(self.service.log_path)
            feed = ledger.build_activity_feed(actions)
            custody = self.service.snapshot(verify=True)['custody']
            audit.export_html_audit(feed, custody, ledger.summarize_feed(feed),
                ledger.trust_score(custody['verified'], custody['total']), Path(path))
            return path
        self.runner.start('export', work)

    def open_selected_location(self, page, archived=False):
        rows = page.selected()
        if not rows:
            return
        row = rows[0]
        path = row.get('dest') if archived else (row.get('path') or row.get('install_location') or row.get('src'))
        if path and not path.startswith('REGISTRY::'):
            p = Path(path)
            self.open_location(p if p.is_dir() else p.parent)

    def open_location(self, path):
        path = Path(path)
        if not path.exists():
            self.statusBar().showMessage('That folder is not currently available on disk.')
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve()))):
            self.statusBar().showMessage('Windows could not open that folder.')

    def confirm(self, title, text, *, details=''):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(text)
        box.setIcon(QMessageBox.Icon.Question)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if details:
            box.setDetailedText(details)
        return box.exec() == QMessageBox.StandardButton.Yes

    def show_text(self, title, text):
        max_chars = 1_000_000
        if len(text) > max_chars:
            text = text[:max_chars] + '\n\nDisplay limit reached. The complete record remains in the saved file.'
        dlg = TextDialog(self, title, text)
        self._dialogs.append(dlg)
        dlg.finished.connect(lambda result, dlg=dlg: self._dialogs.remove(dlg) if dlg in self._dialogs else None)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.show()

    def _apply_snapshot(self, snapshot):
        self.state = snapshot
        self.archive.model.replace(snapshot['records'])
        self.activity.model.replace(snapshot['actions'])
        self.activity.summary.setText(f'{len(snapshot["actions"]):,} recorded action(s)')
        self.metric_values[1].setText(f'{snapshot["available_count"]:,}')
        self.metric_values[2].setText(engine.human_size(snapshot['archived_bytes']))
        self.metric_values[3].setText(f'{len(receipts.list_receipt_files()):,}')
        import datetime
        from collections import Counter
        days = Counter(str(a.get('when') or '')[:10] for a in snapshot['actions'])
        today = datetime.date.today()
        self.home_sparkline.set_values(
            [days.get((today - datetime.timedelta(days=offset)).isoformat(), 0)
             for offset in range(29, -1, -1)])
        from final_zero.recent_activity import recent_action
        recent = recent_action(snapshot)
        self.receipt_summary.setText(recent['headline'])
        self.receipt_open.setEnabled(bool(snapshot.get('latest_receipt')))
        self.nav_stats.setText(
            f'{snapshot["available_count"]:,} restorable · '
            f'{engine.human_size(snapshot["archived_bytes"])} in archive')
        self._refresh_category_chips()
        self.home_recent.setText(recent['headline'])
        self.home_recovery.setText(recent['detail'])
        self.home_recent_action.setText(recent['next_label'])
        self._home_recent_page = recent['next_page']
        custody = snapshot.get('custody')
        if custody is not None:
            self.custody_label.setText(f'{custody["verified"]:,} / {custody["total"]:,} archived record(s) verified. '
                + (f'{custody["missing"]} missing, changed, or ambiguous copy/copies; inspect Activity.' if custody['missing'] else
                   'All outstanding archive records were found on disk.'))
        else:
            self.custody_label.setText('Verify that your archived copies are still on disk.')
        self._update_actions()

    @Slot(str, object)
    def _completed(self, kind, result):
        try:
            self._apply_result(kind, result)
        except Exception as error:
            logger.exception('Could not apply an operation result')
            self._failed(kind, f'The operation returned, but the interface could not update: {error}')
        finally:
            QTimer.singleShot(0, self._load_pending_inventory)

    def _apply_result(self, kind, result):
        if kind in ('program-queue-prepare', 'program-queue-load'):
            self._show_program_queue(result)
            self._update_actions()
            return
        if kind == 'program-queue-run':
            self._set_program_queue(result['queue'])
            self._apply_result('programs', result['rows'])
            self.statusBar().showMessage(result['message'])
            return
        if kind == 'recovery-load':
            self._show_recovery(result)
            self._apply_snapshot(result['snapshot'])
            return
        if kind == 'recovery-restore':
            self._apply_snapshot(result['snapshot'])
            if self.recovery_dialog is not None:
                self.recovery_dialog.set_outcome(result)
            self._startup_loaded = False
            return
        if kind in ('history', 'verify'):
            self._apply_snapshot(result)
            self.statusBar().showMessage('Archive history refreshed.' if kind == 'history' else 'Custody check complete.')
        elif kind == 'scan':
            self._workflow_result = None
            self.last_scan = result
            self.cleaner.model.replace(self._candidate_rows(result['items']))
            self.metric_values[0].setText(f'{len(result["items"]):,}')
            self._refresh_category_chips()
            self.stop_btn.setEnabled(True)
            prog = result['progress']
            incomplete = bool(prog.get('limit_reached') or prog.get('summarized_folders') or prog.get('skipped_folders'))
            status = 'Scan stopped' if result['stopped'] else ('Scan incomplete — some folders skipped' if incomplete else 'Scan complete')
            self.statusBar().showMessage(f'{status}: {len(result["items"]):,} candidate(s) · '
                f'{prog.get("files_checked", 0):,} files checked in {prog.get("elapsed_s", 0):.1f}s. Check the items you want to archive.')
            self.cleaner.empty.setText('No candidates found before the scan stopped or reached a limit.\nReview the scan locations and try again.'
                if incomplete or result['stopped'] else
                'No candidates found in your scan locations.\nYou can change the rules in Settings or add files manually.')
        elif kind == 'manual':
            self._workflow_result = None
            existing = {r['path'] for r in self.cleaner.model.rows}
            rows = self.cleaner.model.rows + self._candidate_rows(c for c in result if c['path'] not in existing)
            self.cleaner.model.replace(rows)
            self.metric_values[0].setText(str(len(rows)))
            self._refresh_category_chips()
            self.statusBar().showMessage(f'{len(result)} file(s) added for review. Nothing has moved.')
        elif kind in ('archive', 'delete'):
            moved = {e['src'] for e in result['moved']}
            self.cleaner.model.replace([r for r in self.cleaner.model.rows if r['path'] not in moved])
            self.metric_values[0].setText(str(len(self.cleaner.model.rows)))
            self._apply_snapshot(result['snapshot'])
            verb = 'archived' if kind == 'archive' else ('permanently deleted' if result['permanent'] else 'sent to Recycle Bin')
            has_receipt = bool(result['receipt'])
            self._workflow_result = {
                'complete': has_receipt and not result['failed'],
                'message': f'{len(moved):,} {verb} · {len(result["failed"]):,} failed · '
                           + ('receipt saved' if has_receipt else 'receipt unavailable'),
            }
            self.statusBar().showMessage(f'{len(moved)} file(s) {verb} · {len(result["failed"])} failed. '
                + ('Receipt saved. ' if result['receipt'] else '') + result['warning'])
            if result['failed']:
                self.show_text('Some files could not be processed', '\n\n'.join(
                    f'{f["item"]["path"]}\n{f["error"]}' for f in result['failed']))
        elif kind == 'restore':
            self._apply_snapshot(result['snapshot'])
            failed = [r for r in result['results'] if not r['ok']]
            self.statusBar().showMessage(f'{len(result["results"]) - len(failed)} item(s) restored · {len(failed)} failed.')
            if failed:
                self.show_text('Restore details', '\n\n'.join(r['message'] for r in failed))
        elif kind == 'prune-preview':
            from final_zero.prune_dialog import PruneDialog
            dialog = PruneDialog(self, result)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                records = dialog.eligible_records
                self.runner.start('prune', lambda cancel, progress: self.service.prune(records))
        elif kind == 'prune':
            self._apply_snapshot(result['snapshot'])
            warning = result.get('warning', '')
            self.statusBar().showMessage(f'{len(result["pruned"])} archive copy/copies deleted · {len(result["skipped"])} skipped. ' + warning)
            details = [str(e) for e in result['skipped']]
            if warning:
                details.append(warning)
            if details:
                self.show_text('Archive deletion details', '\n\n'.join(details))
        elif kind in ('startup', 'startup-change'):
            rows = result if kind == 'startup' else result['rows']
            self.startup.model.replace(rows)
            self._startup_loaded = True
            self.startup.empty.setText('No startup entries were returned.\nRefresh to check Windows again.')
            self.startup.summary.setText(f'{len(rows)} startup item(s)')
            self.statusBar().showMessage('Startup inventory loaded.' if kind == 'startup' else result['message'])
        elif kind in ('programs', 'uninstall'):
            rows = result if kind == 'programs' and isinstance(result, list) else result['rows']
            if kind == 'programs' and isinstance(result, dict):
                self._set_program_queue(result.get('queue', {}))
            self.programs.model.replace([dict(r, size=int(r.get('size_kb') or 0) * 1024) for r in rows])
            self._programs_loaded = True
            self.programs.empty.setText('No installed programs were returned.\nRefresh to check Windows again.')
            if kind == 'uninstall':
                self._last_uninstalled_program = result['program']
            self.programs.summary.setText(f'{len(rows)} installed program(s) · sizes reported by their installers')
            self.statusBar().showMessage('Installed programs loaded.' if kind == 'programs' else result['message'])
        elif kind == 'leftovers':
            self._show_leftovers(result)
            self.statusBar().showMessage(f'{len(result["rows"])} leftover candidate folder(s) found. Nothing has moved.')
        elif kind in ('leftovers-archive', 'leftovers-delete'):
            self._apply_snapshot(result['snapshot'])
            if self._leftovers_page:
                moved = {r['src'] for r in result['moved']}
                self._leftovers_page.model.replace([r for r in self._leftovers_page.model.rows if r['path'] not in moved])
            verb = 'permanently deleted' if kind == 'leftovers-delete' else 'archived'
            warning = result.get('warning', '')
            self.statusBar().showMessage(f'{len(result["moved"])} leftover folder(s) {verb} · {len(result["failed"])} failed. ' + warning)
            details = [f'{r.get("path") or r.get("target", {}).get("display", "")}\n{r.get("error", "Folder could not be processed.")}'
                       for r in result['failed']]
            if warning:
                details.append(warning)
            if details:
                self.show_text('Leftover cleanup details', '\n\n'.join(details))
        elif kind == 'exclude':
            patterns = result['exclude_patterns']
            self.settings_draft.applied_exclusions(patterns, self._excluded_paths)
            self._excluded_paths = []
            self.cleaner.model.replace([r for r in self.cleaner.model.rows if r['path'] not in patterns])
            self.statusBar().showMessage('Selected files excluded from future scans. Your files have not moved.')
        elif kind == 'settings':
            self._update_paths()
            self.tray.apply_settings(result.get('desktop', {}).get('tray_monitor'))
            self.settings_draft.capture()
            self.settings_status.setText('Settings saved. The next scan will use these rules.')
            self.statusBar().showMessage('Settings saved locally.')
            if self._scan_after_settings:
                self._scan_after_settings = False
                if not self._close_pending:
                    QTimer.singleShot(0, self.start_scan)
        elif kind in ('preview', 'receipt'):
            self.show_text('Receipt preview — no files moved' if kind == 'preview' else 'Final Zero receipt', result)
            self.statusBar().showMessage('Receipt preview ready.' if kind == 'preview' else 'Receipt opened.')
        elif kind == 'receipt-library':
            dialog = QDialog(self)
            dialog.setWindowTitle('Local receipt library')
            dialog.resize(1000, 640)
            layout = QVBoxLayout(dialog)
            page = DataPage('Receipt library', 'Search saved receipts. Open one to inspect its actions and custody.',
                            (Column('name', 'Receipt'), Column('size', 'Size', True), Column('path', 'Location')))
            page.model.replace(result)
            page.footer.addWidget(button('Open selected receipt', lambda: self._open_receipt_viewer(page.selected()[0]['path']) if page.selected() else None))
            page.footer.addWidget(button('Close', dialog.close))
            layout.addWidget(page)
            self._dialogs.append(dialog)
            dialog.finished.connect(lambda: self._dialogs.remove(dialog) if dialog in self._dialogs else None)
            dialog.show()
            self.statusBar().showMessage(f'{len(result)} local receipt(s) loaded.')
        elif kind == 'benchmark':
            self.show_text('Scanner benchmark', result)
        elif kind == 'program-guidance':
            self.show_text('Program guidance — local heuristics', result)
        elif kind == 'cache-clear':
            self.statusBar().showMessage(result)
        elif kind == 'export':
            self.statusBar().showMessage(f'Proof report saved: {result}')
        else:
            self.tools.apply_result(kind, result)
        self._update_actions()

    @Slot(str, str)
    def _failed(self, kind, message):
        if kind == 'program-queue-run' and not self._close_pending:
            self.runner.start('program-queue-load', lambda cancel, progress: self.service.saved_program_queue())
        else:
            QTimer.singleShot(0, self._load_pending_inventory)
        if kind == 'settings':
            self._scan_after_settings = False
            self.settings_status.setText(f'Settings were not saved. {message}')
        if kind in ('scan', 'manual', 'preview', 'archive', 'delete'):
            self._workflow_error = f'{kind.replace("-", " ").capitalize()} needs attention · inspect the reported error before retrying.'
        self.status_lamp.set_state('error')
        self.stop_btn.setEnabled(True)
        self.statusBar().showMessage(f'{kind.replace("-", " ").capitalize()} failed. {message}')
        guidance = ('No success is assumed. Review the saved removal queue in Programs. '
                    'A vendor uninstaller may still be running; do not launch it again until its outcome is known.'
                    if kind.startswith('program-queue-') else
                    'No success is assumed. Refresh the archive to inspect current state.')
        self.show_text('Operation needs attention', message + '\n\n' + guidance)
        self._update_actions()

    def closeEvent(self, event):
        close_to_tray = self.service.config.get('desktop', {}).get('close_to_tray', False)
        if not self._explicit_quit and close_to_tray and self.tray.available:
            self.tray.hide_window()
            event.ignore()
            return
        if self.runner.task:
            self._close_pending = True
            if self.runner.kind == 'program-queue-run':
                self.runner.stop()
                self.statusBar().showMessage('Saving queue state, then closing. The vendor uninstaller will remain running.')
            elif self.runner.kind in ('scan', 'benchmark'):
                self.stop_scan()
            else:
                self.statusBar().showMessage('Finishing the current operation, then Final Zero will close.')
            event.ignore()
            return
        self.runner.pool.waitForDone(1000)
        for dialog in list(self._dialogs):
            dialog.close()
        self.tray.stop()
        event.accept()
        self.finished.emit()

    def request_quit(self):
        self._explicit_quit = True
        self.close()

    def open_explorer_menus(self):
        if getattr(self, 'explorer_dialog', None) is not None:
            self.explorer_dialog.show()
            self.explorer_dialog.raise_()
            return
        if self.runner.task:
            self.statusBar().showMessage('Finish the current operation before editing Explorer menus.')
            return
        from final_zero.explorer import ExplorerMenusDialog
        dialog = ExplorerMenusDialog(self)
        self.explorer_dialog = dialog
        self._dialogs.append(dialog)
        dialog.finished.connect(lambda: self._dialogs.remove(dialog) if dialog in self._dialogs else None)
        dialog.finished.connect(lambda: setattr(self, 'explorer_dialog', None))
        dialog.show()
