"""Process instruments and reviewed actions; no memory, environment or argument reads.

Windows memory inspection uses VirtualQueryEx metadata only. Action plans hold
process generations, never just PIDs, and each mutation follows a durable intent.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from contextlib import ExitStack
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import threading
import time
from uuid import uuid4

import psutil

from foundry_monitor.backend import ProcessIdentity, check_identity, normalized_executable, windows_critical_process


PRIORITIES = {
    'Idle': getattr(psutil, 'IDLE_PRIORITY_CLASS', 0x40),
    'Below normal': getattr(psutil, 'BELOW_NORMAL_PRIORITY_CLASS', 0x4000),
    'Normal': getattr(psutil, 'NORMAL_PRIORITY_CLASS', 0x20),
    'Above normal': getattr(psutil, 'ABOVE_NORMAL_PRIORITY_CLASS', 0x8000),
    'High': getattr(psutil, 'HIGH_PRIORITY_CLASS', 0x80),
}
READ_ERRORS = (psutil.Error, OSError, AttributeError, NotImplementedError)


@dataclass(frozen=True)
class ProcessTreePlan:
    root: ProcessIdentity
    members: tuple[ProcessIdentity, ...]
    parents: tuple[tuple[int, int], ...]


def _identity(process):
    return ProcessIdentity(process.pid, process.create_time(), normalized_executable(process.exe()))


def protected_processes(provider=psutil, own_pid=None):
    """Protect Monitor and its ancestor chain, including the launching shell."""
    pid = os.getpid() if own_pid is None else own_pid
    result = {0, 1, 2, 3, 4, pid}
    try:
        result.update(process.pid for process in provider.Process(pid).parents())
    except (psutil.NoSuchProcess, ProcessLookupError):
        pass
    except (psutil.AccessDenied, OSError) as error:
        raise ValueError('Monitor could not verify its ancestor chain; process actions are unavailable.') from error
    return result


def _guard(identity, provider, critical_check, protected):
    if identity.pid in protected:
        raise ValueError('Monitor, its ancestors and essential processes cannot be changed here.')
    process = check_identity(identity, provider)
    critical = critical_check(identity.pid)
    if critical is not False:
        raise ValueError('Windows marks this process critical or could not verify its critical status. No change was made.')
    # Revalidation follows the critical query. psutil's mutation methods also
    # check PID reuse on the original Process object before acting.
    check_identity(identity, provider)
    return process


def prepare_process_tree(identity, *, provider=psutil, critical_check=windows_critical_process,
                         protected=None, limit=1024):
    protected = protected_processes(provider) if protected is None else set(protected)
    root = _guard(identity, provider, critical_check, protected)
    children = root.children(recursive=True)
    if len(children) + 1 > limit:
        raise ValueError(f'This process tree exceeds the review limit of {limit} processes.')
    members = [identity]
    parents = [(identity.pid, root.ppid())]
    for child in children:
        member = _identity(child)
        _guard(member, provider, critical_check, protected)
        members.append(member)
        parents.append((member.pid, child.ppid()))
    check_identity(identity, provider)
    if len({member.pid for member in members}) != len(members):
        raise ValueError('The process tree changed during review. Refresh and review again.')
    return ProcessTreePlan(identity, tuple(members), tuple(parents))


def _append_record(path, event, state, **details):
    from filelock import FileLock
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = dict(event, state=state, at=datetime.now(timezone.utc).isoformat(), **details)
    with FileLock(str(path) + '.lock', timeout=5):
        with path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(record) + '\n')
            stream.flush()
            os.fsync(stream.fileno())


def _ordered_tree(plan):
    parents = dict(plan.parents)
    def depth(member):
        current, visited = member.pid, set()
        while current in parents and current not in visited:
            visited.add(current)
            current = parents[current]
        return len(visited)
    return sorted(plan.members, key=depth, reverse=True)


def recorded_action(identity, action, value=None, journal=None, *, reviewed_tree=None,
                    provider=psutil, critical_check=windows_critical_process, protected=None):
    """Serialize controls on a generation across this profile's Monitor instances."""
    if journal is None:
        raise ValueError('An activity journal is required before a process action.')
    from filelock import FileLock, Timeout
    directory = Path(journal).parent
    directory.mkdir(parents=True, exist_ok=True)
    members = reviewed_tree.members if isinstance(reviewed_tree, ProcessTreePlan) else (identity,)
    try:
        with ExitStack() as stack:
            for member in sorted(set(members), key=lambda item: (item.pid, item.created)):
                lock = directory / f'process-action-{member.pid}-{round(member.created * 10_000_000)}.lock'
                stack.enter_context(FileLock(str(lock), timeout=0))
            return _perform_recorded_action(identity, action, value, journal, reviewed_tree=reviewed_tree,
                provider=provider, critical_check=critical_check, protected=protected)
    except Timeout as error:
        raise ValueError('Another reviewed action is already running for this process. Wait for its outcome.') from error


