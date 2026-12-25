"""Explicit local diagnostic minidumps, isolated from the desktop and target.

MiniDumpNormal is intentionally the only mode. The parent holds verified target
and output handles; the helper inherits only those handles and has kill-on-close
Job custody before its first instruction. No capture runs during normal sampling.
"""
from __future__ import annotations

from dataclasses import asdict
from functools import lru_cache
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
import time
from uuid import uuid4

from foundry_monitor.backend import ProcessIdentity, check_identity, normalized_executable
from foundry_monitor.process_tools import _append_record, _native_handle, protected_processes

MAX_DUMP_BYTES = 512 * 1024 * 1024
MINIDUMP_NORMAL = 0
_launch_lock = threading.Lock()


@lru_cache(maxsize=1)
def _native():
    if sys.platform != 'win32':
        raise OSError('Diagnostic minidumps require Windows.')
    import ctypes as c
    from ctypes import wintypes as w
    kernel = c.WinDLL('kernel32', use_last_error=True, winmode=0x800)
    class Startup(c.Structure):
        _fields_ = [('cb', w.DWORD), ('reserved', w.LPWSTR), ('desktop', w.LPWSTR), ('title', w.LPWSTR),
            *[(name, w.DWORD) for name in ('x', 'y', 'xsize', 'ysize', 'xchars', 'ychars', 'fill', 'flags')],
            ('show', w.WORD), ('reserved_size', w.WORD), ('reserved_bytes', c.POINTER(w.BYTE)),
            ('stdin', w.HANDLE), ('stdout', w.HANDLE), ('stderr', w.HANDLE)]
    class StartupEx(c.Structure):
        _fields_ = [('info', Startup), ('attributes', c.c_void_p)]
    class ProcessInfo(c.Structure):
        _fields_ = [('process', w.HANDLE), ('thread', w.HANDLE), ('pid', w.DWORD), ('tid', w.DWORD)]
    class Rename(c.Structure):
        _fields_ = [('flags', w.DWORD), ('root', w.HANDLE), ('length', w.DWORD), ('name', w.WCHAR * 1)]
    class Disposition(c.Structure):
        _fields_ = [('delete', w.BOOL)]
    signatures = {
        'CloseHandle': ([w.HANDLE], w.BOOL),
        'GetCurrentProcess': ([], w.HANDLE),
        'GetProcessId': ([w.HANDLE], w.DWORD),
        'GetProcessTimes': ([w.HANDLE] + [c.POINTER(w.FILETIME)] * 4, w.BOOL),
        'QueryFullProcessImageNameW': ([w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)], w.BOOL),
        'IsProcessCritical': ([w.HANDLE, c.POINTER(w.BOOL)], w.BOOL),
        'GetExitCodeProcess': ([w.HANDLE, c.POINTER(w.DWORD)], w.BOOL),
        'DuplicateHandle': ([w.HANDLE, w.HANDLE, w.HANDLE, c.POINTER(w.HANDLE), w.DWORD, w.BOOL, w.DWORD], w.BOOL),
        'CreateFileW': ([w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE], w.HANDLE),
        'GetFileSizeEx': ([w.HANDLE, c.POINTER(c.c_longlong)], w.BOOL),
        'GetFileType': ([w.HANDLE], w.DWORD),
        'FlushFileBuffers': ([w.HANDLE], w.BOOL),
        'SetFileInformationByHandle': ([w.HANDLE, c.c_int, c.c_void_p, w.DWORD], w.BOOL),
        'SetFilePointerEx': ([w.HANDLE, c.c_longlong, c.POINTER(c.c_longlong), w.DWORD], w.BOOL),
        'ReadFile': ([w.HANDLE, c.c_void_p, w.DWORD, c.POINTER(w.DWORD), c.c_void_p], w.BOOL),
        'InitializeProcThreadAttributeList': ([c.c_void_p, w.DWORD, w.DWORD, c.POINTER(c.c_size_t)], w.BOOL),
        'UpdateProcThreadAttribute': ([c.c_void_p, w.DWORD, c.c_size_t, c.c_void_p, c.c_size_t, c.c_void_p, c.c_void_p], w.BOOL),
        'DeleteProcThreadAttributeList': ([c.c_void_p], None),
        'CreateProcessW': ([w.LPCWSTR, w.LPWSTR, c.c_void_p, c.c_void_p, w.BOOL, w.DWORD,
                           c.c_void_p, w.LPCWSTR, c.POINTER(StartupEx), c.POINTER(ProcessInfo)], w.BOOL),
        'ResumeThread': ([w.HANDLE], w.DWORD),
        'TerminateProcess': ([w.HANDLE, w.UINT], w.BOOL),
        'WaitForSingleObject': ([w.HANDLE, w.DWORD], w.DWORD),
        'GetWindowsDirectoryW': ([w.LPWSTR, w.UINT], w.UINT),
        'GetDriveTypeW': ([w.LPCWSTR], w.UINT),
        'LocalFree': ([c.c_void_p], c.c_void_p),
    }
    for name, (args, returns) in signatures.items():
        function = getattr(kernel, name)
        function.argtypes, function.restype = args, returns
    return c, w, kernel, StartupEx, ProcessInfo, Rename, Disposition


