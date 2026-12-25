"""Tests for Trace Lock generation pinning, exit detection, and PID reuse isolation."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
import pytest

from foundry_monitor.trace_lock import (
    TRACE_EXITED,
    TRACE_LOCKED,
    TRACE_PID_REUSED,
    TRACE_STANDBY,
    TraceLockController,
)


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def _row(
    pid: int = 420,
    name: str = 'worker.exe',
    *,
    created: float | None = 1000.0,
    native_created: int | None = 133_000_000_000_000_000,
    cpu: float = 12.5,
    rss: int = 128 * 1024 * 1024,
    executable: str | None = 'C:\\Apps\\worker.exe',
    ppid: int = 100,
) -> dict:
    return {
        'pid': pid,
        'ppid': ppid,
        'name': name,
        'created': created,
        'native_created': native_created,
        'cpu_percent': cpu,
        'rss': rss,
        'read_bps': 4096,
        'write_bps': 2048,
        'status': 'running',
        'username': 'FOUND\\alice',
        'num_threads': 6,
        'num_handles': 240,
        'executable': executable or '',
        'identity_available': bool(created is not None),
        'rate_quality': {'cpu_percent': 'ok', 'read_bps': 'ok', 'write_bps': 'ok'},
    }


def test_trace_lock_lifecycle_live_exit_and_pid_reuse_isolation():
    ctrl = TraceLockController()
    assert ctrl.status == TRACE_STANDBY
    assert not ctrl.is_locked

    target = _row(420, 'worker.exe', cpu=15.0)
    state = ctrl.lock(target, sampled_at=10.0, frame_id='f1')
    assert state.status == TRACE_LOCKED
    assert ctrl.is_same_target(target)

    # Live telemetry update for same generation stays LOCKED with updated metrics.
    updated = _row(420, 'worker.exe', cpu=67.3, rss=256 * 1024 * 1024)
    state = ctrl.reconcile([updated, _row(999, 'other.exe', created=500.0, native_created=500)], sampled_at=12.0, frame_id='f2')
    assert state.status == TRACE_LOCKED
    assert state.live_row['cpu_percent'] == 67.3
    assert state.last_seen_at == 12.0

    # Process disappears from live inventory -> EXITED, keeping last_row safely.
    state = ctrl.reconcile([_row(999, 'other.exe', created=500.0, native_created=500)], sampled_at=14.0, frame_id='f3')
    assert state.status == TRACE_EXITED
    assert ctrl.active_row is None
    assert state.last_row['cpu_percent'] == 67.3
    assert state.ended_at == 14.0

    # Another process inherits PID 420 -> PID_REUSED; NEVER retarget onto impostor.
    impostor = _row(420, 'malware.exe', created=2000.0, native_created=266_000_000_000_000_000, cpu=99.0, executable='C:\\Temp\\malware.exe')
    assert not ctrl.is_same_target(impostor)
    state = ctrl.reconcile([impostor], sampled_at=16.0, frame_id='f4')
    assert state.status == TRACE_PID_REUSED
    assert ctrl.active_row is None
    assert state.last_row['name'] == 'worker.exe'
    assert state.reused_by['name'] == 'malware.exe'

    # Unlock returns cleanly to STANDBY.
    state = ctrl.unlock()
    assert state.status == TRACE_STANDBY
    assert state.target is None


def test_trace_lock_metadata_warming_enriches_without_false_reuse():
    ctrl = TraceLockController()
    cold = _row(77, 'service.exe', created=None, native_created=None, executable='')
    ctrl.lock(cold, sampled_at=1.0)
    warm = _row(77, 'service.exe', created=150.0, native_created=1500, executable='C:\\Svc\\service.exe')
    state = ctrl.reconcile([warm], sampled_at=2.0)
    assert state.status == TRACE_LOCKED
    assert state.target.generation.is_known
    assert state.target.executable == 'C:\\Svc\\service.exe'


class _StubSampler:
    def sample(self, cancel=None):
        return {'rows': [], 'sampled_at': 0.0}


def test_window_trace_lock_forensic_deck_filtering_locate_and_pid_reuse(app, tmp_path):
    from foundry_monitor.window import MonitorWindow

    w = MonitorWindow(sampler=_StubSampler(), enable_tray=False, profile_dir=tmp_path / 'profile')
    w.timer.stop()
    w.health.stop()
    try:
        worker = _row(420, 'worker.exe', cpu=18.0)
        bystander = _row(500, 'bystander.exe', created=900.0, native_created=9000, cpu=5.0, executable='C:\\Apps\\bystander.exe')
        w._completed('processes', {'rows': [worker, bystander], 'sampled_at': 10.0}, '')

        # Select worker.exe and lock Trace Lock.
        for i in range(w.proxy.rowCount()):
            if w.proxy.index(i, 0).data() == 'worker.exe':
                w.processes.setCurrentIndex(w.proxy.index(i, 0))
                break
        w.trace_lock_button.click()
        assert w.trace_lock.status == TRACE_LOCKED
        assert w.forensic_badge.text() == 'LOCKED'
        assert w.trace_lock_button.text() == 'Unlock trace'

        # Filter out worker.exe completely; forensic deck keeps updating live metrics for worker.exe!
        w.search.setText('bystander')
        assert w.proxy.rowCount() == 1 and w.proxy.index(0, 0).data() == 'bystander.exe'
        w._completed(
            'processes',
            {'rows': [dict(worker, cpu_percent=74.2), bystander], 'sampled_at': 12.0},
            '',
        )
        assert w.forensic_badge.text() == 'LOCKED'
        assert 'worker.exe' in w.forensic_title.text()
        assert w.gauge_cpu.value_text == '74.2%'

        # Locate clears filter and selects worker.exe again.
        w.trace_jump_button.click()
        assert w.search.text() == ''
        assert w.selected_row()['pid'] == 420

        # Selecting bystander does not steal the Trace Lock.
        for i in range(w.proxy.rowCount()):
            if w.proxy.index(i, 0).data() == 'bystander.exe':
                w.processes.setCurrentIndex(w.proxy.index(i, 0))
                break
        assert w.trace_lock.status == TRACE_LOCKED
        assert 'worker.exe' in w.forensic_title.text()

        # Worker exits -> EXITED badge and cleared live gauges.
        w._completed('processes', {'rows': [bystander], 'sampled_at': 14.0}, '')
        assert w.forensic_badge.text() == 'EXITED'
        assert w.gauge_cpu.value_text == '—'

        # PID 420 gets reused -> PID REUSED badge, NEVER displaying impostor's 99% CPU!
        impostor = _row(420, 'impostor.exe', created=3000.0, native_created=30000, cpu=99.0, executable='C:\\Temp\\impostor.exe')
        w._completed('processes', {'rows': [impostor, bystander], 'sampled_at': 16.0}, '')
        assert w.forensic_badge.text() == 'PID REUSED'
        assert w.gauge_cpu.value_text == '—'
        assert 'worker.exe' in w.forensic_title.text()

        # Explicit unlock restores STANDBY tracking.
        w.trace_lock_button.click()
        assert w.trace_lock.status == TRACE_STANDBY
        assert w.trace_lock_button.text() == 'Lock trace'
    finally:
        w.close()
        w.deleteLater()
