import csv
import time

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtWidgets import QApplication
import pytest

from foundry_monitor.process_model import (ACTIVITY_ROLE, BACKGROUND_ROLE, BUSY_ROLE, COLUMNS,
    FOREGROUND_ROLE, NEW_PROCESS_ROLE, ProcessModel, ProcessFilter, activity_for, identity_key)
from foundry_monitor.recording import SessionRecorder, export_records


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def row(pid, parent=0, created=100, **extra):
    return {'pid': pid, 'ppid': parent, 'created': created, 'name': f'Process{pid}',
            'executable': f'C:/Example/{pid}.exe', 'cpu_percent': float(pid), 'rss': 1024, **extra}


def test_counters_update_without_resetting_process_identity(app):
    model = ProcessModel()
    first = row(10)
    model.set_records([first])
    index = QPersistentModelIndex(model.index(0, 0))
    assert not model.set_records([dict(first, cpu_percent=90)])
    assert index.isValid()
    assert model.index(0, 2).data() == '90.00'
    model.set_records([row(10, created=200)])
    assert not index.isValid(), 'PID reuse must invalidate the old selection.'


def test_cycles_and_reused_parents_do_not_create_unreachable_rows(app):
    model = ProcessModel()
    model.set_records([row(10, 11), row(11, 10), row(12, 13, 50), row(13, created=100)])
    assert model.rowCount() == 4
    model.set_records([row(10), row(11, 10, 200)])
    assert model.rowCount() == 1
    assert model.rowCount(model.index(0, 0)) == 1
    assert model.parent(model.index_for_key(identity_key(row(11, 10, 200)))).data() == 'Process10'


def test_numeric_sort_and_exact_pid_filter(app):
    model, proxy = ProcessModel(), ProcessFilter()
    proxy.setSourceModel(model)
    model.set_records([row(10), row(100), row(20)], tree=False)
    proxy.sort(2, Qt.SortOrder.DescendingOrder)
    assert proxy.index(0, 0).data(Qt.ItemDataRole.UserRole)['pid'] == 100
    proxy.set_query('pid:10')
    assert proxy.rowCount() == 1
    assert proxy.index(0, 0).data(Qt.ItemDataRole.UserRole)['pid'] == 10


def test_process_churn_preserves_unrelated_rows_and_removes_only_exited_subtrees(app):
    from PySide6.QtTest import QAbstractItemModelTester
    model, proxy = ProcessModel(), ProcessFilter()
    tester = QAbstractItemModelTester(model, QAbstractItemModelTester.FailureReportingMode.Fatal)
    proxy.setSourceModel(model)
    original = [row(10), row(11, 10, 101), row(20), row(21, 20, 101)]
    model.set_records(original)
    stable = QPersistentModelIndex(model.index_for_key(identity_key(original[1])))
    removed = QPersistentModelIndex(model.index_for_key(identity_key(original[3])))
    resets = []
    model.modelReset.connect(lambda: resets.append(True))
    # A whole exiting subtree and a new subtree coexist with surviving rows.
    changed = original[:2] + [row(30), row(31, 30, 101), row(32, 31, 102)]
    assert not model.set_records(changed)
    assert not resets and stable.isValid() and not removed.isValid()
    assert stable.data() == 'Process11'
    assert model.parent(model.index_for_key(identity_key(changed[-1]))).data() == 'Process31'
    # Removing/inserting rows before an existing sibling updates its persistent index.
    assert not model.set_records(changed + [row(5)])
    assert stable.isValid() and stable.parent().row() == 1
    assert not model.set_records(changed)
    assert stable.isValid() and stable.parent().row() == 0
    # A surviving process that changes parent needs a genuine reset.
    assert model.set_records([row(10), row(11, 30, 101), *changed[2:]])
    assert len(resets) == 1 and not stable.isValid()
    assert tester is not None


