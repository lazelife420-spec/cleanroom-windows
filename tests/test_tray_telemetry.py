"""Counter accuracy and bounded worker lifecycle for native tray monitoring."""
from collections import namedtuple
import os
import threading
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PySide6.QtCore import QCoreApplication, QEvent, QThread, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from final_zero.telemetry import (  # noqa: E402
    MetricCollector, MetricSnapshot, TelemetrySampler, normalize_interval,
)


CPU = namedtuple('CPU', 'user system idle')


class Counters:
    def __init__(self):
        self.cpu = CPU(100, 50, 850)
        self.memory = SimpleNamespace(total=1000, available=400)
        self.disk = SimpleNamespace(read_bytes=1000, write_bytes=2000)
        self.network = SimpleNamespace(bytes_recv=3000, bytes_sent=4000)
        self.failed = set()

    def _read(self, name):
        if name in self.failed:
            raise OSError('Do not expose private exception details')
        return getattr(self, name)

    def cpu_times(self):
        return self._read('cpu')

    def virtual_memory(self):
        return self._read('memory')

    def disk_io_counters(self, *, nowrap):
        assert nowrap is False
        return self._read('disk')

    def net_io_counters(self, *, nowrap):
        assert nowrap is False
        return self._read('network')


def test_counters_use_real_elapsed_time_and_first_sample_is_not_zero_load():
    provider = Counters()
    times = iter([10.0, 12.5])
    collector = MetricCollector(provider, lambda: next(times))
    initial = collector.sample()
    assert initial.cpu_percent is None
    assert initial.disk_read_bps is None and initial.net_recv_bps is None
    assert initial.ram_percent == 60 and initial.ram_used == 600
    assert initial.error == ''
    provider.cpu = CPU(110, 65, 925)
    provider.disk = SimpleNamespace(read_bytes=1500, write_bytes=3000)
    provider.network = SimpleNamespace(bytes_recv=8000, bytes_sent=5000)
    reading = collector.sample()
    assert reading.sampled_at == 12.5 and reading.cpu_percent == 25
    assert (reading.disk_read_bps, reading.disk_write_bps) == (200, 400)
    assert (reading.net_recv_bps, reading.net_sent_bps) == (2000, 400)


def test_reset_counters_are_unavailable_then_recover_from_new_baseline():
    provider = Counters()
    times = iter([10.0, 11.0, 13.0])
    collector = MetricCollector(provider, lambda: next(times))
    collector.sample()
    provider.cpu = CPU(1, 2, 3)
    provider.disk = SimpleNamespace(read_bytes=10, write_bytes=20)
    provider.network = SimpleNamespace(bytes_recv=30, bytes_sent=40)
    reset = collector.sample()
    assert reset.cpu_percent is None
    assert reset.disk_read_bps is None and reset.disk_write_bps is None
    assert reset.net_recv_bps is None and reset.net_sent_bps is None
    provider.cpu = CPU(2, 2, 6)
    provider.disk = SimpleNamespace(read_bytes=30, write_bytes=80)
    provider.network = SimpleNamespace(bytes_recv=70, bytes_sent=80)
    recovered = collector.sample()
    assert recovered.cpu_percent == 25
    assert (recovered.disk_read_bps, recovered.disk_write_bps) == (10, 30)
    assert (recovered.net_recv_bps, recovered.net_sent_bps) == (20, 20)


def test_missing_or_denied_metrics_are_independent_and_errors_are_generic():
    provider = Counters()
    provider.failed.update(('cpu', 'network'))
    provider.disk = None
    collector = MetricCollector(provider, lambda: 1.0)
    reading = collector.sample()
    assert reading.ram_percent == 60
    assert reading.cpu_percent is None and reading.disk_read_bps is None
    assert reading.net_sent_bps is None
    assert reading.error == 'Unavailable: CPU, Disk I/O, Network I/O'
    provider.failed = {'memory'}
    provider.disk = SimpleNamespace(read_bytes=10, write_bytes=20)
    reading = collector.sample()
    assert reading.cpu_percent is None, 'Recovered CPU needs a fresh baseline.'
    assert reading.ram_percent is None and reading.ram_used == reading.ram_total == 0
    assert reading.error == 'Unavailable: RAM'


