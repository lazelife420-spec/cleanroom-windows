"""Explicit Windows Update discovery; bounded helper, no downloads or installs."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time


def unavailable(message, *, online=False, cancelled=False):
    return {'rows': [], 'warnings': [message], 'partial': True, 'unavailable': True,
            'online': online, 'cancelled': cancelled, 'sampled_at': time.time(),
            'scope': 'Available updates from the configured Windows Update source. No download or installation.'}


def search_catalog(searcher, callback, cancel, *, online=False, timeout=120, pump=lambda: None,
                   clock=time.monotonic, wait=time.sleep):
    """COM-independent lifecycle, exercised with fake and real WUA providers."""
    job = None
    searcher.Online = bool(online)
    searcher.ClientApplicationID = 'Shadow State — explicit availability query'
    started = clock()
    try:
        job = searcher.BeginSearch('IsInstalled=0 and IsHidden=0', callback, None)
        while not job.IsCompleted:
            pump()
            if cancel.is_set() or clock() - started >= timeout:
                job.RequestAbort()
                return unavailable('Update search cancelled.' if cancel.is_set() else 'Update search timed out.',
                                   online=online, cancelled=cancel.is_set())
            wait(.1)
        found = searcher.EndSearch(job)
        warnings, rows = [], []
        outcome = int(found.ResultCode)
        if outcome != 2:
            warnings.append(f'Windows returned an incomplete update search (result {outcome}).')
        count = min(int(found.Updates.Count), 500)
        for index in range(count):
            if cancel.is_set():
                warnings.append('Update results were cancelled; this list is partial.')
                break
            item = found.Updates.Item(index)
            rows.append({'name': str(item.Title)[:4096], 'kb': ', '.join(str(x) for x in list(item.KBArticleIDs)[:64]),
                'kind': {1: 'Software', 2: 'Driver'}.get(int(item.Type), 'Other'),
                'severity': str(item.MsrcSeverity or 'Not specified')[:128],
                'bytes': int(item.MaxDownloadSize), 'downloaded': bool(item.IsDownloaded),
                'update_id': str(item.Identity.UpdateID)[:128], 'revision': int(item.Identity.RevisionNumber)})
        if int(found.Updates.Count) > count:
            warnings.append('Result limit reached; the list is partial.')
        return {'rows': rows, 'warnings': warnings, 'partial': bool(warnings), 'unavailable': outcome not in (2, 3),
                'online': bool(online), 'cancelled': cancel.is_set(), 'sampled_at': time.time(),
                'scope': ('Configured Windows Update source' if online else 'Locally cached availability') +
                         '; no download or installation was requested.'}
    finally:
        if job is not None:
            # CleanUp may itself block inside WUA; parent owns a hard deadline
            # and a kill-on-close job for this helper, never for Windows services.
            job.CleanUp()


class FileCancellation:
    def __init__(self, path):
        self.path = path

    def is_set(self):
        return self.path.exists()


def validate_request(path):
    path = Path(path)
    if not path.is_absolute() or path.name != 'request.json':
        raise PermissionError('A private update-query request is required.')
    resolved = path.resolve(strict=True)
    temp = Path(tempfile.gettempdir()).resolve()
    if (resolved.name != 'request.json' or resolved.parent.parent != temp or
            not resolved.parent.name.startswith('foundry-updates-') or path.is_symlink() or
            resolved.stat().st_size > 4096):
        raise PermissionError('The update-query request is outside its private workspace.')
    request = json.loads(resolved.read_text(encoding='utf-8'))
    if (request.get('schema') != 1 or request.get('parent') != os.getppid() or
            type(request.get('online')) is not bool or not 5 <= request.get('timeout', 0) <= 180):
        raise PermissionError('The update-query request does not match its owner.')
    return resolved.parent, request


def helper_main(path):
    directory, request = validate_request(path)
    # A child may not query WUA until its parent has installed job custody.
    deadline = time.monotonic() + 5
    while not (directory / 'go').exists():
        if time.monotonic() > deadline:
            return 2
        time.sleep(.02)
    import pythoncom
    from win32com.client import Dispatch
    from win32com.server.util import wrap
    class Completed:
        _public_methods_ = ['Invoke']
        _dispid_to_func_ = {0: 'Invoke'}
        def Invoke(self, *args):
            return None
    initialized = False
    searcher = callback = None
    try:
        pythoncom.CoInitialize()
        initialized = True
        searcher = Dispatch('Microsoft.Update.Session').CreateUpdateSearcher()
        callback = wrap(Completed())
        result = search_catalog(searcher, callback, FileCancellation(directory / 'cancel'),
            online=request['online'], timeout=request['timeout'], pump=pythoncom.PumpWaitingMessages)
    except pythoncom.com_error as error:
        details = error.excepinfo
        code = details[5] if details and isinstance(details[5], int) else error.hresult
        reason = {0x80070422: 'Windows Update is disabled', 0x80070005: 'Windows denied access'}.get(
            code & 0xFFFFFFFF, 'The configured update source is unavailable')
        result = unavailable(f'{reason} (HRESULT 0x{code & 0xFFFFFFFF:08X}).', online=request['online'])
    except Exception as error:
        result = unavailable('Update discovery failed: ' + type(error).__name__, online=request['online'])
    finally:
        searcher = callback = None
        if initialized:
            pythoncom.CoUninitialize()
    with (directory / 'result.json').open('x', encoding='utf-8') as stream:
        json.dump(result, stream)
    return 0


def discover_updates(cancel=None, *, online=False, timeout=120):
    """Query only after an explicit UI command. No service/policy mutation."""
    cancel = cancel or threading.Event()
    if sys.platform != 'win32':
        return unavailable('Windows Update discovery requires Windows.', online=online)
    if not 5 <= timeout <= 180:
        raise ValueError('Update discovery timeout must be 5–180 seconds.')
    import win32api
    import win32job
    if cancel.is_set():
        return unavailable('Update search cancelled before starting.', online=online, cancelled=True)
    with tempfile.TemporaryDirectory(prefix='foundry-updates-') as temporary:
        directory = Path(temporary)
        request = directory / 'request.json'
        request.write_text(json.dumps({'schema': 1, 'parent': os.getpid(), 'online': bool(online), 'timeout': timeout}), encoding='utf-8')
        command = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, str(Path(__file__).resolve().parents[1] / 'foundry_monitor.py')]
        job = win32job.CreateJobObject(None, '')
        child = None
        try:
            info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
            info['BasicLimitInformation']['LimitFlags'] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
            child = subprocess.Popen(command + ['--update-query-helper', str(request)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            handle = win32api.OpenProcess(0x0100 | 0x0001, False, child.pid)
            try:
                win32job.AssignProcessToJobObject(job, handle)
            finally:
                handle.Close()
            (directory / 'go').touch()
            deadline = time.monotonic() + timeout + 5
            while child.poll() is None:
                if cancel.is_set():
                    (directory / 'cancel').touch(exist_ok=True)
                    deadline = min(deadline, time.monotonic() + 2)
                if time.monotonic() >= deadline:
                    child.kill()
                    child.wait(timeout=5)
                    return unavailable('Update query cancelled.' if cancel.is_set() else 'Windows Update exceeded the query deadline.',
                                       online=online, cancelled=cancel.is_set())
                time.sleep(.05)
            result_path = directory / 'result.json'
            if not result_path.is_file() or result_path.stat().st_size > 2 * 1024 * 1024:
                return unavailable('Windows Update helper exited without a complete result.', online=online)
            result = json.loads(result_path.read_text(encoding='utf-8'))
            if not isinstance(result.get('rows'), list) or len(result['rows']) > 500:
                raise ValueError('Invalid update discovery result.')
            return result
        finally:
            try:
                if child is not None and child.poll() is None:
                    child.kill()
                    child.wait(timeout=5)
            finally:
                job.Close()