def test_one_proxy_refresh_per_frame_preserves_sort_and_filter_updates(app):
    class CountedFilter(ProcessFilter):
        def __init__(self):
            self.invalidations = 0
            super().__init__()

        def invalidate(self):
            self.invalidations += 1
            super().invalidate()

    model, proxy = ProcessModel(), CountedFilter()
    proxy.setSourceModel(model)
    records = [row(10), row(11, 10, 101), row(20), row(21, 20, 101)]
    model.set_records(records)
    proxy.sort(2, Qt.SortOrder.DescendingOrder)
    assert proxy.index(0, 0).data() == 'Process20'
    proxy.invalidations = 0
    model.set_records([dict(item, cpu_percent=100 - item['pid']) for item in records])
    assert proxy.invalidations == 1
    assert proxy.index(0, 0).data() == 'Process10'
    proxy.set_query('renamed')
    assert proxy.rowCount() == 0
    model.set_records([dict(item, name='renamed') if item['pid'] == 11 else item for item in records])
    assert proxy.rowCount() == 1
    assert proxy.rowCount(proxy.index(0, 0)) == 1
    assert proxy.index(0, 0, proxy.index(0, 0)).data() == 'renamed'


def test_native_index_bounds_do_not_reenter_virtual_row_count(app, monkeypatch):
    model = ProcessModel()
    model.set_records([row(10), row(11, 10, 101)])
    monkeypatch.setattr(model, 'hasIndex', lambda *_: pytest.fail('index must not round-trip through Qt hasIndex'))
    parent = model.index(0, 0)
    assert parent.isValid() and model.index(0, 0, parent).data() == 'Process11'
    for row_index, column_index, ancestor in [(-1, 0, QModelIndex()), (0, -1, QModelIndex()),
            (0, 99, QModelIndex()), (2, 0, QModelIndex()), (0, 0, model.index(0, 1))]:
        assert not model.index(row_index, column_index, ancestor).isValid()


def test_accessible_cell_text_matches_display_and_updates_with_live_values(app):
    model = ProcessModel()
    original = row(10, rss=2048, cpu_percent=12.5, metadata_state='pending', username=None)
    model.set_records([original])
    roles = []
    model.dataChanged.connect(lambda first, last, changed: roles.extend(changed))
    for column in range(model.columnCount()):
        index = model.index(0, column)
        assert index.data(Qt.ItemDataRole.AccessibleTextRole) == index.data(Qt.ItemDataRole.DisplayRole)
    assert model.index(0, 7).data(Qt.ItemDataRole.AccessibleTextRole) == 'Identity warming…'
    model.set_records([dict(original, rss=8192, cpu_percent=25, metadata_state='ready', username='Fixture owner')])
    assert model.index(0, 2).data(Qt.ItemDataRole.AccessibleTextRole) == '25.00'
    assert model.index(0, 3).data(Qt.ItemDataRole.AccessibleTextRole) == '8.0 KiB'
    assert model.index(0, 7).data(Qt.ItemDataRole.AccessibleTextRole) == 'Fixture owner'
    assert Qt.ItemDataRole.AccessibleTextRole in roles


def test_every_cached_column_tracks_sibling_insert_remove_and_pid_reuse(app):
    from PySide6.QtTest import QAbstractItemModelTester
    model = ProcessModel()
    tester = QAbstractItemModelTester(model, QAbstractItemModelTester.FailureReportingMode.Fatal)
    model.set_records([row(20), row(30)])
    stable = [QPersistentModelIndex(model.index(1, column)) for column in range(model.columnCount())]
    model.set_records([row(10), row(20), row(30)])
    for column in range(model.columnCount()):
        current = model.index(2, column)
        assert current.row() == 2 and current == stable[column]
        assert current.data(Qt.ItemDataRole.UserRole)['pid'] == 30
    model.set_records([row(30)])
    for column in range(model.columnCount()):
        current = model.index(0, column)
        assert current.row() == 0 and current == stable[column]
        assert current.data(Qt.ItemDataRole.UserRole)['pid'] == 30
    model.set_records([row(30, created=200)])
    assert all(not index.isValid() for index in stable)
    assert model.index(0, 1).data() == '30' and tester is not None


