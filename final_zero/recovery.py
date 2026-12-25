"""One recovery inventory and native review surface; mutations use existing services.

The caller runs load_recovery/restore_recovery on its foreground TaskRunner.
The dialog never reads files, enumerates Windows, or starts a worker itself.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QDialog, QVBoxLayout

from final_zero.models import Column
from final_zero.widgets import DataPage, button, label


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode('utf-8')).hexdigest()


def _entry(source, family, identity, *, name, state, available, explanation,
           location='', saved_copy='', when=''):
    return {'recovery_id': family + ':' + _digest(identity),
            'review_fingerprint': _digest(source), 'source_record': dict(source),
            'family': family, 'name': name, 'state': state,
            'restorable': bool(available), 'explanation': explanation,
            'src': location, 'dest': saved_copy, 'when': when,
            'category': {'archive': 'Files and folders', 'registry': 'Registry backups',
                         'startup': 'Startup entries', 'deleted': 'Permanent deletion',
                         'recycle': 'Windows Recycle Bin'}[family]}


def load_recovery(service):
    """Read current eligibility without creating or replacing any recovery data."""
    snapshot = service.snapshot(verify=True)
    rows, warnings = [], []
    for record in snapshot.get('records', []):
        family = 'registry' if str(record.get('src', '')).startswith('REGISTRY::') else 'archive'
        state = str(record.get('state') or 'Unavailable')
        available = bool(record.get('restorable'))
        explanation = {
            'Restored': 'This recovery record was already restored. No second restore is available.',
            'Deleted from archive': 'The archived copy was permanently deleted. Final Zero cannot restore it.',
            'Archive copy missing': 'The saved copy is missing or its drive is unavailable. Reconnect the drive and refresh.',
            'Archive copy changed': 'The saved copy no longer matches its recorded file, type or size. Restore is blocked.',
            'Destination conflict': 'Several records refer to the same saved copy. Restore is blocked until the ambiguity is resolved.',
        }.get(state, 'No currently restorable copy is established by this record.')
        if available:
            if family == 'registry':
                explanation = ('The saved registry export is available. Restore imports its recorded values; '
                               'this can replace current values and may require administrator rights.')
            else:
                explanation = ('The archived copy passed the current availability checks. Restore returns it '
                               'to its original location. An existing file is preserved under a unique conflict name.')
        if family == 'registry' and record.get('mutation_status') in ('pending', 'failed'):
            state, available = 'Review required', False
            explanation = ('The original registry change was not confirmed complete. This backup is retained '
                           'for inspection; automatic restore is blocked because the live values may still exist.')
        rows.append(_entry(record, family,
            [record.get(key) for key in ('event_id', 'src', 'dest', 'when')],
            name=str(record.get('name') or record.get('src') or 'Recovery record'),
            state=state, available=available, explanation=explanation,
            location=str(record.get('src') or ''), saved_copy=str(record.get('dest') or ''),
            when=str(record.get('when') or '')))

    # Permanent and Recycle Bin actions need an explicit answer here too. They
    # are not archive records and must never acquire a Restore button by inference.
    for action in snapshot.get('actions', []):
        kind = action.get('action')
        if kind not in ('deleted', 'trashed') or not action.get('ok', True):
            continue
        family = 'deleted' if kind == 'deleted' else 'recycle'
        source = str(action.get('src') or action.get('path') or '')
        explanation = ('No Final Zero recovery copy was kept. Permanent deletion cannot be undone here.'
                       if family == 'deleted' else
                       'Windows Recycle Bin manages this item. Its current presence there is not verified by Final Zero.')
        rows.append(_entry(action, family,
            [action.get(key) for key in ('event_id', 'src', 'path', 'when')],
            name=Path(source).name or 'Recorded item',
            state='Not recoverable here' if family == 'deleted' else 'Use Windows Recycle Bin',
            available=False, explanation=explanation, location=source,
            when=str(action.get('when') or '')))

    if getattr(service, 'sandbox_root', None) is not None:
        warnings.append('Startup recovery is unavailable in the temporary demo workspace.')
    else:
        try:
            startup = service.startup()
        except Exception as error:
            warnings.append(f'Startup recovery could not be read: {error}')
        else:
            for record in startup:
                if record.get('kind') not in ('disabled', 'recovery'):
                    continue
                available = record['kind'] == 'disabled'
                location = str(record.get('hive', '')) + '\\' + str(record.get('key', ''))
                rows.append(_entry(record, 'startup',
                    [str(record.get(key, '')).casefold() for key in ('hive', 'key', 'name')],
                    name=str(record.get('name') or 'Startup entry'),
                    state='Ready to re-enable' if available else 'Already active · backup retained',
                    available=available,
                    explanation=('Re-create the saved startup command for the next sign-in. '
                                 'This does not launch the program now. A different live value will not be overwritten.'
                                 if available else 'This startup entry is still active. Its retained backup is inspection-only.'),
                    location=location, saved_copy='Local startup recovery record',
                    when=str(record.get('disabled_at') or '')))
    return {'snapshot': snapshot, 'rows': rows, 'warnings': warnings,
            'available_count': sum(row['restorable'] for row in rows)}


def restore_recovery(service, selected, cancel=None, progress=None):
    """Revalidate the complete review before dispatching existing restore actions."""
    selected = list(selected)
    if not selected:
        raise ValueError('Select a recovery item first.')
    fresh = load_recovery(service)
    by_id = {}
    for row in fresh['rows']:
        by_id.setdefault(row['recovery_id'], []).append(row)
    validated, seen = [], set()
    for reviewed in selected:
        identity = reviewed.get('recovery_id')
        matches = by_id.get(identity, [])
        if (identity in seen or len(matches) != 1 or not matches[0]['restorable']
                or matches[0]['review_fingerprint'] != reviewed.get('review_fingerprint')):
            raise ValueError('A recovery selection changed, is unavailable, or is ambiguous. Refresh and review it again.')
        seen.add(identity)
        validated.append(matches[0])
    results = []
    for index, row in enumerate(validated):
        if cancel is not None and cancel.is_set():
            break
        if progress is not None:
            progress({'operation': 'recovery', 'message': f'Restoring {row["name"]}',
                      'done': index, 'total': len(validated)})
        try:
            if row['family'] == 'startup':
                result = service.set_startup_enabled(row['source_record'], True)
                ok, message = True, result['message']
            else:
                result = service.restore([row['source_record']])
                item = result['results'][0]
                ok, message = bool(item['ok']), item['message']
        except Exception as error:
            ok, message = False, str(error)
        results.append({'item': row, 'ok': ok, 'message': message})
    recovery = load_recovery(service)
    return {'results': results, 'snapshot': recovery['snapshot'], 'recovery': recovery,
            'stopped': len(results) != len(validated), 'remaining': len(validated) - len(results)}


class RecoveryDialog(QDialog):
    refreshRequested = Signal()
    restoreRequested = Signal(list)

    def __init__(self, parent, result=None):
        super().__init__(parent)
        self.setWindowTitle('Final Zero — Recovery center')
        self.setAccessibleName('Final Zero Recovery center')
        self.resize(1120, 760)
        self.setMinimumSize(760, 520)
        self._busy = False
        self._result = {'rows': [], 'warnings': [], 'available_count': 0}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.page = DataPage('Recovery center',
            'Review saved files, registry exports and startup backups before restoring.',
            [Column('name', 'Item'), Column('category', 'Recovery type'),
             Column('state', 'Current state'), Column('when', 'Recorded')],
            empty='No recovery records yet. Archived files and saved Windows changes will appear here.')
        self.page.setProperty('station', 'vault')
        self.page.header_frame.material = 'vault'
        self.page.work_frame.material = 'vault'
        self.page.table.setStyleSheet('QTableView {background:#0e2028; alternate-background-color:#152a32;} '
                                     'QHeaderView::section {background:#2b3d43;}')
        for index, width in enumerate((200, 150, 220, 160)):
            self.page.table.setColumnWidth(index, width)
        self.page.detail_hint.setText('Select an item to see exactly what restoring it will do.')
        self.page.detail_title.setAccessibleName('Selected recovery item')
        self.page.detail_body.setAccessibleName('Recovery explanation and original location')
        self.page.table.setAccessibleName('Recovery records')
        self.page.table.setAccessibleDescription('Select one or more rows. Only available recovery records can be restored.')
        self.category = QComboBox()
        self.category.setAccessibleName('Filter recovery type')
        for text, value in (('All recovery types', ''), ('Files and folders', 'archive'),
                            ('Registry backups', 'registry'), ('Startup entries', 'startup'),
                            ('Permanent deletion', 'deleted'), ('Windows Recycle Bin', 'recycle')):
            self.category.addItem(text, value)
        self.category.currentIndexChanged.connect(self._filter)
        self.page.filtersReset.connect(lambda: self.category.setCurrentIndex(0))
        self.page.tools.addWidget(self.category)
        self.refresh_btn = button('Refresh availability', self.refreshRequested.emit)
        self.refresh_btn.setAccessibleName('Refresh recovery availability')
        self.page.tools.addWidget(self.refresh_btn)
        self.status = label('Loading recovery records…', kind='muted', wrap=True)
        self.status.setAccessibleName('Recovery status')
        self.page.layout.insertWidget(1, self.status)
        self.review = label('Choose an item to review its recovery action.', kind='muted', wrap=True)
        self.review.setAccessibleName('Selected restore consequences')
        self.page.work_layout.insertWidget(self.page.work_layout.count() - 1, self.review)
        self.restore_btn = button('Restore selected', self._request_restore, kind='primary')
        self.restore_btn.setAccessibleName('Restore selected recovery records')
        self.restore_btn.setAutoDefault(False)
        self.close_btn = button('Close', self.reject)
        self.close_btn.setAutoDefault(False)
        self.page.footer.addWidget(self.close_btn)
        self.page.footer.addWidget(self.restore_btn)
        self.page.context_actions = [self.restore_btn]
        self.page.table.selectionModel().selectionChanged.connect(self._selection)
        self.page.model.modelReset.connect(self._selection)
        layout.addWidget(self.page)
        if result is not None:
            self.set_result(result)
        else:
            self._selection()

    def _filter(self):
        family = self.category.currentData()
        self.page.proxy.set_predicate(None if not family else lambda row: row['family'] == family)
        self._selection()

    def set_result(self, result):
        self._result = result
        self.page.model.replace(result['rows'])
        count, total = result['available_count'], len(result['rows'])
        self.status.setText(f'{count:,} available to restore · {total:,} recovery records'
                            + ('\n' + '\n'.join(result['warnings']) if result['warnings'] else ''))
        self._selection()

    def set_busy(self, busy):
        self._busy = bool(busy)
        self.refresh_btn.setEnabled(not busy)
        self.category.setEnabled(not busy)
        self.page.search.setEnabled(not busy)
        self.page.table.setEnabled(not busy)
        self._selection()

    def set_outcome(self, result):
        self.set_result(result['recovery'])
        successful = sum(item['ok'] for item in result['results'])
        failed = [item for item in result['results'] if not item['ok']]
        self.status.setText(f'{successful:,} restored · {len(failed):,} unsuccessful'
                            + (f' · {result["remaining"]:,} not started' if result.get('remaining') else '')
                            + ('\n' + '\n'.join(f'{item["item"]["name"]}: {item["message"]}' for item in failed) if failed else ''))

    def _selection(self, *args):
        rows = self.page.selected()
        self.page.summary.setText(f'{len(self._result["rows"]):,} recovery records · {len(rows):,} selected')
        enabled = bool(rows) and all(row.get('restorable') for row in rows) and not self._busy
        self.restore_btn.setEnabled(enabled)
        if not rows:
            self.review.setText('Choose an item to review its recovery action.')
            return
        descriptions = list(dict.fromkeys(row['explanation'] for row in rows))
        self.review.setText('\n'.join(descriptions))
        self.page.detail_hint.setText(rows[0]['explanation'])
        source = rows[0].get('source_record', {})
        fields = [('Original location', rows[0].get('src')), ('Saved copy', rows[0].get('dest')),
                  ('Current state', rows[0].get('state')), ('Recorded', rows[0].get('when')),
                  ('Saved startup command', source.get('command'))]
        self.page.detail_body.setText('\n\n'.join(f'{name}\n{value}' for name, value in fields if value))
        self.restore_btn.setText('Re-enable selected startup entries' if all(row['family'] == 'startup' for row in rows)
                                 else 'Restore selected')

    def _request_restore(self):
        rows = self.page.selected()
        if rows and all(row.get('restorable') for row in rows) and not self._busy:
            self.restoreRequested.emit(rows)
