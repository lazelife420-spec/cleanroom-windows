"""Read-only process inspection and explicitly requested, identity-checked termination."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time
from uuid import uuid4

import psutil


def normalized_executable(value):
    return os.path.normcase(os.path.abspath(value)) if value else ''


def counter_quality(value, previous, elapsed, *, has_baseline):
    """Explain a delta's absence using only facts known by its collector."""
    if value is None:
        return 'unavailable'
    if not has_baseline or previous is None:
        return 'baseline'
    if elapsed <= 0:
        return 'gap'
    return 'reset' if value < previous else 'ok'


@dataclass(frozen=True)
class ProcessIdentity:
    pid: int
    created: float
    executable: str

    @classmethod
    def from_row(cls, row):
        if not row.get('created') or not os.path.isabs(row.get('executable') or ''):
            raise ValueError('Windows did not provide a complete process identity. Refresh or inspect permissions.')
        return cls(int(row['pid']), float(row['created']), normalized_executable(row['executable']))


def check_identity(identity, provider=psutil):
    if not os.path.isabs(identity.executable):
        raise ValueError('An absolute executable path is required to verify this process identity.')
    process = provider.Process(identity.pid)
    if (process.create_time() != identity.created or
            normalized_executable(process.exe()) != identity.executable):
        raise ValueError('This PID now belongs to a different process. Refresh and review it again.')
    return process


def windows_critical_process(pid):
    """Read the OS critical-process flag; None means it could not be verified."""
    if os.name != 'nt':
        return None
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.IsProcessCritical.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
    kernel.IsProcessCritical.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        critical = wintypes.BOOL()
        return bool(critical.value) if kernel.IsProcessCritical(handle, ctypes.byref(critical)) else None
    finally:
        kernel.CloseHandle(handle)


IMMUNE_PROCESS_NAMES = frozenset({'csrss.exe', 'smss.exe', 'lsass.exe', 'services.exe', 'wininit.exe'})


def terminate_process(identity, *, provider=psutil, own_pid=None, critical_check=windows_critical_process):
    exe_name = os.path.basename(identity.executable or '').lower()
    if not exe_name.endswith('.exe') and exe_name:
        exe_name += '.exe'
    if (identity.pid <= 4 or
            identity.pid == (os.getpid() if own_pid is None else own_pid) or
            exe_name in IMMUNE_PROCESS_NAMES):
        raise ValueError('This essential or current Monitor process cannot be terminated here.')
    process = check_identity(identity, provider)
    critical = critical_check(identity.pid)
    if critical is not False:
        reason = 'Windows marks this process as critical.' if critical else 'Windows could not verify its critical-process status.'
        raise ValueError(reason + ' Termination is unavailable here.')
    check_identity(identity, provider)
    # psutil also protects terminate() against PID reuse after this revalidation.
    process.terminate()
    try:
        process.wait(timeout=3)
        return {'state': 'exited', 'pid': identity.pid, 'message': 'The selected process exited.'}
    except psutil.TimeoutExpired:
        return {'state': 'requested', 'pid': identity.pid,
                'message': 'Termination was requested; Windows has not yet confirmed exit.'}


def recorded_termination(identity, journal, *, provider=psutil, own_pid=None, critical_check=windows_critical_process):
    """A durable intent precedes the process action; post-action log errors stay explicit."""
    from filelock import FileLock
    path = Path(journal)
    path.parent.mkdir(parents=True, exist_ok=True)
    event = {'id': uuid4().hex, 'pid': identity.pid, 'created': identity.created,
             'executable': identity.executable}

    def append(state, **details):
        record = dict(event, state=state, at=datetime.now(timezone.utc).isoformat(), **details)
        with FileLock(str(path) + '.lock', timeout=5):
            with path.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(record) + '\n')
                stream.flush()
                os.fsync(stream.fileno())

    check_identity(identity, provider)
    append('requested')
    try:
        result = terminate_process(identity, provider=provider, own_pid=own_pid, critical_check=critical_check)
    except Exception as error:
        try:
            append('failed', error=str(error))
        except OSError:
            pass
        raise
    try:
        append(result['state'])
    except Exception:
        result['message'] += ' The process action completed, but its final activity record could not be saved.'
        result['record_warning'] = True
    return result