def _checked(value):
    if not value:
        c, *_ = _native()
        raise c.WinError(c.get_last_error())
    return value


def _handle_facts(handle):
    c, w, kernel, *_ = _native()
    pid = _checked(kernel.GetProcessId(handle))
    times = [w.FILETIME() for _ in range(4)]
    _checked(kernel.GetProcessTimes(handle, *(c.byref(item) for item in times)))
    ticks = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
    size = w.DWORD(32768)
    path = c.create_unicode_buffer(size.value)
    _checked(kernel.QueryFullProcessImageNameW(handle, 0, path, c.byref(size)))
    critical, status = w.BOOL(), w.DWORD()
    _checked(kernel.IsProcessCritical(handle, c.byref(critical)))
    _checked(kernel.GetExitCodeProcess(handle, c.byref(status)))
    if critical.value or status.value != 259:
        raise ValueError('A critical or exited process cannot be captured here.')
    return int(pid), ticks, normalized_executable(path.value)


class NativeTarget:
    def __init__(self, identity):
        if identity.pid in protected_processes():
            raise ValueError('Monitor, its ancestors and essential processes cannot be captured here.')
        check_identity(identity)
        self.kernel, self.handle = _native_handle(identity, 0x400 | 0x10)  # query + VM_READ
        try:
            pid, self.ticks, executable = _handle_facts(self.handle)
            if pid != identity.pid or executable != identity.executable:
                raise ValueError('The process changed before capture.')
            check_identity(identity)
        except Exception:
            self.close()
            raise

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def _destination(value):
    path = Path(value)
    if not path.is_absolute() or path.suffix.casefold() != '.dmp':
        raise ValueError('Choose an absolute path for a new .dmp file.')
    if sys.platform == 'win32':
        # An NTFS alternate data stream is not a new private file. Device/UNC
        # namespaces also bypass ordinary local file and access expectations.
        if (len(path.drive) != 2 or path.drive[1] != ':' or
                any(':' in part for part in path.parts[1:]) or
                (os.path.isreserved(path) if hasattr(os.path, 'isreserved') else path.is_reserved())):
            raise ValueError('Choose an ordinary new local file, without a device name or alternate data stream.')
    path = path.resolve()
    if sys.platform == 'win32' and len(path.drive) != 2:
        raise ValueError('The resolved diagnostic destination must remain on a local fixed drive.')
    if path.exists():
        raise FileExistsError('The selected dump already exists. Choose a new filename.')
    if not path.parent.is_dir():
        raise FileNotFoundError('The destination folder does not exist.')
    if sys.platform == 'win32' and _native()[2].GetDriveTypeW(path.anchor) not in (3, 6):
        raise ValueError('Choose a private folder on a local fixed drive for diagnostic dumps.')
    return path


