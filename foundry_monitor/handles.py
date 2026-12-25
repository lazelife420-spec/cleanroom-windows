"""Windows object-handle metadata, queried in an owned, time-bounded helper.

No source handle is closed, no object contents are read, and kernel object
addresses are used only inside the helper to reject handle reuse. Potentially
blocking object-name calls never execute inside the desktop process.
"""
from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from uuid import uuid4

import psutil

from foundry_monitor.backend import ProcessIdentity, check_identity, normalized_executable

MAX_TABLE_BYTES = 64 * 1024 * 1024
MAX_TABLE_ROWS = 1_000_000
MAX_ROWS = 12_000
MAX_REPORT_BYTES = 32 * 1024 * 1024
HEADER = struct.Struct('<QQ')
ENTRY = struct.Struct('<QQQIHHII')
SCOPE = ('Windows object-handle metadata only. Names can be denied, unnamed or unavailable. '
         'Pipe names are omitted to avoid blocking queries. No handle is closed in its source process.')


@lru_cache(maxsize=1)
def _job_type():
    import ctypes
    from ctypes import wintypes
    class Basic(ctypes.Structure):
        _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64), ('flags', wintypes.DWORD),
            ('minimum_ws', ctypes.c_size_t), ('maximum_ws', ctypes.c_size_t), ('active', wintypes.DWORD),
            ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD), ('scheduling', wintypes.DWORD)]
    class IO(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in ('read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes')]
    class Limits(ctypes.Structure):
        _fields_ = [('basic', Basic), ('io', IO), ('process_memory', ctypes.c_size_t),
            ('job_memory', ctypes.c_size_t), ('peak_process_memory', ctypes.c_size_t), ('peak_job_memory', ctypes.c_size_t)]
    return Limits


class _OwnedJob:
    """Kill-on-close custody is established before the helper executes Python."""
    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        self.kernel.CreateJobObjectW.restype = wintypes.HANDLE
        self.kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        self.kernel.SetInformationJobObject.restype = wintypes.BOOL
        self.kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        self.kernel.AssignProcessToJobObject.restype = wintypes.BOOL
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.handle = self.kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = _job_type()()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            raise error

    def start(self, process):
        import ctypes
        from ctypes import wintypes
        if not self.kernel.AssignProcessToJobObject(self.handle, int(process._handle)):
            raise ctypes.WinError(ctypes.get_last_error())
        nt = ctypes.WinDLL('ntdll', use_last_error=True)
        nt.NtResumeProcess.argtypes = [wintypes.HANDLE]
        nt.NtResumeProcess.restype = wintypes.LONG
        status = nt.NtResumeProcess(int(process._handle)) & 0xFFFFFFFF
        if status:
            raise OSError(f'Handle helper could not resume (NTSTATUS 0x{status:08X}).')

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def parse_table(data, *, pids=None):
    """Validate the x64 SYSTEM_HANDLE_INFORMATION_EX buffer before indexing."""
    view = memoryview(data).cast('B')
    if len(view) < HEADER.size or len(view) > MAX_TABLE_BYTES:
        raise ValueError('Windows handle table size is outside the supported bounds.')
    count, _ = HEADER.unpack_from(view)
    if count > MAX_TABLE_ROWS or count > (len(view) - HEADER.size) // ENTRY.size:
        raise ValueError('Windows returned an invalid handle-table count.')
    rows = []
    for index in range(count):
        obj, pid, handle, access, _, kind, attributes, _ = ENTRY.unpack_from(view, HEADER.size + index * ENTRY.size)
        if pid > 0xFFFFFFFF or not kind:
            raise ValueError('Windows returned an unsupported handle-table layout.')
        if pids is None or pid in pids:
            rows.append({'pid': pid, 'handle_value': handle, 'access_value': access,
                         'type_index': kind, 'attributes_value': attributes, '_object': obj})
    return rows, count