class ProcessSampler:
    """Delta counters owned by one sampling thread; process generations never mix."""

    def __init__(self, provider=psutil, clock=time.monotonic, limit=10_000):
        self.provider, self.clock, self.limit = provider, clock, limit
        self.baselines = {}

    def sample(self, cancel=None):
        cancel = cancel or threading.Event()
        now = self.clock()
        recorded_at_utc = datetime.now(timezone.utc).isoformat()
        rows, baselines = [], {}
        truncated = False
        attrs = ['pid', 'ppid', 'name', 'create_time', 'exe', 'username',
                 'memory_info', 'cpu_times', 'io_counters', 'status', 'num_threads']
        if os.name == 'nt':
            attrs.append('num_handles')
        logical = self.provider.cpu_count() or 1
        for process in self.provider.process_iter(attrs=attrs, ad_value=None):
            if cancel.is_set():
                break
            if len(rows) >= self.limit:
                truncated = True
                break
            try:
                info = process.info
                pid, created = int(info['pid']), info.get('create_time')
                key = (pid, created)
                cpu = info.get('cpu_times')
                cpu_total = cpu.user + cpu.system if cpu is not None else None
                io = info.get('io_counters')
                current = (now, cpu_total, io.read_bytes if io else None, io.write_bytes if io else None)
                previous = self.baselines.get(key) if created is not None else None
                elapsed = now - previous[0] if previous is not None else 0
                rate_quality = {field: counter_quality(current[index], previous[index] if previous else None,
                                elapsed, has_baseline=previous is not None)
                                for index, field in enumerate(('cpu_percent', 'read_bps', 'write_bps'), 1)}
                usage = read_rate = write_rate = None
                if previous is not None and now > previous[0]:
                    elapsed = now - previous[0]
                    if cpu_total is not None and previous[1] is not None and cpu_total >= previous[1]:
                        usage = min(100.0, (cpu_total - previous[1]) / elapsed / logical * 100)
                    if io is not None and previous[2] is not None and io.read_bytes >= previous[2]:
                        read_rate = (io.read_bytes - previous[2]) / elapsed
                    if io is not None and previous[3] is not None and io.write_bytes >= previous[3]:
                        write_rate = (io.write_bytes - previous[3]) / elapsed
                if created is not None:
                    baselines[key] = current
                memory = info.get('memory_info')
                rows.append({'pid': pid, 'ppid': info.get('ppid'), 'created': created,
                             'name': info.get('name') or 'Unavailable',
                             'executable': info.get('exe') or '', 'username': info.get('username') or 'Unavailable',
                             'status': str(info.get('status') or 'Unavailable'),
                             'cpu_percent': usage if pid else None, 'cpu_idle_percent': usage if pid == 0 else None,
                             'rss': memory.rss if memory else None,
                             'read_bps': read_rate, 'write_bps': write_rate,
                             'rate_quality': rate_quality,
                             'num_threads': info.get('num_threads'), 'num_handles': info.get('num_handles'),
                             'identity_available': bool(created and os.path.isabs(info.get('exe') or ''))})
            except (psutil.NoSuchProcess, psutil.AccessDenied, ProcessLookupError):
                continue
        self.baselines = baselines
        return {'rows': rows, 'sampled_at': now, 'recorded_at_utc': recorded_at_utc, 'truncated': truncated,
                'cancelled': cancel.is_set(), 'logical_cpus': logical}


def services(provider=psutil):
    iterator = getattr(provider, 'win_service_iter', None)
    if iterator is None:
        return {'rows': [], 'denied': 0, 'unavailable': 0, 'partial': True,
                'error': 'Windows service inspection is available on Windows only.'}
    rows, denied, unavailable, enumeration_error = [], 0, 0, ''
    try:
        for service in iterator():
            item, missing, access_denied = {}, [], False
            # as_dict() also requests description/extended configuration, which
            # can fail with QueryServiceConfig2W even when these fields work.
            for key in ('name', 'display_name', 'status', 'start_type', 'pid', 'binpath', 'username'):
                try:
                    item[key] = getattr(service, key)()
                except (psutil.AccessDenied, psutil.NoSuchProcess, OSError) as error:
                    item[key] = None
                    missing.append(key)
                    access_denied |= isinstance(error, psutil.AccessDenied)
            if missing:
                unavailable += 1
                denied += int(access_denied)
            if item['name']:
                item['unavailable_fields'] = missing
                rows.append(item)
    except (psutil.AccessDenied, psutil.NoSuchProcess, OSError) as error:
        enumeration_error = f'Service enumeration stopped: {error}'
    if not rows and not enumeration_error:
        enumeration_error = 'No accessible Windows service records were returned.'
    return {'rows': rows, 'denied': denied, 'unavailable': unavailable,
            'partial': bool(unavailable or enumeration_error), 'error': enumeration_error}


def process_details(identity, provider=psutil):
    process = check_identity(identity, provider)
    data = {'identity': identity, 'connections': [], 'open_files': [], 'unavailable': []}
    for label, operation in (('connections', lambda: process.net_connections(kind='inet')),
                             ('open_files', process.open_files)):
        try:
            values = operation()
            if label == 'connections':
                def address(value):
                    return f'{value.ip}:{value.port}' if value else ''
                data[label] = [{'local': address(row.laddr), 'remote': address(row.raddr),
                                'status': str(row.status)} for row in values]
            else:
                data[label] = [row.path for row in values]
        except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
            data['unavailable'].append(label)
    # Details gathered for a process that exited/reused its PID are discarded.
    check_identity(identity, provider)
    return data


def find_file_users(path, cancel, provider=psutil):
    """Accessible regular files only; Windows open_files is not a complete handle search."""
    target = normalized_executable(str(Path(path).resolve()))
    rows, denied, inspected = [], 0, 0
    for process in provider.process_iter(attrs=['pid', 'name', 'create_time', 'exe'], ad_value=None):
        if cancel.is_set():
            break
        try:
            inspected += 1
            for opened in process.open_files():
                if normalized_executable(opened.path) == target:
                    info = process.info
                    rows.append({'pid': info['pid'], 'name': info.get('name') or 'Unavailable',
                                 'created': info.get('create_time'), 'executable': info.get('exe') or '',
                                 'path': opened.path})
                    break
        except (psutil.AccessDenied, psutil.NoSuchProcess, OSError):
            denied += 1
    return {'rows': rows, 'inspected': inspected, 'unavailable': denied, 'cancelled': cancel.is_set(),
            'scope': 'Accessible regular-file handles only. An empty result does not prove the file is unlocked.'}