def test_empty_filter_does_not_request_source_cell_data(app, monkeypatch):
    model, proxy = ProcessModel(), ProcessFilter()
    model.set_records([row(10)])
    proxy.setSourceModel(model)
    monkeypatch.setattr(model, 'index', lambda *args: pytest.fail('empty filtering needs no cell lookup'))
    assert proxy.filterAcceptsRow(0, QModelIndex())


def test_generation_reset_preserves_user_column_widths_and_visibility(app):
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QTreeView
    model, proxy = ProcessModel(), ProcessFilter()
    proxy.setSourceModel(model)
    view = QTreeView()
    view.setModel(proxy)
    try:
        view.setColumnWidth(0, 233)
        view.setColumnHidden(7, True)
        first = [row(10), row(11, 10, 101), row(20)]
        model.set_records(first)
        assert view.columnWidth(0) == 233 and view.isColumnHidden(7)
        # Reparenting is a full generation-aware reset, not ordinary churn.
        assert model.set_records([row(10), row(11, 20, 101), row(20)])
        assert view.columnWidth(0) == 233 and view.isColumnHidden(7)
    finally:
        view.close()
        view.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize(('changes', 'expected'), [
    ({'cpu_percent': 0, 'read_bps': 0, 'write_bps': 0}, 'idle'),
    ({'cpu_percent': .099, 'read_bps': 2048, 'write_bps': 2047}, 'idle'),
    ({'cpu_percent': .1, 'read_bps': 0, 'write_bps': 0}, 'active'),
    ({'cpu_percent': 0, 'read_bps': 2048, 'write_bps': 2048}, 'active'),
    ({'cpu_percent': None, 'read_bps': 4096, 'write_bps': None}, 'active'),
    ({'cpu_percent': 0, 'read_bps': None, 'write_bps': 0}, 'unavailable'),
    ({'cpu_percent': None, 'read_bps': None, 'write_bps': None}, 'unavailable'),
    ({'cpu_percent': float('nan'), 'read_bps': 0, 'write_bps': 0}, 'unavailable'),
    ({'cpu_percent': -1, 'read_bps': 0, 'write_bps': 0}, 'unavailable'),
    ({'cpu_percent': 70, 'read_bps': 100000, 'status': 'stopped'}, 'suspended'),
    ({'cpu_percent': 70, 'status': 'suspended'}, 'suspended'),
])
def test_activity_uses_measured_work_separately_from_running_state(changes, expected):
    assert activity_for(row(10, **{'status': 'running', **changes})) == expected


def test_activity_column_and_native_roles_do_not_reclassify_idle_cpu_as_busy(app):
    model = ProcessModel()
    idle = row(0, cpu_percent=None, cpu_idle_percent=99, status='running', read_bps=0, write_bps=0)
    model.set_records([idle, row(10, cpu_percent=10, status='running'), row(20, cpu_percent=90, status='stopped')])
    assert COLUMNS[6] == ('status', 'State') and COLUMNS[10] == ('executable', 'Executable')
    assert COLUMNS[11] == ('activity', 'Activity')
    assert model.index(0, 11).data() == 'Idle'
    assert model.index(0, 0).data(ACTIVITY_ROLE) == 'idle'
    assert model.index(0, 0).data(BUSY_ROLE) is False
    assert model.index(1, 0).data(BUSY_ROLE) is True
    assert model.index(2, 0).data(BUSY_ROLE) is False
    assert model.activity_counts() == {'all': 3, 'active': 1, 'idle': 1, 'suspended': 1,
                                       'unavailable': 0, 'new': 0, 'busy': 1}
    assert all(name not in ProcessModel.__dict__ for name in ('data', 'index', 'rowCount', 'parent'))


