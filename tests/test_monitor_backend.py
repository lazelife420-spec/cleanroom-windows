from pathlib import Path
import threading
from types import SimpleNamespace

import psutil
import pytest

from foundry_monitor.backend import (
    ProcessIdentity, ProcessSampler, check_identity, find_file_users,
    normalized_executable, process_details, recorded_termination, services, terminate_process,
)


def info(pid=120, created=100.0, cpu=3.0, read=100, executable='C:/Example/app.exe'):
    return {'pid': pid, 'ppid': 10, 'create_time': created, 'exe': executable,
            'name': 'Example', 'username': 'tester', 'status': 'running',
            'memory_info': SimpleNamespace(rss=1024),
            'cpu_times': SimpleNamespace(user=cpu, system=0),
            'io_counters': SimpleNamespace(read_bytes=read, write_bytes=read * 2)}


class FakeProcess:
    def __init__(self, data):
        self.info = data
        self.terminated = False
        self.files = []

    def create_time(self):
        return self.info['create_time']

    def exe(self):
        return self.info['exe']

    def terminate(self):
        self.terminated = True

    def wait(self, timeout):
        return 0

    def open_files(self):
        return [SimpleNamespace(path=path) for path in self.files]

    def net_connections(self, kind):
        raise psutil.AccessDenied(self.info['pid'])


class Provider:
    def __init__(self, *items):
        self.items = list(items)

    def cpu_count(self):
        return 2

    def process_iter(self, **kwargs):
        return iter(self.items)

    def Process(self, pid):
        return next(item for item in self.items if item.info['pid'] == pid)


def test_cpu_io_warmup_and_reused_pid_never_mix():
    process = FakeProcess(info())
    provider = Provider(process)
    times = iter([10, 12, 14, 16])
    sampler = ProcessSampler(provider, lambda: next(times))
    first = sampler.sample()['rows'][0]
    assert first['cpu_percent'] is None and first['read_bps'] is None
    process.info = info(cpu=4, read=300)
    second = sampler.sample()['rows'][0]
    assert second['cpu_percent'] == 25 and second['read_bps'] == 100
    assert second['write_bps'] == 200
    process.info = info(created=200, cpu=8, read=900)
    reused = sampler.sample()['rows'][0]
    assert reused['cpu_percent'] is None and reused['read_bps'] is None
    process.info = info(created=200, cpu=7, read=100)
    reset = sampler.sample()['rows'][0]
    assert reset['cpu_percent'] is None and reset['read_bps'] is None


def test_restricted_counters_and_inventory_bounds_are_explicit():
    process = FakeProcess(info(executable=''))
    process.info.update(cpu_times=None, io_counters=None, memory_info=None)
    sampler = ProcessSampler(Provider(process, FakeProcess(info(pid=121))), limit=1)
    result = sampler.sample()
    assert result['truncated'] and len(result['rows']) == 1
    row = result['rows'][0]
    assert row['rss'] is None and not row['identity_available']
    with pytest.raises(ValueError, match='complete process identity'):
        ProcessIdentity.from_row(row)
    cancel = threading.Event()
    cancel.set()
    assert sampler.sample(cancel)['cancelled']
    assert sampler.baselines == {}


@pytest.mark.parametrize('changed', ['created', 'executable'])
def test_termination_refuses_changed_identity(changed):
    process = FakeProcess(info())
    provider = Provider(process)
    identity = ProcessIdentity(120, 100, normalized_executable(process.exe()))
    if changed == 'created':
        process.info['create_time'] = 101
    else:
        process.info['exe'] = 'C:/Another/app.exe'
    with pytest.raises(ValueError, match='different process'):
        terminate_process(identity, provider=provider)
    assert not process.terminated


def test_termination_records_intent_and_result(tmp_path):
    process = FakeProcess(info())
    identity = ProcessIdentity(120, 100, normalized_executable(process.exe()))
    journal = tmp_path / 'actions.jsonl'
    result = recorded_termination(identity, journal, provider=Provider(process), critical_check=lambda pid: False)
    assert result['state'] == 'exited' and process.terminated
    import json
    rows = [json.loads(line) for line in journal.read_text().splitlines()]
    assert [row['state'] for row in rows] == ['requested', 'exited']
    assert rows[0]['id'] == rows[1]['id'] and rows[0]['created'] == 100


