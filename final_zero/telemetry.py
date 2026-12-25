"""Read-only system counters, sampled independently of Final Zero operations.

The worker has no Qt objects. Its bounded mailbox lets the GUI consume the
latest reading without accumulating work while a modal window or cleanup is
busy. A stalled operating-system counter cannot block application shutdown.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import queue
import threading
import time

import psutil
from PySide6.QtCore import QObject, QTimer, Signal


@dataclass(frozen=True)
class MetricSnapshot:
    sampled_at: float
    cpu_percent: float | None = None
    ram_percent: float | None = None
    ram_used: int = 0
    ram_total: int = 0
    disk_read_bps: float | None = None
    disk_write_bps: float | None = None
    net_recv_bps: float | None = None
    net_sent_bps: float | None = None
    error: str = ''


def normalize_interval(interval_ms):
    """Keep monitoring within the supported 0.5–5 second refresh range."""
    try:
        return max(500, min(5000, int(interval_ms)))
    except (TypeError, ValueError, OverflowError):
        return 1000


class MetricCollector:
    """Counter deltas with explicit first-sample and unavailable states.

    Each collector is used by one worker only. CPU counters belong to this
    collector, rather than psutil's thread-local cpu_percent baseline, so
    worker scheduling and other callers cannot change the measurement.
    """

    def __init__(self, provider=psutil, clock=time.monotonic):
        self.provider = provider
        self.clock = clock
        self._cpu = None
        self._disk = None
        self._network = None

    @staticmethod
    def _cpu_values(times):
        fields = times._asdict()
        values = {key: float(value) for key, value in fields.items()}
        if not values or 'idle' not in values or any(
            not math.isfinite(value) or value < 0 for value in values.values()
        ):
            raise ValueError('CPU counters unavailable')
        return values

    def _cpu_reading(self):
        current = self._cpu_values(self.provider.cpu_times())
        previous, self._cpu = self._cpu, current
        if previous is None or previous.keys() != current.keys():
            return None
        deltas = {key: current[key] - previous[key] for key in current}
        if any(delta < 0 for delta in deltas.values()):
            return None
        # Linux includes guest time in user/nice; iowait is idle time there.
        total = sum(deltas.values()) - deltas.get('guest', 0) - deltas.get('guest_nice', 0)
        if total <= 0:
            return None
        busy = total - deltas['idle'] - deltas.get('iowait', 0)
        return round(max(0.0, min(100.0, busy * 100.0 / total)), 1)

    @staticmethod
    def _rates(current, previous):
        if previous is None:
            return None, None
        elapsed = current[0] - previous[0]
        delta = tuple(value - before for value, before in zip(current[1:], previous[1:]))
        if elapsed <= 0 or any(value < 0 for value in delta):
            return None, None
        return tuple(value / elapsed for value in delta)

    @staticmethod
    def _counter_pair(counters, first, second, now):
        if counters is None:
            raise ValueError('Counters unavailable')
        values = (int(getattr(counters, first)), int(getattr(counters, second)))
        if any(value < 0 for value in values):
            raise ValueError('Counters unavailable')
        return now, *values

    def sample(self):
        now = float(self.clock())
        unavailable = []
        cpu = ram = disk_read = disk_write = net_recv = net_sent = None
        ram_used = ram_total = 0
        try:
            cpu = self._cpu_reading()
        except Exception:
            self._cpu = None
            unavailable.append('CPU')
        try:
            memory = self.provider.virtual_memory()
            ram_total = int(memory.total)
            available = int(memory.available)
            if ram_total <= 0 or not 0 <= available <= ram_total:
                raise ValueError('Memory counters unavailable')
            # This agrees with psutil's utilization definition, including
            # reclaimable cache as available instead of occupied RAM.
            ram_used = ram_total - available
            ram = round(ram_used * 100.0 / ram_total, 1)
        except Exception:
            ram_used = ram_total = 0
            unavailable.append('RAM')
        try:
            current = self._counter_pair(
                self.provider.disk_io_counters(nowrap=False), 'read_bytes', 'write_bytes', now)
            disk_read, disk_write = self._rates(current, self._disk)
            self._disk = current
        except Exception:
            self._disk = None
            unavailable.append('Disk I/O')
        try:
            current = self._counter_pair(
                self.provider.net_io_counters(nowrap=False), 'bytes_recv', 'bytes_sent', now)
            net_recv, net_sent = self._rates(current, self._network)
            self._network = current
        except Exception:
            self._network = None
            unavailable.append('Network I/O')
        return MetricSnapshot(
            now, cpu, ram, ram_used, ram_total, disk_read, disk_write,
            net_recv, net_sent,
            ('Unavailable: ' + ', '.join(unavailable)) if unavailable else '',
        )


@dataclass
class _WorkerState:
    interval_ms: int
    mailbox: queue.Queue = field(default_factory=lambda: queue.Queue(maxsize=1))
    stopped: threading.Event = field(default_factory=threading.Event)
    wake: threading.Event = field(default_factory=threading.Event)


def _collect(state, collector_factory):
    """Never retain a QObject or call a Qt method from the daemon thread."""
    try:
        collector = collector_factory()
    except Exception:
        collector = None
    while not state.stopped.is_set():
        try:
            if collector is None:
                raise RuntimeError('Counters unavailable')
            snapshot = collector.sample()
        except Exception:
            snapshot = MetricSnapshot(time.monotonic(), error='System counters unavailable')
        if state.stopped.is_set():
            break
        try:
            state.mailbox.put_nowait(snapshot)
        except queue.Full:
            try:
                state.mailbox.get_nowait()
            except queue.Empty:
                pass
            state.mailbox.put_nowait(snapshot)
        state.wake.wait(state.interval_ms / 1000.0)
        state.wake.clear()


class TelemetrySampler(QObject):
    """Deliver fresh counters on the GUI thread without using TaskRunner.

    stop() waits at most 100 ms. If a counter call stalls, that daemon owns
    only plain Python data and exits when the call returns. A restart waits
    for it, keeping at most one operating-system query in flight.
    """

    snapshotReady = Signal(object)

    def __init__(self, parent=None, *, collector_factory=MetricCollector):
        super().__init__(parent)
        self._collector_factory = collector_factory
        self._active = False
        self._interval_ms = 1000
        self._thread = None
        self._state = None
        # The destruction callback captures plain worker state, never self.
        # It also covers parent-window teardown that bypasses explicit stop().
        lifetime_state = []
        self._lifetime_state = lifetime_state

        def release_worker():
            for state in lifetime_state:
                state.stopped.set()
                state.wake.set()

        self.destroyed.connect(release_worker)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._publish)

    @property
    def active(self):
        return self._active

    @property
    def interval_ms(self):
        return self._interval_ms

    def start(self, interval_ms=1000):
        self.set_interval(interval_ms)
        if self._active:
            return
        self._active = True
        self._launch()
        self.timer.start()

    def set_interval(self, interval_ms):
        self._interval_ms = normalize_interval(interval_ms)
        if self._state is not None and not self._state.stopped.is_set():
            self._state.interval_ms = self._interval_ms
            self._state.wake.set()

    def _launch(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._state = _WorkerState(self._interval_ms)
        self._lifetime_state[:] = [self._state]
        self._thread = threading.Thread(
            target=_collect, args=(self._state, self._collector_factory),
            name='Final Zero telemetry', daemon=True,
        )
        self._thread.start()

    def _publish(self):
        if not self._active:
            return
        if self._state is None or self._state.stopped.is_set():
            self._launch()
        if self._state is None or self._state.stopped.is_set():
            return
        try:
            snapshot = self._state.mailbox.get_nowait()
        except queue.Empty:
            return
        self.snapshotReady.emit(snapshot)

    def stop(self):
        self._active = False
        self.timer.stop()
        if self._state is not None:
            self._state.stopped.set()
            self._state.wake.set()
        if self._thread is not None:
            self._thread.join(timeout=0.1)