def _perform_recorded_action(identity, action, value=None, journal=None, *, reviewed_tree=None,
                             provider=psutil, critical_check=windows_critical_process, protected=None):
    """Perform only reviewed generations; successful actions survive log failure.

    Tree membership is rechecked before any mutation. New descendants never get
    silently included in an already-approved action.
    """
    if action not in ('priority', 'affinity', 'suspend', 'resume', 'terminate', 'terminate_tree'):
        raise ValueError('Unknown process action.')
    if journal is None:
        raise ValueError('An activity journal is required before a process action.')
    if action == 'priority' and value not in PRIORITIES:
        raise ValueError('Choose a supported priority; realtime priority is not offered.')
    if action == 'affinity':
        if not isinstance(value, (list, tuple)) or not value or any(type(cpu) is not int for cpu in value):
            raise ValueError('Choose at least one valid logical processor.')
        value = sorted(set(value))
        count = provider.cpu_count() or 1
        if value[0] < 0 or value[-1] >= count:
            raise ValueError('The selected CPU affinity is outside the available processor range.')
    protected = protected_processes(provider) if protected is None else set(protected)
    original = _guard(identity, provider, critical_check, protected)
    members = [identity]
    if action == 'terminate_tree':
        if not isinstance(reviewed_tree, ProcessTreePlan) or reviewed_tree.root != identity:
            raise ValueError('Review this exact process tree before terminating it.')
        current = prepare_process_tree(identity, provider=provider, critical_check=critical_check, protected=protected)
        if set(current.members) != set(reviewed_tree.members) or set(current.parents) != set(reviewed_tree.parents):
            raise ValueError('The process tree changed since review. No process was terminated; review it again.')
        members = _ordered_tree(reviewed_tree)
    for member in members:
        _guard(member, provider, critical_check, protected)
    previous_state = {'status': original.status()}
    if action == 'priority':
        previous_state['priority'] = int(original.nice())
    if action == 'affinity':
        previous_state['affinity'] = list(original.cpu_affinity())
    event = {'id': uuid4().hex, 'action': action, 'target': asdict(identity), 'value': value,
             'previous': previous_state,
             'reviewed_members': [asdict(member) for member in members]}
    _append_record(journal, event, 'requested')
    results = []
    deadline = time.monotonic() + 30
    for member in members:
        if len(members) > 1 and time.monotonic() >= deadline:
            break
        attempted = False
        try:
            process = _guard(member, provider, critical_check, protected)
            previous = None
            if action == 'priority':
                previous = int(process.nice())
                attempted = True
                process.nice(PRIORITIES[value])
                actual = int(process.nice())
                if actual != int(PRIORITIES[value]):
                    raise RuntimeError('Windows did not confirm the requested priority.')
                message = f'Priority changed to {value}.'
            elif action == 'affinity':
                previous = process.cpu_affinity()
                attempted = True
                process.cpu_affinity(value)
                actual = sorted(process.cpu_affinity())
                if actual != value:
                    raise RuntimeError('Windows did not confirm the requested affinity.')
                message = 'CPU affinity changed to ' + ', '.join(map(str, actual)) + '.'
            elif action in ('suspend', 'resume'):
                previous = process.status()
                if action == 'suspend' and previous == psutil.STATUS_STOPPED:
                    results.append({'pid': member.pid, 'state': 'completed', 'previous': previous,
                        'actual': previous, 'message': 'The process is already suspended; no additional suspend request was made.'})
                    continue
                attempted = True
                getattr(process, action)()
                deadline = time.monotonic() + 2
                actual = process.status()
                while time.monotonic() < deadline and ((actual == psutil.STATUS_STOPPED) != (action == 'suspend')):
                    time.sleep(0.025)
                    actual = process.status()
                expected = (actual == psutil.STATUS_STOPPED) if action == 'suspend' else (actual != psutil.STATUS_STOPPED)
                message = ('Process suspended.' if action == 'suspend' else 'Process resumed.') if expected else f'{action.capitalize()} requested; status is not yet confirmed.'
                if not expected:
                    results.append({'pid': member.pid, 'state': 'requested', 'message': message})
                    continue
            else:
                attempted = True
                process.terminate()
                try:
                    process.wait(timeout=3)
                    actual, message = 'exited', 'Process exited.'
                except psutil.TimeoutExpired:
                    results.append({'pid': member.pid, 'state': 'requested', 'message': 'Termination requested; exit is not yet confirmed.'})
                    continue
            results.append({'pid': member.pid, 'state': 'completed', 'message': message,
                            'previous': previous, 'actual': actual})
        except psutil.NoSuchProcess as error:
            if action in ('terminate', 'terminate_tree'):
                results.append({'pid': member.pid, 'state': 'completed', 'actual': 'already_exited',
                                'message': 'The reviewed process already exited; no replacement process was changed.'})
                continue
            results.append({'pid': member.pid, 'state': 'failed', 'message': str(error)})
            break
        except Exception as error:
            results.append({'pid': member.pid, 'state': 'unconfirmed' if attempted else 'failed',
                            'message': ('The Windows action was attempted, but its final state could not be confirmed: '
                                        if attempted else '') + str(error)})
            # An unexpected action failure stops later tree mutations. Do not
            # convert a changing tree into an unattended best-effort kill loop.
            break
    completed = sum(row['state'] == 'completed' for row in results)
    state = 'completed' if completed == len(members) else 'incomplete'
    result = {'state': state, 'results': results, 'completed': completed,
              'not_started': len(members) - len(results), 'action': action,
              'message': (results[0]['message'] if len(members) == 1 else
                          f'{completed} of {len(members)} reviewed processes exited. '
                          f'{len(members) - len(results)} not started. Newly created descendants were not included.')}
    try:
        _append_record(journal, event, state, results=results, not_started=result['not_started'])
    except Exception:
        result['record_warning'] = True
        result['message'] += ' The action ran, but the final activity record could not be saved.'
    return result


