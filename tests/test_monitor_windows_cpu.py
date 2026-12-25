"""Native CPU accounting, bounded output, parity and GIL isolation."""
import ctypes as c
import os
import threading
import time
from types import SimpleNamespace

import pytest

from foundry_monitor import windows_cpu as native


class FakeApi:
    def __init__(self):
        self.count = 2
        self.rows = [(20_000_000, 50_000_000, 30_000_000),
                     (10_000_000, 40_000_000, 20_000_000)]
        self.returned = None
        self.status = 0
        self.query_calls = 0
        self.frequency_calls = 0
        self.frequency_status = 0
        self.page_size, self.total_pages, self.available_pages = 4096, 100, 25

    def processor_count(self, groups):
        assert groups == 0xFFFF
        return self.count

    def query_times(self, kind, buffer, capacity, returned):
        assert kind == 8 and capacity == c.sizeof(buffer)
        self.query_calls += 1
        for target, values in zip(buffer, self.rows):
            target.IdleTime, target.KernelTime, target.UserTime = values
            # These ISR/DPC subfields are already included in kernel time.
            target.Reserved1[:] = [1_000_000, 2_000_000]
        returned._obj.value = (len(self.rows) * c.sizeof(native._ProcessorPerformance)
                               if self.returned is None else self.returned)
        return self.status

    def memory(self, target, size):
        value = target._obj
        assert size == value.cb == c.sizeof(native._PerformanceInformation)
        value.PageSize = self.page_size
        value.PhysicalTotal = self.total_pages
        value.PhysicalAvailable = self.available_pages
        return True

    def frequency(self, level, input_buffer, input_size, buffer, capacity):
        assert level == 11 and input_buffer is None and input_size == 0
        assert capacity == c.sizeof(buffer)
        self.frequency_calls += 1
        for index, value in enumerate(buffer):
            value.Number, value.MaxMhz, value.CurrentMhz = index, 4000, 3000 - index * 100
        return self.frequency_status


def test_native_structure_sizes_offsets_and_types_are_stable():
    assert c.sizeof(native._ProcessorPerformance) == 48
    assert native._ProcessorPerformance.UserTime.offset == 16
    assert native._ProcessorPerformance.Reserved2.offset == 40
    assert c.sizeof(native._ProcessorPower) == 24
    assert c.sizeof(native._PerformanceInformation) == (104 if c.sizeof(c.c_void_p) == 8 else 56)
    assert native._array_type(native._ProcessorPerformance, 2) is native._array_type(native._ProcessorPerformance, 2)


def test_cpu_accounting_includes_interrupts_once_and_sums_all_cores():
    provider = native.WindowsCpuProvider(api=FakeApi())
    rows = provider.cpu_times(percpu=True)
    assert [row._asdict() for row in rows] == [
        {'user': 3.0, 'system': 3.0, 'idle': 2.0},
        {'user': 2.0, 'system': 3.0, 'idle': 1.0}]
    assert provider.cpu_times()._asdict() == {'user': 5.0, 'system': 6.0, 'idle': 3.0}
    assert sum(provider.cpu_times()) == 14.0  # user + kernel; ISR/DPC not added again


def test_cpu_delta_consumed_by_metric_collector_has_correct_busy_fraction():
    from final_zero.telemetry import MetricCollector
    api = FakeApi()
    collector = MetricCollector(native.WindowsCpuProvider(api=api))
    assert collector._cpu_reading() is None
    # Delta: user=2s, kernel=8s (idle=6s), so 4/10 = 40% busy.
    api.rows[0] = (80_000_000, 130_000_000, 50_000_000)
    assert collector._cpu_reading() == 40.0


@pytest.mark.parametrize('length', [0, 1, 47, 49, 97, 0xFFFFFFFF])
def test_cpu_rejects_truncated_or_out_of_bounds_return_length(length):
    api = FakeApi()
    api.returned = length
    with pytest.raises(native.WindowsCounterError, match='buffer length'):
        native.WindowsCpuProvider(api=api).cpu_times()