@lru_cache(maxsize=1)
def _private_file_security():
    c, w, *_ = _native()
    class Attributes(c.Structure):
        _fields_ = [('length', w.DWORD), ('descriptor', c.c_void_p), ('inherit', w.BOOL)]
    security = c.WinDLL('advapi32', use_last_error=True, winmode=0x800)
    security.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [w.LPCWSTR, w.DWORD,
        c.POINTER(c.c_void_p), c.POINTER(w.DWORD)]
    security.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = w.BOOL
    return security, Attributes


class NativeOutput:
    def __init__(self, destination, staging):
        c, _, kernel, *_ = _native()
        self.destination, self.staging, self.handle = destination, staging, None
        self.published = False
        # The new output has an owner/System-only DACL even in a shared folder.
        security, Attributes = _private_file_security()
        descriptor = c.c_void_p()
        _checked(security.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            'D:P(A;;FA;;;OW)(A;;FA;;;SY)', 1, c.byref(descriptor), None))
        attributes = Attributes(c.sizeof(Attributes), descriptor, False)
        try:
            # Exclusive CREATE_NEW and no sharing prevent substitution while owned.
            self.handle = kernel.CreateFileW(str(staging), 0xC0010000, 0, c.byref(attributes), 1, 0x100, None)
            error_code = c.get_last_error()
        finally:
            kernel.LocalFree(descriptor)
        if self.handle in (None, c.c_void_p(-1).value):
            self.handle = None
            raise c.WinError(error_code)

    def size(self):
        c, _, kernel, *_ = _native()
        value = c.c_longlong()
        _checked(kernel.GetFileSizeEx(self.handle, c.byref(value)))
        return value.value

    def publish(self):
        c, w, kernel, _, _, Rename, _ = _native()
        _checked(kernel.FlushFileBuffers(self.handle))
        _checked(kernel.SetFilePointerEx(self.handle, 0, None, 0))
        header, length = c.create_string_buffer(4), w.DWORD()
        _checked(kernel.ReadFile(self.handle, header, 4, c.byref(length), None))
        if length.value != 4 or header.raw != b'MDMP':
            raise ValueError('Windows did not produce a valid minidump header.')
        name = str(self.destination).encode('utf-16-le')
        data = c.create_string_buffer(Rename.name.offset + len(name) + 2)
        value = Rename.from_buffer(data)
        value.flags, value.root, value.length = 0, None, len(name)
        c.memmove(c.addressof(data) + Rename.name.offset, name, len(name))
        # FileRenameInfo with ReplaceIfExists=FALSE, on the original file handle.
        _checked(kernel.SetFileInformationByHandle(self.handle, 3, data, len(data)))
        self.published = True

    def discard(self):
        c, _, kernel, *types = _native()
        value = types[-1](True)
        _checked(kernel.SetFileInformationByHandle(self.handle, 4, c.byref(value), c.sizeof(value)))

    def close(self):
        if self.handle:
            _native()[2].CloseHandle(self.handle)
            self.handle = None


def minimal_environment(temporary):
    c, _, kernel, *_ = _native()
    buffer = c.create_unicode_buffer(32768)
    length = kernel.GetWindowsDirectoryW(buffer, len(buffer))
    if not 0 < length < len(buffer):
        raise OSError('Windows did not provide its installation directory.')
    windows = Path(buffer.value)
    return {'SystemRoot': str(windows), 'WINDIR': str(windows),
            'PATH': str(windows / 'System32'), 'TEMP': str(temporary), 'TMP': str(temporary)}