@lru_cache(maxsize=1)
def _apis():
    if sys.platform != 'win32':
        raise OSError('Object-handle inspection requires Windows.')
    import ctypes
    from ctypes import wintypes
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        raise OSError('Object-handle inspection requires a 64-bit process.')
    nt = ctypes.WinDLL('ntdll', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    nt.NtQuerySystemInformation.argtypes = [wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
    nt.NtQuerySystemInformation.restype = wintypes.LONG
    nt.NtQueryObject.argtypes = [wintypes.HANDLE, wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
    nt.NtQueryObject.restype = wintypes.LONG
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.DuplicateHandle.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE,
                                      ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.DuplicateHandle.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.GetFileType.argtypes = [wintypes.HANDLE]
    kernel.GetFileType.restype = wintypes.DWORD
    kernel.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    kernel.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    return nt, kernel


def native_table(*, pids=None):
    import ctypes
    from ctypes import wintypes
    nt, _ = _apis()
    size = 1024 * 1024
    for _ in range(8):
        if size > MAX_TABLE_BYTES:
            raise OSError('Windows handle table exceeded the 64 MiB limit.')
        buffer = ctypes.create_string_buffer(size)
        needed = wintypes.ULONG()
        status = nt.NtQuerySystemInformation(64, buffer, size, ctypes.byref(needed)) & 0xFFFFFFFF
        if status == 0:
            used = needed.value or size
            if used > size:
                raise ValueError('Windows handle table exceeded its supplied buffer.')
            return parse_table(memoryview(buffer).cast('B')[:used], pids=pids)
        if status != 0xC0000004:
            raise OSError(f'Windows handle table unavailable (NTSTATUS 0x{status:08X}).')
        size = max(size * 2, needed.value + 65536)
    raise OSError('Windows handle table changed too quickly to capture.')


def _string_from_buffer(buffer, used):
    import ctypes
    raw = memoryview(buffer).cast('B')
    if used < 16 or used > len(raw):
        raise ValueError('Invalid Windows object-name buffer.')
    length, maximum = struct.unpack_from('<HH', raw)
    pointer = struct.unpack_from('<Q', raw, 8)[0]
    if not length:
        return ''
    start = pointer - ctypes.addressof(buffer)
    if length % 2 or length > maximum or start < 16 or start + length > used:
        raise ValueError('Invalid Windows object-name pointer.')
    return bytes(raw[start:start + length]).decode('utf-16-le', errors='replace')[:4096]


def _object_string(handle, information):
    import ctypes
    from ctypes import wintypes
    nt, _ = _apis()
    size = 1024
    for _ in range(4):
        if size > 65536:
            raise OSError('Object metadata exceeded the 64 KiB limit.')
        buffer = ctypes.create_string_buffer(size)
        needed = wintypes.ULONG()
        status = nt.NtQueryObject(handle, information, buffer, size, ctypes.byref(needed)) & 0xFFFFFFFF
        if status == 0:
            return _string_from_buffer(buffer, needed.value or size)
        if status not in (0xC0000004, 0x80000005, 0xC0000023):
            raise OSError(f'Object metadata unavailable (NTSTATUS 0x{status:08X}).')
        size = max(size * 2, needed.value)
    raise OSError('Object metadata changed too quickly to capture.')


def _name(handle, kind):
    import ctypes
    _, kernel = _apis()
    if kind == 'File':
        file_type = kernel.GetFileType(handle)
        if file_type == 3:
            return '', 'Pipe name omitted'
        if file_type != 1:
            return '', 'Device name omitted'
        buffer = ctypes.create_unicode_buffer(32768)
        count = kernel.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 8)  # FILE_NAME_OPENED
        if not count:
            raise ctypes.WinError(ctypes.get_last_error())
        if count >= len(buffer):
            raise OSError('File path exceeded the metadata limit.')
        value = buffer.value
        if value.startswith('\\\\?\\UNC\\'):
            value = '\\\\' + value[8:]
        elif value.startswith('\\\\?\\'):
            value = value[4:]
    else:
        value = _object_string(handle, 1)
    return value[:4096], 'Named' if value else 'Unnamed'


def _public(row, identity=None):
    return {'pid': row['pid'], 'created': identity.created if identity else None,
        'executable': identity.executable if identity else '',
        'process': Path(identity.executable).name if identity else 'Unavailable',
        'handle': f"0x{row['handle_value']:X}", 'handle_value': row['handle_value'],
        'access': f"0x{row['access_value']:08X}", 'type': f"Type #{row['type_index']}",
        'attributes': ('Inherit ' if row['attributes_value'] & 2 else '') + ('Protect from close' if row['attributes_value'] & 1 else ''),
        'name': '', 'state': 'Not queried'}


def _query(request, emit):
    """Runs only in the expendable helper; it may enter a blocking native call."""
    import ctypes
    from ctypes import wintypes
    from foundry_monitor.process_tools import _native_handle
    _, kernel = _apis()
    target = ProcessIdentity(**request['identity']) if request.get('identity') else None
    if target:
        check_identity(target)
    rows, total = native_table(pids={target.pid} if target else None)
    types = {}
    if not target:
        # The helper's own output/std handles identify the current boot's File
        # object type. Type indices are not hard-coded across Windows versions.
        # System search deliberately queries file handles, not arbitrary objects.
        for item in rows:
            if item['pid'] != os.getpid() or item['type_index'] in types:
                continue
            try:
                types[item['type_index']] = _object_string(item['handle_value'], 2)
            except (OSError, ValueError):
                pass
        file_types = {key for key, value in types.items() if value == 'File'}
        if not file_types:
            raise OSError('Windows did not expose the File object type; file-handle search is unavailable.')
        rows = [row for row in rows if row['type_index'] in file_types]
    rows = [row for row in rows if row['pid'] > 4 and row['pid'] != os.getpid()]
    # Grouping minimizes process opens. Every duplicate remains held until a
    # second table verifies its object generation against the original snapshot.
    limit = request['limit']
    partial = len(rows) > limit
    if target:
        rows = rows[:limit]
    rows.sort(key=lambda row: (row['pid'], row['handle_value']))
    public, duplicates, denied = [], [], 0
    source = None
    current_pid = None
    current_identity = None
    seen = 0
    try:
        for row in rows:
            if len(public) >= limit:
                partial = True
                break
            if row['pid'] != current_pid:
                if source:
                    kernel.CloseHandle(source)
                    source = None
                current_pid = row['pid']
                try:
                    process = check_identity(target) if target else psutil.Process(current_pid)
                    current_identity = target or ProcessIdentity(current_pid, process.create_time(), normalized_executable(process.exe()))
                    _, source = _native_handle(current_identity, 0x40)  # PROCESS_DUP_HANDLE, never mutation access
                    check_identity(current_identity)
                except (psutil.Error, OSError, ValueError):
                    current_identity = None
                    if source:
                        kernel.CloseHandle(source)
                        source = None
            seen += 1
            if not source and not target:
                denied += 1
                continue
            item = _public(row, current_identity)
            index = len(public)
            public.append(item)
            duplicate = wintypes.HANDLE()
            # DesiredAccess=0, Options=0: neither SAME_ACCESS nor CLOSE_SOURCE.
            if source and kernel.DuplicateHandle(source, row['handle_value'], kernel.GetCurrentProcess(),
                                                ctypes.byref(duplicate), 0, False, 0):
                duplicates.append((index, duplicate.value, row['_object'], row['type_index']))
            else:
                item['state'] = 'Access denied or handle closed'
                denied += 1
        if source:
            kernel.CloseHandle(source)
            source = None
        emit({'kind': 'inventory', 'rows': public, 'total_handles': total, 'examined': seen,
              'unavailable': denied, 'partial': partial or bool(denied)})
        verification, _ = native_table(pids={os.getpid()})
        verified = {row['handle_value']: row['_object'] for row in verification}
        for index, duplicate, original, type_index in duplicates:
            row = public[index]
            if not original or verified.get(duplicate) != original:
                emit({'kind': 'name', 'index': index, 'state': 'Handle changed or object generation unavailable'})
                denied += 1
                continue
            try:
                kind = types.get(type_index)
                if not kind:
                    kind = _object_string(duplicate, 2)
                    types[type_index] = kind
                value, state = _name(duplicate, kind)
                emit({'kind': 'name', 'index': index, 'type': kind, 'name': value, 'state': state})
            except (OSError, ValueError) as error:
                denied += 1
                emit({'kind': 'name', 'index': index, 'state': 'Unavailable: ' + str(error)[:200]})
        if target:
            check_identity(target)
        emit({'kind': 'complete', 'unavailable': denied, 'partial': partial or bool(denied)})
    finally:
        if source:
            kernel.CloseHandle(source)
        for _, duplicate, _, _ in duplicates:
            kernel.CloseHandle(duplicate)


def _request_file(path):
    path = Path(path)
    parent = path.parent
    if (path.name != 'request.json' or not path.is_absolute() or path.is_symlink() or parent.is_symlink() or
            getattr(parent, 'is_junction', lambda: False)() or
            parent.resolve().parent != Path(tempfile.gettempdir()).resolve() or
            not re.fullmatch(r'foundry-handles-[0-9a-f]{32}', parent.name) or path.stat().st_size > 65536):
        raise PermissionError('A private Monitor handle-query request is required.')
    with path.open('rb') as stream:
        content = stream.read(65537)
    if len(content) > 65536:
        raise ValueError('Handle query request exceeded its size limit.')
    request = json.loads(content)
    if not isinstance(request, dict) or request.get('kind') != 'foundry-monitor-handle-query' or request.get('mode') not in ('process', 'search'):
        raise ValueError('Invalid handle-query request.')
    if type(request.get('limit')) is not int or not 1 <= request['limit'] <= MAX_ROWS:
        raise ValueError('Invalid handle-query bound.')
    if request['mode'] == 'process':
        identity = ProcessIdentity(**request['identity'])
        if (type(identity.pid) is not int or not 4 < identity.pid <= 0xFFFFFFFF or
                type(identity.created) not in (float, int) or not math.isfinite(identity.created) or identity.created <= 0 or
                not isinstance(identity.executable, str) or not os.path.isabs(identity.executable)):
            raise ValueError('A complete process identity is required.')
    elif request.get('identity') is not None:
        raise ValueError('System search does not accept a selected identity.')
    return request


def helper_main(path):
    request = _request_file(path)
    report = Path(path).with_name('response.jsonl')
    with report.open('x', encoding='utf-8', newline='\n') as stream:
        def emit(message):
            data = json.dumps(message, ensure_ascii=True) + '\n'
            if stream.tell() + len(data.encode('utf-8')) > MAX_REPORT_BYTES:
                raise ValueError('Handle report reached its bounded size.')
            stream.write(data)
            stream.flush()
        try:
            _query(request, emit)
            return 0
        except Exception as error:
            emit({'kind': 'error', 'error': f'{type(error).__name__}: {error}'[:1000]})
            return 1


def decode_report(path, *, query='', timed_out=False, cancelled=False):
    rows, stats, complete, error = [], {}, False, ''
    inventory_seen = False
    path = Path(path)
    if path.exists():
        if path.stat().st_size > MAX_REPORT_BYTES:
            raise ValueError('Handle report exceeded the size limit.')
        with path.open('rb') as stream:
            data = stream.read(MAX_REPORT_BYTES + 1)
        if len(data) > MAX_REPORT_BYTES:
            raise ValueError('Handle report exceeded the size limit.')
        # A killed worker may leave one incomplete trailing record.
        for line in data.split(b'\n')[:-1]:
            message = json.loads(line)
            if not isinstance(message, dict):
                raise ValueError('Invalid handle response message.')
            kind = message.get('kind')
            if kind == 'inventory':
                if inventory_seen or not isinstance(message.get('rows'), list) or len(message['rows']) > MAX_ROWS:
                    raise ValueError('Invalid handle inventory response.')
                inventory_seen = True
                rows = message['rows']
                for row in rows:
                    if not isinstance(row, dict) or type(row.get('pid')) is not int or type(row.get('handle_value')) is not int:
                        raise ValueError('Invalid handle inventory row.')
                    if any(str(key).startswith('_') for key in row):
                        raise ValueError('Private native metadata must not enter a handle report.')
                    if any(isinstance(value, str) and len(value) > 4096 for value in row.values()):
                        raise ValueError('Handle report text exceeded its bound.')
                stats = {key: message.get(key, 0) for key in ('total_handles', 'examined', 'unavailable', 'partial')}
            elif kind == 'name':
                index = message.get('index')
                if type(index) is not int or not 0 <= index < len(rows):
                    raise ValueError('Invalid handle response row.')
                rows[index].update({key: str(message[key])[:4096] for key in ('name', 'type', 'state') if key in message})
            elif kind == 'complete':
                if not inventory_seen:
                    raise ValueError('Handle response completed without an inventory.')
                complete = True
                stats.update(unavailable=message.get('unavailable', 0), partial=message.get('partial', False))
            elif kind == 'error':
                error = str(message.get('error', 'Handle query failed.'))[:1000]
            else:
                raise ValueError('Unknown handle response message.')
    named = sum(bool(row.get('name')) for row in rows)
    if query:
        query = query.casefold()
        rows = [row for row in rows if query in str(row.get('name', '')).casefold()]
    warnings = []
    if cancelled:
        warnings.append('Query cancelled; results are partial.')
    elif timed_out:
        warnings.append('A Windows object-name query reached the time limit; the owned helper was stopped. Results are partial.')
    elif not complete and not error:
        warnings.append('The helper ended before completing the inventory; results are partial.')
    if error:
        warnings.append(error)
    if stats.get('unavailable'):
        warnings.append(f"{stats['unavailable']} handles were denied, closed or unavailable.")
    if stats.get('partial') and not warnings:
        warnings.append('The bounded inventory is partial.')
    return {'rows': rows, **stats, 'named': named, 'warnings': warnings,
        'partial': bool(warnings) or not complete, 'cancelled': cancelled, 'timed_out': timed_out,
        'scope': SCOPE, 'sampled_at': time.monotonic()}


def _run(identity=None, query='', cancel=None, timeout=12, limit=MAX_ROWS, *, popen=subprocess.Popen, job_factory=_OwnedJob):
    if sys.platform != 'win32':
        raise OSError('Object-handle inspection requires Windows.')
    cancel = cancel or threading.Event()
    if cancel.is_set():
        return {'rows': [], 'warnings': ['Query cancelled.'], 'partial': True, 'cancelled': True, 'scope': SCOPE}
    timeout = float(timeout)
    if not math.isfinite(timeout):
        raise ValueError('Handle query timeout must be finite.')
    timeout = max(.1, min(30, timeout))
    if type(limit) is not int or not 1 <= limit <= MAX_ROWS:
        raise ValueError('Handle inventory bound is invalid.')
    if identity:
        check_identity(identity)
    directory = Path(tempfile.gettempdir()) / ('foundry-handles-' + uuid4().hex)
    directory.mkdir()
    request = directory / 'request.json'
    process = job = None
    timed_out = False
    try:
        request.write_text(json.dumps({'kind': 'foundry-monitor-handle-query', 'mode': 'process' if identity else 'search',
            'identity': asdict(identity) if identity else None, 'limit': limit}), encoding='utf-8')
        command = [sys.executable, '--handle-query-helper', str(request)] if getattr(sys, 'frozen', False) else [
            sys.executable, '-m', 'foundry_monitor.handles', str(request)]
        job = job_factory()
        process = popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | 4, close_fds=True)
        job.start(process)
        started = time.monotonic()
        while process.poll() is None:
            if cancel.wait(.04) or time.monotonic() - started > timeout:
                timed_out = not cancel.is_set()
                process.kill()
                process.wait(timeout=5)
                break
        result = decode_report(directory / 'response.jsonl', query=query, timed_out=timed_out, cancelled=cancel.is_set())
        result.update(helper_reaped=process.poll() is not None, helper_exitcode=process.poll(),
                      elapsed_ms=round((time.monotonic() - started) * 1000, 2))
        if identity and not cancel.is_set():
            check_identity(identity)
        return result
    finally:
        if job is not None:
            job.close()
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        # This exact freshly created task directory is the only cleanup target.
        if directory.resolve().parent == Path(tempfile.gettempdir()).resolve() and re.fullmatch(r'foundry-handles-[0-9a-f]{32}', directory.name):
            shutil.rmtree(directory, ignore_errors=True)


def inspect_handles(identity, cancel=None, *, timeout=12, limit=8000):
    return _run(identity, cancel=cancel, timeout=timeout, limit=limit)


def find_handles(query, cancel=None, *, timeout=20, limit=MAX_ROWS):
    query = str(query).strip()
    if len(query) < 3 or len(query) > 4096:
        raise ValueError('Enter a name fragment of 3–4096 characters.')
    return _run(query=query, cancel=cancel, timeout=timeout, limit=limit)


def fixture_main(path):
    """Packaged acceptance fixture: only our own file, event and anonymous pipe."""
    import ctypes
    import msvcrt
    from ctypes import wintypes
    path = Path(path)
    directory = path.parent
    if (not path.is_absolute() or path.name != 'ready.json' or path.exists() or directory.is_symlink() or
            getattr(directory, 'is_junction', lambda: False)() or
            not directory.resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()) or
            not re.fullmatch(r'foundry-handle-fixture-[0-9a-f]{32}', directory.name)):
        raise PermissionError('A private owned-fixture directory is required.')
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateEventW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    event = kernel.CreateEventW(None, False, False, 'Local\\' + directory.name)
    if not event:
        raise ctypes.WinError(ctypes.get_last_error())
    read_pipe, write_pipe = os.pipe()
    try:
        with (directory / 'owned-file.txt').open('xb') as stream:
            pending = directory / 'ready.pending'
            with pending.open('x', encoding='utf-8') as ready:
                json.dump({'pid': os.getpid(), 'file_handle': msvcrt.get_osfhandle(stream.fileno()), 'event': event}, ready)
            os.replace(pending, path)
            time.sleep(60)
        return 0
    finally:
        os.close(read_pipe)
        os.close(write_pipe)
        kernel.CloseHandle(event)


