"""Self-accounting must not perturb the GUI being measured."""
import ctypes as c
from dataclasses import FrozenInstanceError
import os
import threading
import time
from types import SimpleNamespace

import pytest

from foundry_monitor import runtime_resources as native


def wait_for(predicate, timeout=2):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.005)
    pytest.fail('Worker did not publish within the test deadline.')


class FakeApi:
    def __init__(self):
        self.threads = []

    def current(self):
        return -1

    def check_self(self, handle):
        assert handle.value == c.c_void_p(-1).value
        self.threads.append(threading.current_thread().name)

    def times(self, handle, created, exited, kernel, user):
        self.check_self(handle)
        kernel._obj.value, user._obj.value = 20_000_000, 30_000_000
        return True

    def memory(self, handle, value, size):
        self.check_self(handle)
        assert size == value._obj.cb == c.sizeof(native._ProcessMemory)
        value._obj.WorkingSetSize = 10 * 2**20
        return True

    def handles(self, handle, value):
        self.check_self(handle)
        value._obj.value = 100
        return True

    def uptime(self):
        return 305000


def test_self_native_layout_conversion_timestamps_and_immutable_sample():
    assert c.sizeof(native._ProcessMemory) == (80 if c.sizeof(c.c_void_p) == 8 else 44)
    sample = native.NativeSelfReader(api=FakeApi()).sample()
    assert sample.cpu_seconds == 5.0 and sample.rss == 10 * 2**20 and sample.handles == 100
    assert sample.started_at <= sample.observed_at <= sample.completed_at
    assert sample.uptime_ms == 305000
    assert [name for name, _, _ in sample.reads] == [
        'GetProcessTimes', 'GetProcessMemoryInfo', 'GetProcessHandleCount']
    with pytest.raises(FrozenInstanceError):
        sample.rss = 0


def test_resource_reads_run_only_in_owned_worker_and_publish_latest():
    api = FakeApi()
    sampler = native.ResourceSampler(reader_factory=lambda: native.NativeSelfReader(api=api))
    try:
        generation = sampler.request()
        wait_for(lambda: sampler.latest() is not None and sampler.latest().generation >= generation)
        assert set(api.threads) == {'Foundry QA resources'}
        assert sampler.latest().cpu_seconds == 5.0
    finally:
        assert sampler.stop()
    assert not sampler.diagnostics()['worker_alive']


def test_fresh_boundary_cannot_use_in_flight_sample_started_before_request():
    started, release = threading.Event(), threading.Event()
    calls = []
    class Reader:
        def sample(self):
            calls.append(len(calls)+1)
            if len(calls) == 1:
                started.set()
                assert release.wait(2)
            now = time.monotonic()
            return native.ResourceSample(0, now, float(len(calls)), 100, 10, now, now)
    sampler = native.ResourceSampler(reader_factory=Reader, interval=0.5)
    try:
        assert started.wait(1)
        boundary = sampler.request()
        assert sampler.latest() is None
        release.set()
        wait_for(lambda: sampler.latest() is not None and sampler.latest().generation >= boundary)
        assert sampler.latest().cpu_seconds >= 2
    finally:
        release.set()
        assert sampler.stop()


def test_stop_is_bounded_reports_unreturned_read_and_can_finish_after_return():
    entered, release = threading.Event(), threading.Event()
    class Reader:
        def sample(self):
            entered.set()
            release.wait(2)
            now = time.monotonic()
            return native.ResourceSample(0, now, 1, 100, 10, now, now)
    sampler = native.ResourceSampler(reader_factory=Reader)
    try:
        assert entered.wait(1)
        before = time.monotonic()
        assert not sampler.stop(timeout=0.01)
        assert time.monotonic()-before < 0.25
    finally:
        release.set()
        assert sampler.stop()
    # A read completing after stop cannot be published as successful evidence.
    assert sampler.latest() is None


def test_failed_native_reader_is_explicit_and_stops_instead_of_returning_zero():
    class Reader:
        last_reads = (('GetProcessMemoryInfo', 42.0, 50.0),)
        def sample(self):
            raise OSError('fixture unavailable')
    sampler = native.ResourceSampler(reader_factory=Reader)
    try:
        wait_for(lambda: bool(sampler.diagnostics()['errors']))
        assert sampler.latest() is None
        error = sampler.diagnostics()['errors'][0]
        assert 'fixture unavailable' in error['error']
        assert error['native_reads'] == [('GetProcessMemoryInfo', 42.0, 50.0)]
    finally:
        assert sampler.stop()


@pytest.mark.skipif(os.name != 'nt', reason='Read-only native self-accounting')
def test_native_self_resources_match_psutil_and_report_real_uptime():
    import psutil
    api = native._self_api()
    for function in (api.times, api.memory, api.handles, api.uptime, api.current):
        assert not function._flags_ & c._FUNCFLAG_PYTHONAPI
    process = psutil.Process()
    before = process.cpu_times()
    handles_before = process.num_handles()
    sample = native.NativeSelfReader().sample()
    after = process.cpu_times()
    assert before.user+before.system <= sample.cpu_seconds+0.02
    assert sample.cpu_seconds <= after.user+after.system+0.02
    assert abs(sample.rss-process.memory_info().rss) < 16 * 2**20
    assert abs(sample.handles-handles_before) <= 2
    assert 0 <= api.uptime()-sample.uptime_ms < 1000


@pytest.mark.skipif(os.name != 'nt', reason='Native read delay/GIL regression')
def test_delayed_native_resource_read_does_not_block_publication_lock_or_heartbeat():
    api = native._self_api()
    sleep = c.WinDLL('kernel32.dll', winmode=0x800).Sleep
    sleep.argtypes, sleep.restype = [c.c_uint32], None
    entered, done = threading.Event(), threading.Event()
    def memory(*args):
        entered.set()
        sleep(300)
        done.set()
        return api.memory(*args)
    injected = SimpleNamespace(**vars(api))
    injected.memory = memory
    heartbeat = native.BackgroundHeartbeat()
    sampler = native.ResourceSampler(reader_factory=lambda: native.NativeSelfReader(api=injected))
    try:
        assert entered.wait(1)
        before = time.monotonic()
        sampler.latest()
        sampler.request()
        sampler.diagnostics()
        assert time.monotonic()-before < 0.15
        assert not done.is_set()
        wait_for(lambda: sampler.latest() is not None)
        measured = sampler.diagnostics()['slow_native_reads']
        assert measured and measured[0]['api'] == 'GetProcessMemoryInfo'
        assert measured[0]['milliseconds'] >= 250
        assert measured[0]['sample_cpu_uptime_ms'] > 0
        beat = heartbeat.diagnostics()['phases']['construction']
        assert beat['beats'] >= 5 and beat['maximum_gap_ms'] < 150
    finally:
        assert sampler.stop()
        assert heartbeat.stop()


def test_runtime_gui_no_longer_calls_psutil_process_resource_queries():
    from foundry_monitor import runtime_gate
    import inspect
    source = inspect.getsource(runtime_gate.main)
    assert 'psutil.Process(' not in source
    assert '.memory_info(' not in source and '.num_handles(' not in source