class DumpHelper:
    def __init__(self, target, output, identity):
        import win32job
        c, w, kernel, StartupEx, ProcessInfo, *_ = _native()
        self.kernel, self.job_api = kernel, win32job
        self.process = self.job = None
        self.pid = None
        duplicates, attributes, initialized = [], None, False
        child = ProcessInfo()
        try:
            self.job = win32job.CreateJobObject(None, '')
            limits = win32job.QueryInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation)
            limits['BasicLimitInformation']['LimitFlags'] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            limits['BasicLimitInformation']['ActiveProcessLimit'] = 1
            win32job.SetInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation, limits)
            with _launch_lock:
                for handle in (target.handle, output.handle):
                    copy = w.HANDLE()
                    _checked(kernel.DuplicateHandle(kernel.GetCurrentProcess(), handle, kernel.GetCurrentProcess(),
                                                    c.byref(copy), 0, True, 2))
                    duplicates.append(copy.value)
                size = c.c_size_t()
                kernel.InitializeProcThreadAttributeList(None, 1, 0, c.byref(size))
                if not 0 < size.value <= 65536:
                    raise OSError('Invalid process attribute allocation.')
                attributes = c.create_string_buffer(size.value)
                _checked(kernel.InitializeProcThreadAttributeList(attributes, 1, 0, c.byref(size)))
                initialized = True
                handles = (w.HANDLE * len(duplicates))(*duplicates)
                _checked(kernel.UpdateProcThreadAttribute(attributes, 0, 0x20002, handles, c.sizeof(handles), None, None))
                info = StartupEx()
                info.info.cb, info.info.flags, info.info.show = c.sizeof(info), 1, 0
                info.attributes = c.addressof(attributes)
                command = [sys.executable]
                if not getattr(sys, 'frozen', False):
                    command.append(str(Path(__file__).resolve().parents[1] / 'foundry_monitor.py'))
                command.extend(['--dump-helper', str(duplicates[0]), str(identity.pid), str(target.ticks), identity.executable, str(duplicates[1])])
                arguments = c.create_unicode_buffer(subprocess.list2cmdline(command))
                environment = c.create_unicode_buffer('\0'.join(f'{key}={value}' for key, value in sorted(minimal_environment(output.staging.parent).items())) + '\0\0')
                # No instruction runs before Job custody. Only the explicit
                # target/output handle list can cross the process boundary.
                _checked(kernel.CreateProcessW(sys.executable, arguments, None, None, True,
                    0x80000 | 0x08000000 | 0x4 | 0x400, environment, str(Path(sys.executable).parent),
                    c.byref(info), c.byref(child)))
                self.process, self.pid = child.process, child.pid
                win32job.AssignProcessToJobObject(self.job, int(self.process))
                if kernel.ResumeThread(child.thread) == 0xFFFFFFFF:
                    raise c.WinError(c.get_last_error())
        except Exception:
            if self.process:
                kernel.TerminateProcess(self.process, 1)
                kernel.WaitForSingleObject(self.process, 5000)
            self.close()
            raise
        finally:
            if child.thread:
                kernel.CloseHandle(child.thread)
            if initialized:
                kernel.DeleteProcThreadAttributeList(attributes)
            for handle in duplicates:
                kernel.CloseHandle(handle)

    def poll(self):
        c, w, kernel, *_ = _native()
        status = kernel.WaitForSingleObject(self.process, 0)
        if status == 258:
            return None
        if status != 0:
            raise c.WinError(c.get_last_error())
        value = w.DWORD()
        _checked(kernel.GetExitCodeProcess(self.process, c.byref(value)))
        return value.value

    def stop(self):
        if self.process and self.poll() is None:
            self.job_api.TerminateJobObject(self.job, 1223)
            if self.kernel.WaitForSingleObject(self.process, 5000) != 0:
                raise OSError('Windows has not confirmed the dump helper exit; incomplete output may remain.')

    def close(self):
        if self.job is not None:
            self.job.Close()
            self.job = None
        if self.process:
            self.kernel.CloseHandle(self.process)
            self.process = None