def test_no_termination_without_durable_intent(tmp_path, monkeypatch):
    process = FakeProcess(info())
    identity = ProcessIdentity(120, 100, normalized_executable(process.exe()))
    monkeypatch.setattr(Path, 'open', lambda *args, **kwargs: (_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError, match='disk full'):
        recorded_termination(identity, tmp_path / 'actions.jsonl', provider=Provider(process))
    assert not process.terminated


def test_identity_is_checked_again_after_durable_intent(tmp_path):
    process = FakeProcess(info())
    identity = ProcessIdentity(120, 100, normalized_executable(process.exe()))

    class ChangedProvider(Provider):
        calls = 0

        def Process(self, pid):
            self.calls += 1
            if self.calls == 2:
                process.info['create_time'] = 200
            return process

    with pytest.raises(ValueError, match='different process'):
        recorded_termination(identity, tmp_path / 'actions.jsonl', provider=ChangedProvider(process))
    assert not process.terminated


def test_protects_essential_and_own_process():
    for pid in (0, 4, 120):
        with pytest.raises(ValueError, match='cannot be terminated'):
            terminate_process(ProcessIdentity(pid, 100, 'ignored'), provider=Provider(), own_pid=120)


@pytest.mark.parametrize('exe_name', ['csrss.exe', 'smss.exe', 'lsass.exe', 'services.exe', 'wininit.exe', 'CSRSS.EXE', 'lsass'])
def test_protects_immune_system_processes(exe_name):
    proc = FakeProcess(info(pid=1012, executable=f'C:/Windows/System32/{exe_name}'))
    identity = ProcessIdentity(1012, 100, normalized_executable(proc.exe()))
    with pytest.raises(ValueError, match='cannot be terminated'):
        terminate_process(identity, provider=Provider(proc), own_pid=9999, critical_check=lambda pid: False)
    assert not proc.terminated


@pytest.mark.parametrize('critical', [True, None])
def test_critical_or_unverified_process_is_never_terminated(critical):
    process = FakeProcess(info())
    identity = ProcessIdentity(120, 100, normalized_executable(process.exe()))
    with pytest.raises(ValueError, match='Termination is unavailable'):
        terminate_process(identity, provider=Provider(process), critical_check=lambda pid: critical)
    assert not process.terminated


def test_virtual_executable_is_not_an_actionable_identity():
    row = ProcessSampler(Provider(FakeProcess(info(executable='Registry')))).sample()['rows'][0]
    assert not row['identity_available']
    with pytest.raises(ValueError, match='complete process identity'):
        ProcessIdentity.from_row(row)
    with pytest.raises(ValueError, match='absolute executable'):
        check_identity(ProcessIdentity(120, 100, 'Registry'), Provider())


def test_idle_capacity_does_not_sort_as_busy_cpu():
    process = FakeProcess(info(pid=0, executable='', cpu=10))
    times = iter([10, 12])
    sampler = ProcessSampler(Provider(process), lambda: next(times))
    sampler.sample()
    process.info['cpu_times'].user = 13
    row = sampler.sample()['rows'][0]
    assert row['cpu_percent'] is None and row['cpu_idle_percent'] == 75


def test_details_report_access_denied_and_exact_file_search(tmp_path):
    process = FakeProcess(info())
    target = str(tmp_path / 'held.txt')
    process.files = [target]
    provider = Provider(process)
    identity = ProcessIdentity(120, 100, normalized_executable(process.exe()))
    assert check_identity(identity, provider) is process
    detail = process_details(identity, provider)
    assert detail['unavailable'] == ['connections'] and detail['open_files'] == [target]
    found = find_file_users(target, threading.Event(), provider)
    assert len(found['rows']) == 1 and 'does not prove' in found['scope']
    assert not find_file_users(str(tmp_path / 'held.txt.bak'), threading.Event(), provider)['rows']


class FakeService:
    def __init__(self, name, failures=None):
        self.service_name = name
        self.failures = failures or {}

    def as_dict(self):
        raise OSError(2, 'QueryServiceConfig2W extended description unavailable')

    def __getattr__(self, key):
        values = {'name': self.service_name, 'display_name': self.service_name, 'status': 'running',
                  'start_type': 'automatic', 'pid': 123, 'binpath': 'C:/Service/app.exe', 'username': 'LocalSystem'}

        def read():
            if key in self.failures:
                raise self.failures[key]
            return values[key]
        return read


def test_services_do_not_query_unused_extended_configuration():
    provider = SimpleNamespace(win_service_iter=lambda: iter([FakeService('first'), FakeService('last')]))
    result = services(provider)
    assert [row['name'] for row in result['rows']] == ['first', 'last']
    assert not result['partial'] and not result['error']


def test_service_failures_preserve_other_records_and_mark_partial_fields():
    provider = SimpleNamespace(win_service_iter=lambda: iter([
        FakeService('first'), FakeService('transient', {'status': OSError(2, 'service disappeared')}),
        FakeService('restricted', {'binpath': psutil.AccessDenied()}),
        FakeService('gone', {'name': psutil.NoSuchProcess(123)}), FakeService('last')]))
    result = services(provider)
    assert [row['name'] for row in result['rows']] == ['first', 'transient', 'restricted', 'last']
    assert result['partial'] and result['unavailable'] == 3 and result['denied'] == 1
    assert result['rows'][1]['status'] is None and result['rows'][1]['unavailable_fields'] == ['status']


def test_empty_or_interrupted_service_inventory_is_not_reported_complete():
    empty = services(SimpleNamespace(win_service_iter=lambda: iter([])))
    assert not empty['rows'] and empty['partial'] and empty['error']

    def interrupted():
        yield FakeService('first')
        raise OSError(5, 'enumeration interrupted')

    result = services(SimpleNamespace(win_service_iter=interrupted))
    assert len(result['rows']) == 1 and result['partial'] and 'enumeration stopped' in result['error']