def _native_handle(identity, access):
    """Open and validate one process generation for metadata queries."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(access | 0x1000, False, identity.pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        kernel.GetProcessTimes.restype = wintypes.BOOL
        times = [wintypes.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(value) for value in times)):
            raise ctypes.WinError(ctypes.get_last_error())
        created = ((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime) / 10_000_000 - 11644473600
        length = wintypes.DWORD(32768)
        name = ctypes.create_unicode_buffer(length.value)
        kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
        if not kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(length)):
            raise ctypes.WinError(ctypes.get_last_error())
        if abs(created - identity.created) > 0.00001 or normalized_executable(name.value) != identity.executable:
            raise ValueError('This PID now belongs to a different process. Refresh and inspect again.')
    except Exception:
        kernel.CloseHandle(handle)
        raise
    return kernel, handle


@lru_cache(maxsize=1)
def _memory_information_type():
    """ctypes retains POINTER classes globally; reuse their structure types."""
    import ctypes
    from ctypes import wintypes
    class MemoryInformation(ctypes.Structure):
        _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                    ('AllocationProtect', wintypes.DWORD), ('PartitionId', wintypes.WORD),
                    ('RegionSize', ctypes.c_size_t), ('State', wintypes.DWORD),
                    ('Protect', wintypes.DWORD), ('Type', wintypes.DWORD)]
    return MemoryInformation


@lru_cache(maxsize=1)
def _module_information_type():
    import ctypes
    from ctypes import wintypes
    class ModuleInformation(ctypes.Structure):
        _fields_ = [('base', ctypes.c_void_p), ('size', wintypes.DWORD), ('entry', ctypes.c_void_p)]
    return ModuleInformation


def memory_regions(identity, cancel=None, limit=65536):
    """Return address, size and protection metadata; never read process bytes."""
    if os.name != 'nt':
        raise OSError('Windows virtual-memory inspection is unavailable on this platform.')
    import ctypes
    from ctypes import wintypes
    MemoryInformation = _memory_information_type()
    cancel = cancel or threading.Event()
    kernel, handle = _native_handle(identity, 0x400)
    kernel.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(MemoryInformation), ctypes.c_size_t]
    kernel.VirtualQueryEx.restype = ctypes.c_size_t
    rows, address = [], 0
    states = {0x1000: 'Committed', 0x2000: 'Reserved', 0x10000: 'Free'}
    types = {0x20000: 'Private', 0x40000: 'Mapped', 0x1000000: 'Image', 0: ''}
    protections = {1: 'No access', 2: 'Read', 4: 'Read/write', 8: 'Write-copy', 16: 'Execute',
                   32: 'Execute/read', 64: 'Execute/read/write', 128: 'Execute/write-copy', 0: ''}
    try:
        while len(rows) < limit and not cancel.is_set():
            info = MemoryInformation()
            if not kernel.VirtualQueryEx(handle, address, ctypes.byref(info), ctypes.sizeof(info)):
                error = ctypes.get_last_error()
                if error != 87:
                    raise ctypes.WinError(error)
                break
            base, length = info.BaseAddress or 0, int(info.RegionSize)
            if not length or base + length <= address:
                raise OSError('Windows returned a non-advancing memory region.')
            protection = protections.get(info.Protect & 0xff, hex(info.Protect))
            if info.Protect & 0x100:
                protection += ' + guard'
            rows.append({'address': f'0x{base:016X}', 'bytes': length,
                         'state': states.get(info.State, hex(info.State)),
                         'type': types.get(info.Type, hex(info.Type)), 'protection': protection})
            address = base + length
    finally:
        kernel.CloseHandle(handle)
    check_identity(identity)
    return {'rows': rows, 'partial': cancel.is_set() or len(rows) >= limit}


def loaded_modules(identity, cancel=None, limit=4096):
    """Windows loader modules, not every mapped data file or kernel handle."""
    if os.name != 'nt':
        raise OSError('Windows module inspection is unavailable on this platform.')
    import ctypes
    from ctypes import wintypes
    psapi = ctypes.WinDLL('psapi', use_last_error=True)
    psapi.EnumProcessModulesEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
    psapi.EnumProcessModulesEx.restype = wintypes.BOOL
    psapi.GetModuleFileNameExW.argtypes = [wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    psapi.GetModuleFileNameExW.restype = wintypes.DWORD
    ModuleInformation = _module_information_type()
    psapi.GetModuleInformation.argtypes = [wintypes.HANDLE, wintypes.HMODULE, ctypes.POINTER(ModuleInformation), wintypes.DWORD]
    psapi.GetModuleInformation.restype = wintypes.BOOL
    cancel = cancel or threading.Event()
    rows, partial = [], False
    kernel, handle = _native_handle(identity, 0x410)
    try:
        modules = (wintypes.HMODULE * limit)()
        needed = wintypes.DWORD()
        if not psapi.EnumProcessModulesEx(handle, modules, ctypes.sizeof(modules), ctypes.byref(needed), 3):
            raise ctypes.WinError(ctypes.get_last_error())
        count = needed.value // ctypes.sizeof(wintypes.HMODULE)
        partial = count > limit
        for module in modules[:min(count, limit)]:
            if cancel.is_set():
                partial = True
                break
            path = ctypes.create_unicode_buffer(32768)
            info = ModuleInformation()
            if not psapi.GetModuleFileNameExW(handle, module, path, len(path)):
                partial = True
                continue
            available = psapi.GetModuleInformation(handle, module, ctypes.byref(info), ctypes.sizeof(info))
            rows.append({'name': Path(path.value).name, 'path': path.value,
                         'address': f'0x{int(info.base or module):016X}',
                         'bytes': int(info.size) if available else None})
    finally:
        kernel.CloseHandle(handle)
    check_identity(identity)
    return {'rows': rows, 'partial': partial}


def process_windows(identity, limit=5000):
    if os.name != 'nt':
        raise OSError('Window inspection is available on Windows only.')
    import win32gui
    import win32process
    rows, partial = [], False
    def collect(hwnd, child=False):
        nonlocal partial
        if len(rows) >= limit:
            partial = True
            return
        try:
            thread, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid == identity.pid:
                rows.append({'handle': f'0x{hwnd:X}', 'parent': f'0x{win32gui.GetParent(hwnd):X}',
                             'thread': thread, 'class': win32gui.GetClassName(hwnd),
                             # Child-control text may contain user input; only
                             # top-level window captions are inspected here.
                             'title': '' if child else win32gui.GetWindowText(hwnd),
                             'visible': win32gui.IsWindowVisible(hwnd),
                             'rectangle': str(win32gui.GetWindowRect(hwnd))})
                if not child:
                    win32gui.EnumChildWindows(hwnd, lambda window, _: collect(window, True), None)
        except Exception:
            partial = True
    win32gui.EnumWindows(lambda hwnd, _: collect(hwnd), None)
    check_identity(identity)
    return {'rows': rows, 'partial': partial}


def inspect_process(identity, cancel=None, *, provider=psutil, extended=True):
    process = check_identity(identity, provider)
    result = {'identity': identity, 'sampled_at': time.monotonic(), 'summary': {},
              'threads': [], 'modules': [], 'memory': [], 'windows': [], 'files': [],
              'connections': [], 'unavailable': [], 'partial': []}
    for label, operation in (('name', process.name), ('status', process.status), ('username', process.username),
                             ('parent_pid', process.ppid), ('priority', process.nice),
                             ('cpu_affinity', process.cpu_affinity), ('threads', process.num_threads),
                             ('handles', getattr(process, 'num_handles', lambda: None)),
                             ('memory', process.memory_info), ('cpu_times', process.cpu_times)):
        try:
            value = operation()
            result['summary'][label] = value._asdict() if hasattr(value, '_asdict') else value
        except READ_ERRORS:
            result['unavailable'].append(label)
    if extended:
        operations = [('threads', lambda: [thread._asdict() for thread in process.threads()]),
                      ('files', lambda: [{'path': row.path} for row in process.open_files()]),
                      ('connections', lambda: [{'family': str(row.family), 'type': str(row.type),
                          'local': str(row.laddr), 'remote': str(row.raddr), 'state': row.status}
                          for row in process.net_connections(kind='inet')])]
        for label, operation in operations:
            if cancel and cancel.is_set():
                result['partial'].append('Cancelled detail refresh')
                break
            try:
                result[label] = operation()
            except READ_ERRORS:
                result['unavailable'].append(label)
        if provider is psutil:
            for label, operation in (('modules', lambda: loaded_modules(identity, cancel)),
                                     ('memory', lambda: memory_regions(identity, cancel)),
                                     ('windows', lambda: process_windows(identity))):
                if cancel and cancel.is_set():
                    result['partial'].append('Cancelled detail refresh')
                    break
                try:
                    found = operation()
                    result[label] = found['rows']
                    if found['partial']:
                        result['partial'].append(label)
                except READ_ERRORS as error:
                    result['unavailable'].append(f'{label}: {error}')
        result['partial'].append('Regular-file handles are a partial Windows view, not a complete kernel-handle enumeration.')
    check_identity(identity, provider)
    return result


@lru_cache(maxsize=1)
def _trust_types():
    import ctypes
    from ctypes import wintypes
    class GUID(ctypes.Structure):
        _fields_ = [('a', wintypes.DWORD), ('b', wintypes.WORD), ('c', wintypes.WORD), ('d', ctypes.c_ubyte * 8)]
    class FileInfo(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('path', wintypes.LPCWSTR), ('handle', wintypes.HANDLE), ('subject', ctypes.c_void_p)]
    class TrustData(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('policy', ctypes.c_void_p), ('sip', ctypes.c_void_p),
                    ('ui', wintypes.DWORD), ('revocation', wintypes.DWORD), ('choice', wintypes.DWORD),
                    ('file', ctypes.POINTER(FileInfo)), ('action', wintypes.DWORD), ('state', wintypes.HANDLE),
                    ('url', wintypes.LPCWSTR), ('flags', wintypes.DWORD), ('context', wintypes.DWORD),
                    ('settings', ctypes.c_void_p)]
    return GUID, FileInfo, TrustData


def _authenticode(path, file_handle):
    """Cache-only Windows trust verification on the same held file being hashed."""
    if os.name != 'nt':
        return {'state': 'Unavailable', 'detail': 'Windows trust verification requires Windows.'}
    import ctypes
    from ctypes import wintypes
    GUID, FileInfo, TrustData = _trust_types()
    action = GUID(0x00AAC56B, 0xCD44, 0x11D0, (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE))
    file = FileInfo(ctypes.sizeof(FileInfo), str(path), file_handle, None)
    data = TrustData()
    data.size, data.ui, data.choice, data.file = ctypes.sizeof(TrustData), 2, 1, ctypes.pointer(file)
    data.action, data.flags = 1, 0x1000 | 0x10  # verify, cache-only / no online revocation
    trust = ctypes.WinDLL('wintrust')
    trust.WinVerifyTrust.argtypes = [wintypes.HWND, ctypes.POINTER(GUID), ctypes.POINTER(TrustData)]
    trust.WinVerifyTrust.restype = wintypes.LONG
    try:
        code = trust.WinVerifyTrust(None, ctypes.byref(action), ctypes.byref(data)) & 0xffffffff
    finally:
        data.action = 2
        trust.WinVerifyTrust(None, ctypes.byref(action), ctypes.byref(data))
    state = 'Valid (local cached trust)' if code == 0 else ('Unsigned' if code == 0x800B0100 else 'Not verified')
    return {'state': state, 'status_code': f'0x{code:08X}',
            'detail': 'No online revocation or reputation request was made. This is not a malware verdict.'}


def executable_evidence(identity, cancel=None, *, provider=psutil):
    check_identity(identity, provider)
    path = Path(identity.executable)
    result = {'path': str(path), 'sha256': '', 'version': {}, 'signature': {}}
    with path.open('rb') as stream:
        before = os.fstat(stream.fileno())
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            if cancel and cancel.is_set():
                raise ValueError('Executable verification cancelled.')
            digest.update(block)
        result['sha256'] = digest.hexdigest()
        if os.name == 'nt':
            import msvcrt
            result['signature'] = _authenticode(path, msvcrt.get_osfhandle(stream.fileno()))
            try:
                import win32api
                values = win32api.GetFileVersionInfo(str(path), '\\')
                version = values['FileVersionMS'], values['FileVersionLS']
                result['version']['file_version'] = '.'.join(str(value) for part in version for value in (part >> 16, part & 0xffff))
                translations = win32api.GetFileVersionInfo(str(path), '\\VarFileInfo\\Translation')
                if translations:
                    language, codepage = translations[0]
                    prefix = f'\\StringFileInfo\\{language:04x}{codepage:04x}\\'
                    for key in ('CompanyName', 'ProductName', 'FileDescription', 'OriginalFilename'):
                        try:
                            result['version'][key] = win32api.GetFileVersionInfo(str(path), prefix + key)
                        except Exception:
                            pass
            except Exception as error:
                result['version']['unavailable'] = str(error)
        else:
            result['signature'] = {'state': 'Unavailable', 'detail': 'Requires Windows.'}
        after = os.fstat(stream.fileno())
        current = path.stat()
        def fingerprint(stat):
            return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns
        if fingerprint(before) != fingerprint(after) or fingerprint(after) != fingerprint(current):
            raise ValueError('The executable changed during verification. Discard this result and refresh.')
    check_identity(identity, provider)
    result['bytes'] = before.st_size
    return result