def dump_helper_main(arguments):
    """Inherited capability handles only: never open a process or output path."""
    try:
        if len(arguments) != 5:
            return 87
        process, pid, ticks, executable, output = arguments
        process, pid, ticks, output = int(process), int(pid), int(ticks), int(output)
        if process <= 0 or output <= 0 or pid <= 4 or pid == os.getpid() or not os.path.isabs(executable):
            return 87
        c, w, kernel, *_ = _native()
        actual_pid, actual_ticks, actual_path = _handle_facts(process)
        if (actual_pid, actual_ticks, actual_path) != (pid, ticks, normalized_executable(executable)):
            return 1168
        if kernel.GetFileType(output) != 1:  # disk file, not a pipe/device
            return 87
        dbghelp = c.WinDLL('dbghelp', use_last_error=True, winmode=0x800)
        dbghelp.MiniDumpWriteDump.argtypes = [w.HANDLE, w.DWORD, w.HANDLE, w.DWORD, c.c_void_p, c.c_void_p, c.c_void_p]
        dbghelp.MiniDumpWriteDump.restype = w.BOOL
        if not dbghelp.MiniDumpWriteDump(process, pid, output, MINIDUMP_NORMAL, None, None, None):
            return c.get_last_error() or 1
        if not kernel.FlushFileBuffers(output):
            return c.get_last_error() or 1
        return 0
    except (OSError, ValueError, TypeError):
        return 1


def recorded_dump(identity, destination, journal, cancel=None, *, timeout=60,
                  target_factory=NativeTarget, output_factory=NativeOutput, helper_factory=DumpHelper,
                  record=_append_record):
    """Capture the reviewed process to a new local file with bounded custody."""
    from filelock import FileLock
    if not 1 <= timeout <= 180:
        raise ValueError('Capture timeout must be 1–180 seconds.')
    destination = _destination(destination)
    cancel = cancel or threading.Event()
    journal = Path(journal)
    if cancel.is_set():
        return {'state': 'cancelled', 'action': 'minidump', 'message': 'Capture cancelled before it started.'}
    target = target_factory(identity)
    output = helper = None
    event = {'id': uuid4().hex, 'kind': 'diagnostic', 'action': 'minidump', 'target': asdict(identity),
             'destination': str(destination), 'mode': 'MiniDumpNormal'}
    staging = destination.with_name('.' + destination.name + '.' + event['id'] + '.partial')
    event['staging'] = str(staging)
    outcome = {'state': 'failed', 'action': 'minidump', 'path': str(destination), 'bytes': 0}
    try:
        journal.parent.mkdir(parents=True, exist_ok=True)
        lock = journal.parent / f'process-action-{identity.pid}-{round(identity.created * 10_000_000)}.lock'
        with FileLock(str(lock), timeout=0):
            record(journal, event, 'requested')
            try:
                output = output_factory(destination, staging)
                helper = helper_factory(target, output, identity)
                deadline = time.monotonic() + timeout
                while True:
                    if cancel.is_set():
                        outcome['state'] = 'cancelled'
                        raise InterruptedError('Capture cancelled. The incomplete dump was discarded.')
                    if time.monotonic() >= deadline:
                        outcome['state'] = 'timed_out'
                        raise TimeoutError('Capture exceeded its time limit. The incomplete dump was discarded.')
                    if output.size() > MAX_DUMP_BYTES:
                        raise OSError('Capture exceeded the 512 MiB output limit.')
                    exit_code = helper.poll()
                    if exit_code is not None:
                        if exit_code:
                            raise OSError(f'Windows dump helper failed (code 0x{exit_code:08X}).')
                        break
                    cancel.wait(.05)
                length = output.size()
                if not 32 <= length <= MAX_DUMP_BYTES:
                    raise OSError('Windows produced an empty or oversized diagnostic dump.')
                output.publish()
                outcome.update(state='completed', bytes=length, message=f'Diagnostic minidump saved: {destination}')
            except Exception as error:
                outcome['message'] = str(error)
            finally:
                if helper is not None:
                    try:
                        helper.stop()
                    except Exception as error:
                        outcome['cleanup_warning'] = str(error)
                    helper.close()
                if output is not None:
                    if not output.published:
                        try:
                            output.discard()
                        except Exception as error:
                            outcome['cleanup_warning'] = f'Incomplete file could not be removed: {staging}. {error}'
                    output.close()
            try:
                record(journal, event, outcome['state'], bytes=outcome['bytes'],
                       message=outcome['message'], cleanup_warning=outcome.get('cleanup_warning', ''))
            except Exception:
                outcome['record_warning'] = True
                outcome['message'] += ' The final activity record could not be saved.'
            return outcome
    finally:
        target.close()