def test_guest_and_io_wait_do_not_inflate_busy_cpu():
    fields = namedtuple('LinuxCPU', 'user nice system idle iowait guest guest_nice')
    provider = Counters()
    provider.cpu = fields(100, 10, 50, 800, 40, 20, 2)
    collector = MetricCollector(provider, lambda: 1)
    collector.sample()
    provider.cpu = fields(120, 10, 60, 850, 60, 25, 2)
    assert collector.sample().cpu_percent == 30


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def pump(app, condition, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError('Sampler condition did not complete')


def test_sampling_runs_off_gui_thread_and_delivers_on_gui_thread(app):
    sample_threads = []
    delivery_threads = []
    received = []

    class Collector:
        def sample(self):
            sample_threads.append(threading.get_ident())
            return MetricSnapshot(time.monotonic(), cpu_percent=42, ram_percent=60)

    sampler = TelemetrySampler(collector_factory=Collector)

    def delivered(value):
        delivery_threads.append(QThread.currentThread())
        received.append(value)

    sampler.snapshotReady.connect(delivered)
    sampler.start(500)
    try:
        pump(app, lambda: len(received) >= 2)
        assert all(ident != threading.get_ident() for ident in sample_threads)
        assert all(thread == app.thread() for thread in delivery_threads)
        assert sampler.active and received[-1].cpu_percent == 42
    finally:
        sampler.stop()
    assert not sampler.active and not sampler.timer.isActive()
    assert not sampler._thread.is_alive()
    before = len(received)
    app.processEvents()
    assert len(received) == before


def test_stalled_read_does_not_block_gui_shutdown_or_spawn_parallel_queries(app):
    entered = threading.Event()
    release = threading.Event()
    calls = []

    class Collector:
        def sample(self):
            calls.append(threading.get_ident())
            entered.set()
            release.wait(3)
            return MetricSnapshot(time.monotonic(), cpu_percent=12)

    sampler = TelemetrySampler(collector_factory=Collector)
    received = []
    sampler.snapshotReady.connect(received.append)
    sampler.start(500)
    try:
        pump(app, entered.is_set)
        ticked = []
        QTimer.singleShot(0, lambda: ticked.append(True))
        pump(app, lambda: bool(ticked))
        started = time.monotonic()
        sampler.stop()
        assert time.monotonic() - started < 0.5
        assert received == []
        sampler.start(500)
        for _ in range(5):
            sampler._publish()
        assert len(calls) == 1, 'A restart must wait for the stalled old query.'
        release.set()
        pump(app, lambda: bool(received))
        assert len(calls) >= 2
    finally:
        release.set()
        sampler.stop()


def test_slow_gui_keeps_only_latest_snapshot_and_interval_updates_are_bounded(app):
    count = []

    class Collector:
        def sample(self):
            count.append(True)
            return MetricSnapshot(time.monotonic(), cpu_percent=len(count))

    sampler = TelemetrySampler(collector_factory=Collector)
    sampler.start(-10)
    try:
        assert sampler.interval_ms == 500
        # Leave the GUI loop stopped while the worker samples repeatedly.
        time.sleep(1.1)
        assert len(count) >= 3
        assert sampler._state.mailbox.qsize() == 1
        received = []
        sampler.snapshotReady.connect(received.append)
        sampler._publish()
        assert received[-1].cpu_percent == len(count)
        sampler.set_interval(100000)
        assert sampler.interval_ms == sampler._state.interval_ms == 5000
    finally:
        sampler.stop()
    assert normalize_interval(None) == 1000
    assert normalize_interval(float('nan')) == 1000


def test_parent_teardown_signals_worker_without_retaining_a_qobject(app):
    entered = threading.Event()
    release = threading.Event()

    class Collector:
        def sample(self):
            entered.set()
            release.wait(3)
            return MetricSnapshot(time.monotonic())

    sampler = TelemetrySampler(collector_factory=Collector)
    sampler.start()
    pump(app, entered.is_set)
    state, thread = sampler._state, sampler._thread
    try:
        sampler.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert state.stopped.is_set()
        release.set()
        thread.join(timeout=1)
        assert not thread.is_alive()
    finally:
        release.set()
