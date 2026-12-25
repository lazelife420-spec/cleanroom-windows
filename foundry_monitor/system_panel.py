"""Native system workstations backed by bounded, explicit Windows queries."""
from __future__ import annotations

import time
from collections import Counter

from PySide6.QtCore import QTimer, Signal, Qt, QSortFilterProxyModel
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QMessageBox, QTabWidget, QVBoxLayout, QWidget

from final_zero.models import Column, RecordProxy, RecordModel
from final_zero.widgets import DataPage, button, label
from foundry_monitor import system_tools
from foundry_monitor.service_control import recorded_service_action, review_service
from foundry_monitor.worker import QueryWorker
from foundry_monitor.visuals import brush, set_tone, style_view


VIEWS = {
    'services': ('Services', 'Review a Windows service before requesting start, stop or restart.', 'switchboard',
        [('name', 'Service'), ('display_name', 'Display name'), ('state', 'State'), ('startup', 'Startup'), ('pid', 'PID'), ('target', 'Executable')], system_tools.service_inventory),
    'drivers': ('Drivers', 'Installed kernel and filesystem drivers. Inspection only.', 'cast',
        [('name', 'Driver'), ('display_name', 'Display name'), ('state', 'State'), ('startup', 'Startup'), ('target', 'Image')], system_tools.driver_inventory),
    'connections': ('Connections', 'Current IPv4/IPv6 sockets. Select a known PID to locate its process.', 'precision',
        [('pid', 'PID'), ('protocol', 'Protocol'), ('local', 'Local endpoint'), ('remote', 'Remote endpoint'), ('state', 'State')], system_tools.network_connections),
    'adapters': ('Adapters', 'Interface addresses, link state and cumulative counters; live rates are in Performance.', 'switchboard',
        [('name', 'Adapter'), ('state', 'Link'), ('speed_mbps', 'Mbps'), ('addresses', 'Addresses'), ('sent', 'Bytes sent'), ('received', 'Bytes received')], system_tools.network_adapters),
    'sessions': ('Sessions', 'Local terminal sessions and connection state. No logoff or remote-control actions.', 'vault',
        [('session_id', 'Session'), ('name', 'Station'), ('user', 'User'), ('domain', 'Domain'), ('client', 'Client'), ('state', 'State')], system_tools.session_inventory),
    'users': ('Users', 'Local account names and status. Passwords and credentials are never queried.', 'vault',
        [('name', 'Account'), ('full_name', 'Full name'), ('state', 'State'), ('sid', 'SID')], system_tools.user_inventory),
    'autoruns': ('Autoruns', 'Run/RunOnce, Startup folders and boot/logon tasks. Arguments are omitted.', 'switchboard',
        [('name', 'Entry'), ('source', 'Source'), ('state', 'State'), ('target', 'Executable / shortcut'), ('location', 'Registration')], system_tools.autorun_inventory),
    'journal': ('Machine journal', 'Selected System event metadata. Security records and raw message contents are excluded.', 'precision',
        [('when', 'Time'), ('name', 'Event'), ('event_id', 'ID'), ('source', 'Source'), ('kind', 'Level')], system_tools.machine_journal),
    'system': ('System', 'Hardware, operating system, display layout and storage metadata.', 'cast',
        [('category', 'Category'), ('name', 'Property'), ('value', 'Value')], system_tools.system_information),
    'updates': ('Update history', 'Cached Windows Update history. This does not request an online scan or installation.', 'precision',
        [('when', 'Time'), ('name', 'Update'), ('operation', 'Operation'), ('state', 'Result'), ('result', 'Code')], system_tools.update_history),
    'windows': ('Windows', 'Top-level windows with PID, class and geometry. Inspection only.', 'precision',
        [('name', 'Window title'), ('pid', 'PID'), ('window', 'Handle'), ('class', 'Class'), ('state', 'Visibility'), ('rectangle', 'Rectangle')], system_tools.windows_inventory),
}


def _state_key(value):
    return ' '.join(str(value or '').casefold().replace('_', ' ').replace('-', ' ').split())