def owned_handle_acceptance(isolated, cancel=None, *, system_search=False):
    """Acceptance uses only an owned child unless system_search is explicitly enabled.

    system_search is reserved for the disposable Windows guest acceptance; it
    checks the real file finder across that guest's accessible processes.
    """
    cancel = cancel or threading.Event()
    isolated = Path(isolated).resolve()
    if not isolated.is_relative_to(Path(tempfile.gettempdir()).resolve()):
        raise PermissionError('Handle acceptance requires an isolated temporary directory.')
    isolated.mkdir(parents=True, exist_ok=True)
    directory = isolated / ('foundry-handle-fixture-' + uuid4().hex)
    directory.mkdir()
    ready = directory / 'ready.json'
    process = job = None
    checks = []
    def check(name, passed):
        checks.append({'name': name, 'passed': bool(passed)})
        if not passed:
            raise RuntimeError('Handle acceptance failed: ' + name)
    try:
        command = [sys.executable, '--handle-fixture', str(ready)] if getattr(sys, 'frozen', False) else [
            sys.executable, '-m', 'foundry_monitor.handles', '--fixture', str(ready)]
        job = _OwnedJob()
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | 4)
        job.start(process)
        deadline = time.monotonic() + 8
        while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
            if cancel.wait(.02):
                raise InterruptedError('Handle acceptance cancelled.')
        check('owned_handle_fixture_ready', ready.exists() and process.poll() is None)
        target = psutil.Process(process.pid)
        identity = ProcessIdentity(process.pid, target.create_time(), normalized_executable(target.exe()))
        before = target.num_handles()
        result = inspect_handles(identity, cancel, timeout=8)
        if cancel.is_set():
            raise InterruptedError('Handle acceptance cancelled.')
        check('owned_file_handle_name', any(row['type'] == 'File' and
              row['name'].casefold() == str(directory / 'owned-file.txt').casefold() for row in result['rows']))
        check('owned_event_handle_name', any(row['type'] == 'Event' and directory.name in row['name'] for row in result['rows']))
        check('owned_pipe_name_safely_omitted', any(row['state'] == 'Pipe name omitted' for row in result['rows']))
        check('handle_report_exact_process_generation', bool(result['rows']) and all(row['pid'] == identity.pid and
              row['created'] == identity.created and row['executable'] == identity.executable for row in result['rows']))
        check('native_object_addresses_not_published', all(not any(key.startswith('_') for key in row) for row in result['rows']))
        check('source_handles_preserved', process.poll() is None and target.num_handles() == before)
        check('handle_helper_reaped', result['helper_reaped'] and result['helper_exitcode'] == 0)
        check('bounded_handle_query_latency', result['elapsed_ms'] < 9000 and not result['timed_out'])
        rejected = False
        try:
            inspect_handles(ProcessIdentity(identity.pid, identity.created - 1, identity.executable), cancel)
        except ValueError:
            rejected = True
        check('stale_handle_process_generation_rejected', rejected)
        if system_search:
            found = find_handles(directory.name, cancel, timeout=20)
            check('guest_system_file_handle_finder', any(row['pid'] == identity.pid for row in found['rows']))
        job.close()
        process.wait(timeout=5)
        check('owned_handle_fixture_reaped', process.poll() is not None)
        return {'checks': checks, 'rows': len(result['rows']), 'named': result['named'],
                'elapsed_ms': result['elapsed_ms'], 'scope': ('Owned inert child and fixture objects; no target contents read.' +
                    (' File-name metadata across the disposable guest was also queried.' if system_search else ''))}
    finally:
        if job is not None:
            job.close()
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        if directory.resolve().parent == isolated and re.fullmatch(r'foundry-handle-fixture-[0-9a-f]{32}', directory.name):
            shutil.rmtree(directory, ignore_errors=True)


def run_handle_acceptance(report_path):
    """Global file-name discovery acceptance is restricted to the prepared guest."""
    from foundry_monitor.acceptance_guard import sandbox_manifest
    _, report_path = sandbox_manifest(report_path)
    # No fixture files, handle queries or child processes precede the guard.
    report = {'ok': False, 'checks': [], 'error': '',
              'scope': 'Owned fixture and global file-handle metadata in the prepared disposable Windows guest.'}
    with report_path.open('x', encoding='utf-8') as stream:
        try:
            if not getattr(sys, 'frozen', False):
                raise RuntimeError('Handle guest acceptance requires the packaged Monitor executable.')
            with tempfile.TemporaryDirectory(prefix='foundry-handle-acceptance-') as isolated:
                result = owned_handle_acceptance(isolated, system_search=True)
            report.update(result)
            report['ok'] = all(check['passed'] for check in report['checks'])
        except Exception as error:
            report['error'] = f'{type(error).__name__}: {error}'
        json.dump(report, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(fixture_main(sys.argv[2]) if sys.argv[1] == '--fixture' else helper_main(sys.argv[1]))