@pytest.mark.parametrize('count', [0, 1025, 0xFFFFFFFF])
def test_processor_count_is_bounded_before_native_allocation(count):
    api = FakeApi()
    api.count = count
    with pytest.raises(native.WindowsCounterError, match='processor count'):
        native.WindowsCpuProvider(api=api).cpu_times()
    assert api.query_calls == 0


@pytest.mark.parametrize('row', [(-1, 5, 2), (1, -1, 2), (1, 5, -1), (6, 5, 2)])
def test_cpu_rejects_invalid_times_instead_of_inventing_utilization(row):
    api = FakeApi()
    api.rows[0] = row
    with pytest.raises(native.WindowsCounterError, match='timing counters'):
        native.WindowsCpuProvider(api=api).cpu_times()


def test_cpu_accepts_fewer_complete_records_after_processor_removal():
    api = FakeApi()
    api.rows = api.rows[:1]
    assert len(native.WindowsCpuProvider(api=api).cpu_times(percpu=True)) == 1


def test_cpu_retries_hot_add_with_native_returned_capacity():
    api = FakeApi()
    original = api.query_times
    def query(kind, buffer, capacity, returned):
        if api.query_calls == 0:
            api.query_calls += 1
            returned._obj.value = 3 * c.sizeof(native._ProcessorPerformance)
            api.rows.append((1_000_000, 3_000_000, 4_000_000))
            return 0xC0000004
        return original(kind, buffer, capacity, returned)
    api.query_times = query
    assert len(native.WindowsCpuProvider(api=api).cpu_times(percpu=True)) == 3
    assert api.query_calls == 2


def test_cpu_retry_count_and_native_failure_do_not_fall_back():
    api = FakeApi()
    api.status = 0xC0000004
    with pytest.raises(native.WindowsCounterError, match='changed too quickly'):
        native.WindowsCpuProvider(api=api).cpu_times()
    assert api.query_calls == 3
    api.status = -1073741822  # STATUS_NOT_IMPLEMENTED, signed NTSTATUS
    with pytest.raises(native.WindowsCounterError, match='0xC0000002'):
        native.WindowsCpuProvider(api=api).cpu_times()


def test_cpu_resize_cannot_exceed_record_limit():
    api = FakeApi()
    api.status, api.returned = 0xC0000023, 1025 * c.sizeof(native._ProcessorPerformance)
    with pytest.raises(native.WindowsCounterError, match='1024-processor limit'):
        native.WindowsCpuProvider(api=api).cpu_times()
    assert api.query_calls == 1


def test_memory_uses_available_pages_including_reclaimable_standby():
    value = native.WindowsCpuProvider(api=FakeApi()).virtual_memory()
    assert value._asdict() == {'total': 409600, 'available': 102400,
                              'percent': 75.0, 'used': 307200, 'free': 102400}


@pytest.mark.parametrize('page_size,total,available', [(0, 100, 25), (4096, 0, 0), (4096, 10, 11)])
def test_memory_invalid_values_raise(page_size, total, available):
    api = FakeApi()
    api.page_size, api.total_pages, api.available_pages = page_size, total, available
    with pytest.raises(native.WindowsCounterError, match='physical memory'):
        native.WindowsCpuProvider(api=api).virtual_memory()


def test_frequency_uses_read_only_information_level_and_first_processor_default():
    provider = native.WindowsCpuProvider(api=FakeApi())
    assert provider.cpu_freq()._asdict() == {'current': 3000., 'min': 0., 'max': 4000.}
    assert [value.current for value in provider.cpu_freq(percpu=True)] == [3000., 2900.]