def pe_metadata(path):
    """Bounded PE header inspection; never read process memory or arguments."""
    with Path(path).open('rb') as stream:
        header = stream.read(64)
        if len(header) != 64 or header[:2] != b'MZ':
            raise ValueError('This executable has no supported PE header.')
        offset = struct.unpack_from('<I', header, 60)[0]
        if not 64 <= offset <= 16 * 1024 * 1024:
            raise ValueError('The executable PE header offset is invalid.')
        stream.seek(offset)
        coff = stream.read(24)
        if len(coff) != 24 or coff[:4] != b'PE\0\0':
            raise ValueError('The executable PE signature is invalid.')
        machine, sections, timestamp, _, _, length, characteristics = struct.unpack_from('<HHIIIHH', coff, 4)
        if not 72 <= length <= 4096:
            raise ValueError('The optional PE header size is invalid.')
        optional = stream.read(length)
        if len(optional) != length:
            raise ValueError('The executable PE header is truncated.')
    magic = struct.unpack_from('<H', optional)[0]
    if magic not in (0x10B, 0x20B):
        raise ValueError('The executable optional header format is unsupported.')
    subsystem, dll_flags = struct.unpack_from('<HH', optional, 68)
    return {'architecture': {0x14C: 'x86', 0x8664: 'x64', 0xAA64: 'ARM64', 0x1C4: 'ARM'}.get(machine, f'0x{machine:04X}'),
        'format': 'PE32+' if magic == 0x20B else 'PE32', 'sections': sections, 'coff_timestamp': timestamp,
        'subsystem': {2: 'Windows GUI', 3: 'Windows console', 1: 'Native'}.get(subsystem, str(subsystem)),
        'ASLR_declared': bool(dll_flags & 0x40), 'DEP_declared': bool(dll_flags & 0x100),
        'CFG_declared': bool(dll_flags & 0x4000), 'large_address_aware': bool(characteristics & 0x20),
        'scope': 'File-header declarations, not proof of enabled runtime mitigations. COFF timestamps may be reproducible-build values.'}