def state_tone(value):
    """Color literal reported states; never infer security or trust from them."""
    state = _state_key(value)
    if state in ('error', 'failed', 'succeeded with errors'):
        return 'danger'
    if state in ('running', 'active', 'up', 'established', 'connected', 'succeeded', 'visible'):
        return 'active'
    if (state.endswith('pending') or state in ('paused', 'in progress', 'warning', 'aborted', 'requested',
            'connect query', 'initializing', 'reset', 'syn sent', 'syn recv', 'time wait',
            'close wait', 'fin wait1', 'fin wait2', 'closing', 'last ack')):
        return 'warning'
    if not state or state in ('unavailable', 'unknown', 'none', '—', 'down / unavailable'):
        return 'unavailable'
    if state in ('stopped', 'disconnected', 'disabled', 'idle', 'down', 'hidden', 'closed', 'not started', 'cancelled'):
        return 'idle'
    # Enabled/registered means configured, not currently running or trusted.
    return 'info'


class SystemRecordModel(QStandardItemModel):
    """Precomputed native cells; Qt painting/accessibility never enters data()."""
    SORT_ROLE = RecordModel.SORT_ROLE

    def __init__(self, columns, parent=None):
        super().__init__(parent)
        self.columns = tuple(columns)
        self.rows, self.search_text = [], []
        self.checkable = False
        self.setColumnCount(len(self.columns))
        self.setHorizontalHeaderLabels([column.title for column in self.columns])

    def replace(self, rows):
        rows = list(rows)
        if rows == self.rows:
            return
        self.beginResetModel()
        blocked = self.blockSignals(True)
        try:
            # Keep columns/header state through refreshes, including user widths.
            self.setRowCount(0)
            self.rows = rows
            self.search_text = [' '.join(str(row.get(column.key, '')) for column in self.columns).casefold()
                                for row in self.rows]
            for row in self.rows:
                items = []
                for column in self.columns:
                    value = row.get(column.key)
                    text = str(value) if value is not None and str(value) != '' else '—'
                    if column.key == 'when':
                        text = text.replace('T', ' ')[:19]
                    item = QStandardItem(text)
                    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                    item.setData(text, Qt.ItemDataRole.AccessibleTextRole)
                    item.setData(str(value or '').casefold(), self.SORT_ROLE)
                    item.setData(str(value) if value is not None else 'Unavailable', Qt.ItemDataRole.ToolTipRole)
                    if column.key in ('state', 'kind'):
                        tone = state_tone(value)
                        item.setData(brush(tone), Qt.ItemDataRole.ForegroundRole)
                        item.setData(brush(tone, background=True), Qt.ItemDataRole.BackgroundRole)
                    elif value is None or value == 'Unavailable':
                        item.setData(brush('unavailable'), Qt.ItemDataRole.ForegroundRole)
                    if isinstance(value, (int, float)):
                        item.setData(int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                                     Qt.ItemDataRole.TextAlignmentRole)
                    items.append(item)
                self.appendRow(items)
        finally:
            self.blockSignals(blocked)
            self.endResetModel()


class SystemProxy(RecordProxy):
    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        QSortFilterProxyModel.sort(self, column, order)

    def lessThan(self, left, right):
        model = self.sourceModel()
        key = model.columns[left.column()].key
        if key in ('pid', 'session_id', 'event_id', 'record', 'speed_mbps', 'mtu', 'sent', 'received', 'errors'):
            a, b = model.rows[left.row()].get(key), model.rows[right.row()].get(key)
            a_valid, b_valid = isinstance(a, (int, float)), isinstance(b, (int, float))
            if a_valid and b_valid:
                return a < b
            return a_valid and not b_valid
        return super().lessThan(left, right)