def test_frequency_native_errors_and_retries_are_explicit_and_bounded():
    api = FakeApi()
    api.frequency_status = 0xC0000023
    with pytest.raises(native.WindowsCounterError, match='changed too quickly'):
        native.WindowsCpuProvider(api=api).cpu_freq()
    assert api.frequency_calls == 3
    api.frequency_status = 0xC0000022
    with pytest.raises(native.WindowsCounterError, match='0xC0000022'):
        native.WindowsCpuProvider(api=api).cpu_freq()


@pytest.mark.skipif(os.name != 'nt', reason='Read-only native Windows parity')
def test_native_cpu_memory_and_frequency_agree_with_psutil():
    import psutil
    provider = native.WindowsCpuProvider()
    started = time.perf_counter()
    before = psutil.cpu_times(percpu=True)
    actual = provider.cpu_times(percpu=True)
    after = psutil.cpu_times(percpu=True)
    assert len(actual) == len(before) == len(after)
    tolerance = time.perf_counter() - started + 0.1
    for left, value, right in zip(before, actual, after):
        for field in ('user', 'system', 'idle'):
            assert getattr(left, field) - tolerance <= getattr(value, field) <= getattr(right, field) + tolerance
    aggregate = provider.cpu_times()
    expected = [sum(getattr(row, field) for row in after) for field in aggregate._fields]
    for value, total in zip(aggregate, expected):
        assert abs(value - total) <= (time.perf_counter() - started + 0.1) * len(actual)
    memory_before = psutil.virtual_memory()
    memory = provider.virtual_memory()
    memory_after = psutil.virtual_memory()
    assert memory.total == memory_before.total == memory_after.total
    assert min(abs(memory.available - memory_before.available),
               abs(memory.available - memory_after.available)) < max(64 * 2**20, memory.total * 0.01)
    frequency = provider.cpu_freq()
    reference = psutil.cpu_freq()
    assert frequency.max == reference.max and frequency.min == reference.min
    assert abs(frequency.current - reference.current) <= max(200, frequency.max * 0.5)


@pytest.mark.skipif(os.name != 'nt', reason='Native WinDLL GIL regression')
def test_slow_native_query_keeps_qt_heartbeat_running():
    from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    api = native._native_api()
    for function in (api.processor_count, api.query_times, api.memory, api.frequency):
        assert not function._flags_ & c._FUNCFLAG_PYTHONAPI
    # Inject an actual native wait using the same production WinDLL loader.
    # A Python sleep would pass even if production native calls retained GIL.
    sleep = native._system_dll('kernel32.dll').Sleep
    sleep.argtypes, sleep.restype = [c.c_uint32], None
    times, beats, errors = {}, [], []
    def slow_query(*args):
        times['start'] = time.perf_counter()
        sleep(300)
        times['end'] = time.perf_counter()
        return api.query_times(*args)
    injected = SimpleNamespace(**vars(api))
    injected.query_times = slow_query
    provider = native.WindowsCpuProvider(api=injected)
    finished = threading.Event()
    def sample():
        try:
            provider.cpu_times()
        except Exception as error:
            errors.append(error)
        finally:
            finished.set()
    worker = threading.Thread(target=sample, daemon=True)
    loop = QEventLoop()
    beat, deadline = QTimer(), QTimer()
    beat.setInterval(10)
    def heartbeat():
        beats.append(time.perf_counter())
        if finished.is_set():
            loop.quit()
    beat.timeout.connect(heartbeat)
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)
    try:
        beat.start()
        deadline.start(2500)
        worker.start()
        loop.exec()
        worker.join(timeout=1)
        assert not worker.is_alive() and not errors
        assert times['end'] - times['start'] >= 0.25
        during = [value for value in beats if times['start'] < value < times['end']]
        assert len(during) >= 5
        assert max(right - left for left, right in zip(
            [times['start'], *during], [*during, times['end']])) < 0.15
    finally:
        beat.stop()
        deadline.stop()
        beat.deleteLater()
        deadline.deleteLater()
        loop.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert app is QApplication.instance()