def test_semantic_brushes_live_in_native_cells_and_heat_never_colors_ram_as_danger(app):
    from foundry_monitor.visuals import COLORS, TINTS
    model = ProcessModel()
    sample = row(10, cpu_percent=30, rss=8 * 2**30, read_bps=8 * 2**20, write_bps=0, status='running')
    model.set_records([sample])
    held = QPersistentModelIndex(model.index(0, 0))
    assert model.index(0, 2).data(FOREGROUND_ROLE).color().name() == COLORS['danger']
    assert model.index(0, 2).data(BACKGROUND_ROLE).color().name() == TINTS['danger']
    for column in (3, 4):
        assert model.index(0, column).data(FOREGROUND_ROLE).color().name() == COLORS['info']
        assert model.index(0, column).data(BACKGROUND_ROLE).color().name() == TINTS['info']
    assert 'not danger' in model.index(0, 2).data(Qt.ItemDataRole.ToolTipRole)
    assert 'not memory pressure' in model.index(0, 3).data(Qt.ItemDataRole.ToolTipRole)
    changes = []
    model.dataChanged.connect(lambda first, last, roles: changes.extend(roles))
    model.set_records([dict(sample, cpu_percent=0, rss=1024, read_bps=0)])
    assert held.isValid() and held.data(ACTIVITY_ROLE) == 'idle'
    assert model.index(0, 2).data(BACKGROUND_ROLE) is None
    assert model.index(0, 3).data(BACKGROUND_ROLE) is None
    assert {ACTIVITY_ROLE, BUSY_ROLE, FOREGROUND_ROLE, BACKGROUND_ROLE}.issubset(changes)
    assert model.index(0, 11).data(Qt.ItemDataRole.AccessibleTextRole) == 'Idle'


def test_newly_observed_hint_has_initial_baseline_ttl_and_no_departed_ghosts(app):
    now = [0.0]
    model = ProcessModel(clock=lambda: now[0])
    model.set_records([])
    model.set_records([row(10)])
    assert model.activity_counts()['new'] == 0
    now[0] = 1
    model.set_records([row(10), row(20)])
    assert model.index(1, 0).data(NEW_PROCESS_ROLE) is True
    assert model.index(1, 11).data().endswith(' · New')
    removed = QPersistentModelIndex(model.index(1, 0))
    model.set_records([row(10)])
    assert not removed.isValid() and model.activity_counts()['new'] == 0
    assert not model._new_until and set(model._observed) == {10}
    model.set_records([row(10), row(30)])
    now[0] = 6
    model.set_records([row(10), row(30)])
    assert model.index(1, 0).data(NEW_PROCESS_ROLE) is False
    assert not model._new_until and model.activity_counts()['new'] == 0


def test_metadata_warming_is_not_new_but_verified_pid_reuse_is(app):
    now = [10.0]
    model = ProcessModel(clock=lambda: now[0])
    warming = row(10, created=None, executable='', metadata_state='pending')
    model.set_records([warming])
    model.set_records([row(10, created=100)])
    assert model.activity_counts()['new'] == 0
    old = QPersistentModelIndex(model.index(0, 0))
    now[0] = 11
    model.set_records([row(10, created=200)])
    assert not old.isValid() and model.index(0, 0).data(NEW_PROCESS_ROLE) is True
    # A view-mode reset/reparenting does not turn surviving processes into new arrivals.
    now[0] = 17
    model.set_records([row(10, created=200)], tree=False)
    assert model.activity_counts()['new'] == 0


def test_new_filter_expires_without_reset_or_mutating_sampler_rows(app):
    now = [0.0]
    model, proxy = ProcessModel(clock=lambda: now[0]), ProcessFilter()
    proxy.setSourceModel(model)
    records = [row(10), row(20)]
    model.set_records(records[:1], tree=False)
    now[0] = 1
    model.set_records(records, tree=False)
    held = QPersistentModelIndex(model.index_for_key(identity_key(records[1])))
    resets = []
    model.modelReset.connect(lambda: resets.append(True))
    proxy.set_activity('new')
    assert proxy.rowCount() == 1 and proxy.index(0, 1).data() == '20'
    assert sum(proxy.matches_row(node.row) for node in model.nodes.values()) == 1
    now[0] = 6
    model.set_records(records, tree=False)
    assert proxy.rowCount() == 0 and held.isValid() and not resets
    assert held.data(NEW_PROCESS_ROLE) is False
    assert all('activity' not in record for record in records)


