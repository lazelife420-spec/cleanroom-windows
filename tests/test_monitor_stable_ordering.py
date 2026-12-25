"""Tests for stable process-list ordering under live telemetry refreshes."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QTreeView
import pytest

from foundry_monitor.process_model import ProcessFilter, ProcessModel


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def _proc(pid: int, name: str, cpu: float, *, created: float = 100.0, ppid: int = 0) -> dict:
    return {
        'pid': pid,
        'ppid': ppid,
        'name': name,
        'created': created,
        'native_created': int(created * 10_000_000),
        'cpu_percent': cpu,
        'rss': 64 * 1024 * 1024,
        'read_bps': 0,
        'write_bps': 0,
        'status': 'running',
        'username': 'FOUND\\alice',
        'num_threads': 4,
        'num_handles': 120,
        'executable': f'C:\\Apps\\{name}',
        'identity_available': True,
    }


def _rows(proxy: ProcessFilter) -> list[tuple[str, str]]:
    return [(proxy.index(i, 0).data(), proxy.index(i, 2).data()) for i in range(proxy.rowCount())]


def test_default_process_filter_preserves_dynamic_resorting(app):
    model, proxy = ProcessModel(), ProcessFilter()
    assert proxy.sort_locked is False
    proxy.setSourceModel(model)
    view = QTreeView()
    view.setModel(proxy)
    view.setSortingEnabled(True)
    view.sortByColumn(2, Qt.SortOrder.DescendingOrder)
    try:
        model.set_records([_proc(10, 'Alpha.exe', 80.0), _proc(20, 'Beta.exe', 10.0)], tree=False)
        assert [name for name, _ in _rows(proxy)] == ['Alpha.exe', 'Beta.exe']
        model.set_records([_proc(10, 'Alpha.exe', 5.0), _proc(20, 'Beta.exe', 95.0)], tree=False)
        assert [name for name, _ in _rows(proxy)] == ['Beta.exe', 'Alpha.exe']
    finally:
        view.close()
        view.deleteLater()


def test_sort_locked_keeps_rows_stable_across_live_telemetry_flips_and_resyncs(app):
    model = ProcessModel()
    proxy = ProcessFilter(sort_locked=True)
    proxy.setSourceModel(model)
    view = QTreeView()
    view.setModel(proxy)
    view.setSortingEnabled(True)
    view.sortByColumn(2, Qt.SortOrder.DescendingOrder)
    try:
        model.set_records([
            _proc(10, 'DropLow.exe', 5.0),
            _proc(20, 'KeepMid.exe', 40.0),
            _proc(30, 'KeepHigh.exe', 85.0),
        ], tree=False)
        assert _rows(proxy) == [
            ('KeepHigh.exe', '85.00'),
            ('KeepMid.exe', '40.00'),
            ('DropLow.exe', '5.00'),
        ]

        # Values invert dramatically across ticks: rows must remain pinned in place.
        model.set_records([
            _proc(10, 'DropLow.exe', 96.0),
            _proc(20, 'KeepMid.exe', 15.0),
            _proc(30, 'KeepHigh.exe', 2.0),
        ], tree=False)
        assert _rows(proxy) == [
            ('KeepHigh.exe', '2.00'),
            ('KeepMid.exe', '15.00'),
            ('DropLow.exe', '96.00'),
        ]

        # Filtering keeps surviving visible rows in their locked relative order
        # even when their values would re-order them under live sorting.
        proxy.set_query('Keep')
        assert [name for name, _ in _rows(proxy)] == ['KeepHigh.exe', 'KeepMid.exe']
        proxy.set_query('')

        # Manual re-sort commits the pending order cleanly once.
        proxy.resync_sort()
        assert _rows(proxy) == [
            ('DropLow.exe', '96.00'),
            ('KeepMid.exe', '15.00'),
            ('KeepHigh.exe', '2.00'),
        ]

        # Clicking header sort also applies immediately even while sort_locked is True.
        view.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        assert [name for name, _ in _rows(proxy)] == ['DropLow.exe', 'KeepHigh.exe', 'KeepMid.exe']

        # Unlocking restores automatic sorting on subsequent updates.
        proxy.set_sort_locked(False)
        view.sortByColumn(2, Qt.SortOrder.DescendingOrder)
        model.set_records([
            _proc(10, 'DropLow.exe', 1.0),
            _proc(20, 'KeepMid.exe', 30.0),
            _proc(30, 'KeepHigh.exe', 91.0),
        ], tree=False)
        assert _rows(proxy) == [
            ('KeepHigh.exe', '91.00'),
            ('KeepMid.exe', '30.00'),
            ('DropLow.exe', '1.00'),
        ]
    finally:
        view.close()
        view.deleteLater()


class _StubSampler:
    def sample(self, cancel=None):
        return {'rows': [], 'sampled_at': 0.0}


def test_window_stable_ordering_controls_and_resync(app, tmp_path):
    from foundry_monitor.window import MonitorWindow

    w = MonitorWindow(sampler=_StubSampler(), enable_tray=False, profile_dir=tmp_path / 'profile')
    w.timer.stop()
    w.health.stop()
    try:
        assert w.proxy.sort_locked is True
        assert w.sort_lock_button.text() == 'Order: Locked'

        r1 = _proc(101, 'alpha.exe', 80.0)
        r2 = _proc(202, 'beta.exe', 10.0)
        w._completed('processes', {'rows': [r1, r2], 'sampled_at': 1.0}, '')
        first_order = [w.proxy.index(i, 0).data() for i in range(w.proxy.rowCount())]
        assert first_order == ['alpha.exe', 'beta.exe']

        w._completed('processes', {'rows': [dict(r1, cpu_percent=3.0), dict(r2, cpu_percent=92.0)], 'sampled_at': 2.0}, '')
        locked_order = [w.proxy.index(i, 0).data() for i in range(w.proxy.rowCount())]
        assert locked_order == ['alpha.exe', 'beta.exe']

        w.resync_sort_button.click()
        resynced_order = [w.proxy.index(i, 0).data() for i in range(w.proxy.rowCount())]
        assert resynced_order == ['beta.exe', 'alpha.exe']

        w.sort_lock_button.click()
        assert w.proxy.sort_locked is False
        assert w.sort_lock_button.text() == 'Order: Live'
    finally:
        w.close()
        w.deleteLater()