class SystemPage(DataPage):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        previous, previous_model = self.proxy, self.model
        self.model = SystemRecordModel(previous_model.columns, self)
        self.proxy = SystemProxy(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.proxy.setSortRole(RecordModel.SORT_ROLE)
        self.table.setModel(self.proxy)
        self.table.selectionModel().selectionChanged.connect(self._detail)
        for signal in (self.proxy.rowsInserted, self.proxy.rowsRemoved, self.proxy.modelReset, self.proxy.layoutChanged):
            signal.connect(self._empty_state)
        self.model.modelReset.connect(self._empty_state)
        previous.deleteLater()
        previous_model.deleteLater()
        self.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        style_view(self.table)
        self.table.verticalHeader().setDefaultSectionSize(34)
        compact_columns = {'pid': 75, 'session_id': 85, 'event_id': 80, 'speed_mbps': 85,
                           'sent': 120, 'received': 120, 'startup': 115, 'state': 125,
                           'kind': 105, 'target': 280, 'result': 125, 'operation': 110}
        for index, column in enumerate(self.model.columns):
            if column.key in compact_columns:
                self.table.setColumnWidth(index, compact_columns[column.key])
        self.result_count = label('0 shown', kind='eyebrow')
        self.result_count.setAccessibleName('Visible and loaded record count')
        self.tools.addWidget(self.result_count)
        self.state_column = next((column.key for column in self.model.columns if column.key in ('state', 'kind')), None)
        self.state_filter = None
        if self.state_column:
            self.state_filter = QComboBox()
            self.state_filter.setAccessibleName(f'Filter {self.page_title} by reported state')
            self.state_filter.setToolTip('Filter the reported state; combine with text search.')
            self.state_filter.setMinimumWidth(155)
            self.state_filter.setMaximumWidth(220)
            self.state_filter.addItem('All states', '')
            self.tools.insertWidget(1, self.state_filter)
            self.state_filter.currentIndexChanged.connect(self._state_changed)
            self.filtersReset.connect(lambda: self.state_filter.setCurrentIndex(0))
            self.model.modelReset.connect(self._refresh_states)
            legend = QHBoxLayout()
            for title, tone in (('Active', 'active'), ('Information', 'info'), ('Idle / unavailable', 'idle'),
                                ('Transition / warning', 'warning'), ('Error', 'danger')):
                item = label('● ' + title, kind='muted')
                set_tone(item, tone)
                legend.addWidget(item)
            legend.addStretch(1)
            self.work_layout.insertLayout(1, legend)
        self.search.setPlaceholderText('Filter by ' + ', '.join(column.title.lower() for column in self.model.columns[:3]) + '…')

    def _state_changed(self):
        selected = self.state_filter.currentData()
        self.proxy.set_predicate((lambda row: (_state_key(row.get(self.state_column)) or 'unavailable') == selected) if selected else None)
        self._empty_state()

    def _refresh_states(self):
        selected = self.state_filter.currentData() or ''
        counts = Counter(_state_key(row.get(self.state_column)) or 'unavailable' for row in self.model.rows)
        titles = {_state_key(row.get(self.state_column)) or 'unavailable': str(row.get(self.state_column) or 'Unavailable')
                  for row in self.model.rows}
        if selected and selected not in counts:
            counts[selected] = 0
            titles[selected] = selected.capitalize()
        blocked = self.state_filter.blockSignals(True)
        self.state_filter.clear()
        self.state_filter.addItem(f'All states · {len(self.model.rows):,}', '')
        for state, count in sorted(counts.items()):
            self.state_filter.addItem(f'{titles[state]} · {count:,}', state)
            self.state_filter.setItemData(self.state_filter.count()-1, brush(state_tone(state)), Qt.ItemDataRole.ForegroundRole)
        self.state_filter.setCurrentIndex(max(0, self.state_filter.findData(selected)))
        self.state_filter.blockSignals(blocked)

    def _empty_state(self, *args):
        super()._empty_state(*args)
        if hasattr(self, 'result_count'):
            visible, total = self.proxy.rowCount(), self.model.rowCount()
            self.result_count.setText(f'{visible:,} / {total:,} shown')
            self.filtered_message.setText(f'No matches in {total:,} loaded records.\nChange the search or state filter, or clear both.')

    def _detail(self, *args):
        super()._detail(*args)
        rows = self.selected()
        if not rows:
            self.detail_status.setText('No selection')
            set_tone(self.detail_status, 'unavailable', badge=True)
        elif len(rows) == 1:
            value = rows[0].get('state', rows[0].get('kind', 'Selected for inspection'))
            self.detail_status.setText(str(value))
            set_tone(self.detail_status, state_tone(value), badge=True)
        else:
            set_tone(self.detail_status, 'info', badge=True)

    def set_status(self, text, tone='info'):
        self.status.setText(text)
        set_tone(self.status, tone)


class SystemWorkspace(QWidget):
    focusPidRequested = Signal(int)

    def __init__(self, parent=None, *, queries=None, reviewer=review_service, action=recorded_service_action, include_extras=True):
        super().__init__(parent)
        self.worker = QueryWorker(self)
        self.worker.finished.connect(self._completed)
        self.queries = queries or {key: spec[4] for key, spec in VIEWS.items()}
        self.reviewer, self.action = reviewer, action
        self.pages, self.cache = {}, {}
        self.extra_pages = {}
        self.paused = False
        self.closed = False
        self.pending = None
        self.pending_service_action = None
        self.last_service_outcome = ''
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setUsesScrollButtons(True)
        layout.addWidget(self.tabs)
        for key, (title, description, material, columns, _) in VIEWS.items():
            page = SystemPage(title, description, [Column(*column) for column in columns],
                            empty='No records loaded. Refresh this view to inspect Windows.')
            page.header_frame.material = material
            page.work_frame.material = material
            page.status = label('Not loaded', kind='eyebrow', wrap=True)
            set_tone(page.status, 'unavailable')
            page.layout.insertWidget(1, page.status)
            page.refresh_btn = button('Refresh', lambda _=False, k=key: self.refresh(k))
            page.cancel_btn = button('Cancel query', self.cancel_query)
            page.cancel_btn.setEnabled(False)
            page.tools.addWidget(page.refresh_btn)
            page.tools.addWidget(page.cancel_btn)
            page.table.selectionModel().selectionChanged.connect(lambda *_args, k=key: self._selection(k))
            page.model.modelReset.connect(lambda k=key: self._selection(k))
            if key in ('services', 'connections', 'windows'):
                page.focus_btn = button('Locate process', lambda _=False, k=key: self._focus_selected(k))
                page.focus_btn.setEnabled(False)
                page.footer.addWidget(page.focus_btn)
            if key == 'services':
                page.outcome = label('', kind='muted', wrap=True)
                page.outcome.hide()
                page.layout.insertWidget(2, page.outcome)
                page.service_buttons = {}
                for operation in ('start', 'stop', 'restart'):
                    btn = button(operation.capitalize() + '…', lambda _=False, a=operation: self._review_service(a),
                                 kind='danger' if operation != 'start' else 'primary')
                    btn.setEnabled(False)
                    page.footer.addWidget(btn)
                    page.service_buttons[operation] = btn
            if key == 'autoruns':
                page.footer.addWidget(button('Windows startup settings', self.open_startup_settings))
                page.detail_hint.setText('Use Final Zero Startup for backed-up Run-entry changes, or open Windows startup settings.')
            if key == 'windows':
                page.picker_btn = button('Identify window under pointer…', self.identify_window)
                page.footer.addWidget(page.picker_btn)
            self.pages[key] = page
            self.tabs.addTab(page, title)
        if include_extras:
            from foundry_monitor.update_panel import UpdateDiscoveryPage
            from foundry_monitor.session_journal import SessionJournalPage
            from foundry_monitor.profile import session_journal_path
            profile = getattr(parent, 'profile', None)
            journal_path = (profile / 'session-events.jsonl') if profile else session_journal_path()
            self.extra_pages['available_updates'] = UpdateDiscoveryPage(self)
            self.extra_pages['session_journal'] = SessionJournalPage(self, path=journal_path)
            for key, title in [('available_updates', 'Available updates'), ('session_journal', 'Session journal')]:
                self.tabs.addTab(self.extra_pages[key], title)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self._auto_refresh)
        self.timer.start()
        self.age_timer = QTimer(self)
        self.age_timer.setInterval(1000)
        self.age_timer.timeout.connect(self._update_age)
        self.age_timer.start()
        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.timeout.connect(self._refresh_on_show)

    def current_key(self):
        return (list(VIEWS) + list(self.extra_pages))[self.tabs.currentIndex()]

    def showEvent(self, event):
        super().showEvent(event)
        if self.current_key() not in self.cache:
            self._show_timer.start(0)

    def _refresh_on_show(self):
        # A rapid tab switch can hide this workspace before the first-show
        # callback runs. Coalesce those requests and leave an unused view unloaded.
        # Explicit refreshes and work already admitted keep their normal custody.
        if not self.closed and self.isVisible() and self.current_key() not in self.cache:
            self.refresh()

    def _tab_changed(self, index):
        self.refresh()

    def set_paused(self, paused):
        self.paused = bool(paused)
        self._update_age()

    def _auto_refresh(self):
        if self.isVisible() and not self.paused and self.current_key() in (
                'services', 'connections', 'adapters', 'sessions', 'windows'):
            self.refresh()

    def refresh(self, key=None):
        if self.closed or self.pending_service_action is not None:
            return
        key = key if isinstance(key, str) and key in VIEWS else self.current_key()
        if key in self.extra_pages:
            refresh = getattr(self.extra_pages[key], 'refresh', None)
            if refresh is not None:
                refresh()
            return
        if self.worker.active:
            if not self.has_pending_action():
                self.pending = key
            return
        page = self.pages[key]
        page.set_status('CHECKING · querying Windows on a background worker…', 'info')
        self.worker.submit(key, self.queries[key])
        self._sync_busy()

    def cancel_query(self):
        if self.worker.active:
            self.worker.cancel.set()
            if self.has_pending_action():
                self.pages['services'].set_status('WAIT CANCELLED · an already requested Windows service change is not undone.', 'warning')

    def _sync_busy(self):
        busy = bool(self.worker.active) or self.pending_service_action is not None
        for key, page in self.pages.items():
            page.refresh_btn.setEnabled(not busy)
            page.cancel_btn.setEnabled(busy and (key == self.worker.active or key == 'services' and self.has_pending_action()))
            if hasattr(page, 'service_buttons'):
                self._selection(key)

    def _selection(self, key):
        page = self.pages[key]
        selected = page.selected()
        row = selected[0] if len(selected) == 1 else None
        if hasattr(page, 'focus_btn'):
            page.focus_btn.setEnabled(bool(row and isinstance(row.get('pid'), int) and row['pid'] > 0))
            page.focus_btn.setToolTip('Locate the selected PID in Processes.' if page.focus_btn.isEnabled()
                                     else 'Select one row with a reported process ID.')
        if hasattr(page, 'service_buttons'):
            for action, btn in page.service_buttons.items():
                reason = self._service_action_reason(row, action)
                btn.setEnabled(not reason)
                btn.setToolTip(reason or f'Review the exact service and dependencies before {action}.')
            if row:
                if self.cache.get('services', {}).get('error'):
                    page.detail_hint.setText('This snapshot is stale. Refresh Services before requesting a change.')
                elif _state_key(row.get('state')).endswith('pending'):
                    page.detail_hint.setText('Windows is changing this service. Wait for a stable state before requesting another action.')
                else:
                    page.detail_hint.setText('Actions review the current service and dependencies before confirmation. Windows permissions apply.')
        if row:
            page.detail_body.setText('\n\n'.join(f'{name.replace("_", " ").capitalize()}\n{value}'
                for name, value in row.items() if value is not None and str(value) != ''))

    def _service_action_reason(self, row, action):
        if self.closed:
            return 'The system workspace is closing.'
        if self.worker.active or self.pending_service_action is not None:
            return 'Wait for the current query or service action to finish.'
        if row is None:
            return 'Select exactly one service.'
        if self.cache.get('services', {}).get('error'):
            return 'Refresh the stale Services snapshot before requesting a change.'
        state = _state_key(row.get('state'))
        if state.endswith('pending'):
            return 'Wait for the service to finish changing state.'
        if action == 'start':
            if _state_key(row.get('startup')) == 'disabled':
                return 'Start is unavailable while the service startup mode is Disabled.'
            return '' if state == 'stopped' else 'Only a stopped service can be started.'
        return '' if state == 'running' else 'Only a running service can be stopped or restarted.'

    def _focus_selected(self, key):
        selected = self.pages[key].selected()
        if len(selected) == 1 and isinstance(selected[0].get('pid'), int) and selected[0]['pid'] > 0:
            self.focusPidRequested.emit(selected[0]['pid'])

    def _review_service(self, action):
        selected = self.pages['services'].selected()
        if self.closed or self.worker.active or self.pending_service_action is not None or len(selected) != 1:
            return
        if action not in ('start', 'stop', 'restart') or self._service_action_reason(selected[0], action):
            return
        name = selected[0]['name']
        self.pending_service_action = action
        if self.worker.submit('service-review', lambda cancel: self.reviewer(name)):
            self.pages['services'].set_status('REVIEW · checking the exact service configuration and dependencies…', 'info')
        else:
            self.pending_service_action = None
            self.pages['services'].set_status('NOT STARTED · another query is already running; review the service again.', 'warning')
        self._sync_busy()

    def _confirm_service(self, review, action):
        if action not in review['allowed']:
            reasons = ('This service is protected or its current state does not allow the requested action.'
                       if not review['active_dependents'] else
                       'Running dependent services must be managed separately: ' + ', '.join(review['active_dependents']))
            QMessageBox.information(self, 'Service action unavailable', reasons)
            return False
        box = QMessageBox(self)
        box.setWindowTitle(f'{action.capitalize()} service?')
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f'{action.capitalize()} {review["display_name"] or review["name"]}?')
        box.setInformativeText('This changes a running Windows component and may interrupt applications. '
            'No dependent services will be stopped automatically. Windows permissions still apply.')
        box.setDetailedText(f'Service: {review["name"]}\nState: {review["state_name"]}\n'
            f'Executable: {review["target"]}\nAccount: {review["account"]}\n'
            f'Dependencies: {", ".join(review["dependencies"]) or "None"}')
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        return box.exec() == QMessageBox.StandardButton.Yes

    def _completed(self, name, data, error):
        if self.closed:
            return
        if name == 'service-review':
            action = self.pending_service_action
            # QueryWorker releases its slot before emitting finished. Keep this
            # reservation across the confirmation dialog's nested event loop so
            # timers/tab changes cannot occupy the slot before the accepted action.
            try:
                self._sync_busy()
                if error:
                    self.pages['services'].set_status('UNAVAILABLE · ' + error, 'unavailable')
                elif action is not None and self._confirm_service(data, action):
                    if not self.closed and self.worker.submit('service-action', lambda cancel: self.action(data, action, cancel=cancel)):
                        self.pages['services'].set_status(f'WORKING · {action} requested; waiting for Windows state…', 'warning')
                    elif not self.closed:
                        self.pages['services'].set_status('NOT STARTED · another query is already running; review the service again.', 'warning')
                elif not self.closed:
                    self.pages['services'].set_status('CANCELLED · no service change was requested.', 'idle')
            finally:
                self.pending_service_action = None
        elif name == 'service-action':
            self.last_service_outcome = 'Failed: ' + error if error else data['message']
            tone = 'danger' if error else 'warning' if data.get('record_warning') else state_tone(data.get('state'))
            page = self.pages['services']
            page.set_status(self.last_service_outcome, tone)
            page.outcome.setText('LAST SERVICE ACTION · ' + self.last_service_outcome)
            set_tone(page.outcome, tone, badge=True)
            page.outcome.show()
            self.pending = 'services'
        elif name in self.pages:
            page = self.pages[name]
            if error:
                self.cache.setdefault(name, {'rows': [], 'warnings': [], 'sampled_at': 0})['error'] = error
                page.set_status(('STALE' if page.model.rows else 'UNAVAILABLE') + ' · ' + error,
                                'warning' if page.model.rows else 'unavailable')
            else:
                selected = page.selected()
                identity = tuple(selected[0].get(k) for k in ('name', 'pid', 'session_id')) if len(selected) == 1 else None
                self.cache[name] = dict(data, completed_at=time.monotonic())
                page.model.replace([{k: 'Unavailable' if value is None else value for k, value in row.items()}
                                    for row in data['rows']])
                if identity is not None:
                    matches = [i for i, row in enumerate(page.model.rows)
                        if tuple(row.get(k) for k in ('name', 'pid', 'session_id')) == identity]
                    if len(matches) == 1:
                        page.table.selectRow(page.proxy.mapFromSource(page.model.index(matches[0], 0)).row())
                page.empty.setText('Windows returned no records for this view. Refresh to check again.'
                    if not data.get('warnings') else 'Windows could not return records for this view.\n' + '\n'.join(data['warnings']))
                page.summary.setText(f'{len(data["rows"]):,} records · {data.get("scope", "Read-only snapshot")}')
                self._update_age()
        self._sync_busy()
        if self.pending and not self.worker.active:
            pending, self.pending = self.pending, None
            QTimer.singleShot(0, lambda: self.refresh(pending))

    def _update_age(self):
        for key, data in self.cache.items():
            if self.worker.active == key or key == 'services' and (self.worker.active.startswith('service-') or self.pending_service_action is not None):
                continue
            page = self.pages[key]
            if data.get('error'):
                page.set_status(('STALE' if data['rows'] else 'UNAVAILABLE') + ' · ' + data['error'],
                                'warning' if data['rows'] else 'unavailable')
                continue
            warnings = data.get('warnings', [])
            state = 'PARTIAL' if warnings and data['rows'] else 'UNAVAILABLE' if warnings else 'PAUSED' if self.paused else 'SAMPLED'
            age = max(0, time.monotonic() - data.get('completed_at', time.monotonic()))
            tone = 'warning' if state in ('PARTIAL', 'PAUSED') else 'unavailable' if state == 'UNAVAILABLE' else 'info'
            page.set_status(f'{state} · {len(data["rows"]):,} records · sampled {age:.0f}s ago'
                                + (' · ' + '; '.join(warnings) if warnings else ''), tone)

    @staticmethod
    def open_startup_settings():
        # A fixed Windows Settings URI: no shell command or arguments from rows.
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl('ms-settings:startupapps'))

    def identify_window(self):
        page = self.pages['windows']
        page.picker_btn.setEnabled(False)
        page.set_status('Move the pointer over the window to identify. Sampling in 3 seconds…', 'info')
        def finish():
            if self.closed:
                return
            try:
                row = system_tools.window_under_pointer()
                page.set_status(f'Window identified: {row["name"] or "Untitled"} · PID {row["pid"]}', 'active')
                self.focusPidRequested.emit(row['pid'])
            except Exception as error:
                page.set_status('Window identification unavailable: ' + type(error).__name__, 'unavailable')
            page.picker_btn.setEnabled(True)
        QTimer.singleShot(3000, finish)

    def export_rows(self):
        key = self.current_key()
        if key in self.extra_pages:
            return self.extra_pages[key].export_rows()
        page = self.pages[key]
        rows = [dict(page.model.rows[page.proxy.mapToSource(page.proxy.index(i, 0)).row()])
                for i in range(page.proxy.rowCount())]
        return VIEWS[key][0], rows

    def has_pending_action(self):
        return self.worker.active == 'service-action'

    def shutdown(self):
        if self.has_pending_action():
            return False
        self.closed = True
        self.timer.stop()
        self.age_timer.stop()
        self._show_timer.stop()
        self.worker.stop()
        complete = [page.shutdown() for page in self.extra_pages.values()]
        return all(complete)

    def closeEvent(self, event):
        if not self.shutdown():
            event.ignore()
        else:
            event.accept()