def test_activity_filters_keep_tree_context_but_direct_counts_do_not_count_ancestors(app):
    model, proxy = ProcessModel(), ProcessFilter()
    proxy.setSourceModel(model)
    parent = row(10, cpu_percent=0, read_bps=0, write_bps=0, status='running')
    child = row(11, parent=10, created=101, cpu_percent=20, status='running')
    model.set_records([parent, child])
    proxy.set_activity('busy')
    assert proxy.rowCount() == 1 and proxy.index(0, 0).data() == 'Process10'
    assert proxy.rowCount(proxy.index(0, 0)) == 1
    assert sum(proxy.matches_row(node.row) for node in model.nodes.values()) == 1
    proxy.set_query('pid:10')
    assert proxy.rowCount() == 0, 'A name/PID match must also match the selected activity.'
    proxy.set_query('pid:11')
    assert proxy.rowCount() == 1
    model.set_records([parent, dict(child, cpu_percent=0, read_bps=0, write_bps=0)])
    assert proxy.rowCount() == 0
    proxy.set_activity('idle')
    assert proxy.rowCount() == 1
    assert sum(proxy.matches_row(node.row) for node in model.nodes.values()) == 1
    with pytest.raises(ValueError):
        proxy.set_activity('dangerous')


def test_activity_only_filter_reads_cached_roles_without_copying_row_payload(app, monkeypatch):
    model, proxy = ProcessModel(), ProcessFilter()
    model.set_records([row(10)])
    proxy.setSourceModel(model)
    proxy.set_activity('busy')
    original = QModelIndex.data
    def data(index, role=Qt.ItemDataRole.DisplayRole):
        assert role != Qt.ItemDataRole.UserRole
        return original(index, role)
    monkeypatch.setattr(QModelIndex, 'data', data)
    assert proxy.filterAcceptsRow(0, QModelIndex())


def test_export_preserves_zero_and_blocks_spreadsheet_formula(tmp_path):
    path = tmp_path / 'snapshot.csv'
    export_records(path, [{'name': '=1+1', 'cpu_percent': 0, 'rss': None}])
    with path.open(encoding='utf-8-sig', newline='') as stream:
        saved = list(csv.DictReader(stream))
    assert saved == [{'name': "'=1+1", 'cpu_percent': '0', 'rss': ''}]
    with pytest.raises(FileExistsError):
        export_records(path, [{'name': 'overwrite'}])


def test_export_json_redaction_and_checksum_integrity(tmp_path):
    import json
    import hashlib
    path = tmp_path / 'snapshot.json'
    rows = [{'name': 'code.exe', 'username': 'CORP\\JohnDoe',
             'executable': 'C:\\Users\\JohnDoe\\AppData\\Local\\code.exe',
             'cpu_percent': 4.2, 'rss': 1048576}]
    result = export_records(path, rows, scope='processes', redact_private=True)
    assert result['rows'] == 1
    assert result['redacted'] is True
    assert result['sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()
    data = json.loads(path.read_text(encoding='utf-8'))
    assert data['product'] == 'Shadow State'
    assert data['publisher'] == 'The Proof Foundry'
    assert data['redacted'] is True
    assert data['rows'][0]['username'] == '[REDACTED]'
    assert 'JohnDoe' not in data['rows'][0]['executable']
    assert 'C:\\Users\\[REDACTED]\\AppData' in data['rows'][0]['executable']
    assert 'metric_definitions' in data


def test_recorder_finishes_queued_samples_and_enforces_limits(tmp_path):
    recorder = SessionRecorder(tmp_path / 'samples.csv', max_rows=3)
    recorder.submit([row(10), row(11), row(12), row(13)])
    assert recorder.finished.wait(3)
    assert recorder.rows_written == 3
    assert 'limit' in recorder.reason
    assert not recorder.error
    assert not recorder.submit([row(14)])
    second = SessionRecorder(tmp_path / 'second.csv')
    second.submit([row(21)])
    started = time.monotonic()
    second.stop()
    assert time.monotonic() - started < .1
    assert second.finished.wait(3)
    assert second.rows_written == 1