def run_dump_acceptance(report_path):
    """Capture only this test's inert child, only in the prepared disposable guest."""
    from foundry_monitor.acceptance_guard import sandbox_manifest
    root, report_path = sandbox_manifest(report_path)
    # This must precede every write, process creation and native capture.
    import json
    import psutil
    import win32security
    if not getattr(sys, 'frozen', False):
        raise PermissionError('The packaged Monitor executable is required.')
    workspace = root / ('FoundryMonitorDumpAcceptance-' + uuid4().hex)
    workspace.mkdir()
    journal = workspace / 'actions.jsonl'
    report = {'ok': False, 'checks': [], 'error': '',
              'scope': 'Normal minidump of one test-owned inert Sandbox child with a minimal environment. Only header and size inspected.'}
    child = None
    helpers = []
    def write():
        report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    def check(name, condition):
        report['checks'].append({'name': name, 'passed': bool(condition)})
        write()
        if not condition:
            raise RuntimeError(name)
    def helper_factory(target, output, identity):
        helper = DumpHelper(target, output, identity)
        helpers.append(helper)
        return helper
    try:
        environment = minimal_environment(workspace)
        check('minimal_child_environment', set(environment) == {'SystemRoot', 'WINDIR', 'PATH', 'TEMP', 'TMP'})
        child = subprocess.Popen([sys.executable, '--acceptance-child'], env=environment,
            cwd=workspace, creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        process = psutil.Process(child.pid)
        identity = ProcessIdentity(child.pid, process.create_time(), normalized_executable(process.exe()))
        check('owned_child_identity', identity.pid == child.pid and identity.executable == normalized_executable(sys.executable))
        destination = workspace / 'owned-child.dmp'
        result = recorded_dump(identity, destination, journal, helper_factory=helper_factory)
        check('normal_dump_completed', result['state'] == 'completed' and not result.get('cleanup_warning'))
        check('dump_size_matches_record', 32 <= destination.stat().st_size == result['bytes'] <= MAX_DUMP_BYTES)
        with destination.open('rb') as stream:
            header = stream.read(4)
        check('dump_mdmp_header', header == b'MDMP')
        check('target_remains_running', child.poll() is None)
        descriptor = win32security.GetFileSecurity(str(destination), win32security.DACL_SECURITY_INFORMATION)
        dacl = descriptor.GetSecurityDescriptorDacl()
        allowed_sids = {'S-1-3-4', 'S-1-5-18'}  # OWNER RIGHTS and LocalSystem.
        sids = {win32security.ConvertSidToStringSid(dacl.GetAce(index)[2]) for index in range(dacl.GetAceCount())}
        check('dump_owner_system_only', sids == allowed_sids)
        records = [json.loads(line) for line in journal.read_text(encoding='utf-8').splitlines()]
        check('durable_intent_and_completed_outcome', len(records) == 2 and [row['state'] for row in records] == ['requested', 'completed'])
        check('journal_records_exact_path_size_mode', all(row['destination'] == str(destination) and row['mode'] == 'MiniDumpNormal' for row in records) and records[-1]['bytes'] == result['bytes'])
        original_size = destination.stat().st_size
        try:
            recorded_dump(identity, destination, journal)
        except FileExistsError:
            refused = True
        else:
            refused = False
        check('existing_destination_not_overwritten', refused and destination.stat().st_size == original_size)
        stale = ProcessIdentity(identity.pid, identity.created + 1, identity.executable)
        try:
            recorded_dump(stale, workspace / 'stale.dmp', journal)
        except ValueError:
            refused = True
        else:
            refused = False
        check('stale_identity_refused_before_output', refused and not (workspace / 'stale.dmp').exists())
        cancel = threading.Event()
        def cancelled_helper(target, output, reviewed):
            helper = helper_factory(target, output, reviewed)
            cancel.set()
            return helper
        cancelled = recorded_dump(identity, workspace / 'cancelled.dmp', journal, cancel,
                                  helper_factory=cancelled_helper)
        check('active_capture_cancellation_recorded', cancelled['state'] == 'cancelled' and not cancelled.get('cleanup_warning'))
        check('cancelled_output_removed', not (workspace / 'cancelled.dmp').exists() and not list(workspace.glob('*.partial')))
        check('capture_helpers_reaped', all(helper.process is None and helper.job is None and not psutil.pid_exists(helper.pid) for helper in helpers))
        check('cancel_keeps_target_running', child.poll() is None)
        report['ok'] = True
    except Exception as error:
        report['error'] = f'{type(error).__name__}: {error}'
    finally:
        if child is not None:
            try:
                if child.poll() is None:
                    child.terminate()
                child.wait(timeout=10)
            except Exception as error:
                report['ok'] = False
                report['child_cleanup_error'] = type(error).__name__
        # No memory contents or hashes leave this private guest fixture.
        for path in workspace.iterdir():
            if path.suffix in ('.dmp', '.partial') and path.resolve().parent == workspace.resolve():
                try:
                    path.unlink()
                except OSError as error:
                    report['ok'] = False
                    report['dump_cleanup_error'] = type(error).__name__
        report['checks'].append({'name': 'owned_dump_artifacts_removed',
            'passed': not any(path.suffix in ('.dmp', '.partial') for path in workspace.iterdir())})
        report['ok'] = report['ok'] and all(item['passed'] for item in report['checks'])
        write()
    return 0 if report['ok'] else 1
