"""Durable, sequential official uninstaller jobs, independent of Qt.

Windows processes enter a named job while suspended, before any vendor code
runs. Bootstrap descendants remain in that job. Closing Final Zero or stopping
monitoring does not terminate the vendor's process tree.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
from uuid import uuid4

import cleanup_log_io
import uninstaller

IDENTITY_FIELDS = ('hive', 'key', 'subkey')
REVIEW_FIELDS = ('name', 'version', 'publisher', 'install_location',
                 'uninstall_string', 'quiet_uninstall_string')
RETRYABLE = {'queued', 'cancelled', 'failed', 'blocked'}
ACTIVE = {'starting', 'running', 'awaiting_completion'}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(value, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _watch_file(record, suffix):
    return Path(record['monitor_path']).with_suffix(suffix)


def _watch_result(record):
    if not record.get('monitor_path'):
        return None
    path = _watch_file(record, '.result.json')
    if not path.exists():
        return None
    value = json.loads(path.read_text(encoding='utf-8'))
    if (value.get('job_name') != record['job_name'] or value.get('pid') != record['pid'] or
            value.get('created') != record['created'] or value.get('complete') is not True):
        raise ValueError('The saved uninstaller completion record is invalid; review this result manually.')
    return value


def program_identity(entry):
    values = tuple(str(entry.get(key) or '').casefold() for key in IDENTITY_FIELDS)
    if not all(values):
        raise ValueError('A complete installed-program registry identity is required.')
    return values


def _review_signature(entry):
    return tuple(str(entry.get(key) or '') for key in REVIEW_FIELDS)


def _owner():
    import psutil
    return {'pid': os.getpid(), 'created': psutil.Process().create_time()}


def _boot():
    import psutil
    return psutil.boot_time()


def _owner_alive(owner):
    if not isinstance(owner, dict):
        return False
    try:
        import psutil
        return psutil.Process(int(owner['pid'])).create_time() == owner['created']
    except (KeyError, ValueError, TypeError, psutil.Error):
        return False


def resolve_command(entry):
    """Resolve the exact registry executable, preserving vendor arguments.

    An unquoted executable path containing spaces is resolved as a whole;
    Windows never gets a chance to choose a shorter prefix executable.
    """
    command = os.path.expandvars(uninstaller.build_uninstall_command(entry, quiet=False)).strip()
    if not command or any(c in command for c in '\0\r\n'):
        raise ValueError('The registered uninstall command is missing or invalid.')
    if command.startswith('"'):
        match = re.match(r'^"([^"]+)"(?:\s+(.*))?$', command)
    else:
        match = re.match(r'^(.+?\.exe)(?:\s+(.*))?$', command, re.IGNORECASE)
    if not match:
        raise ValueError('The registered uninstaller must identify a Windows executable.')
    executable, arguments = match.group(1), match.group(2) or ''
    path = Path(executable)
    if not path.is_absolute():
        if path.name.casefold() not in {'msiexec.exe', 'rundll32.exe', 'cmd.exe'}:
            raise ValueError('The uninstaller uses an ambiguous relative executable path. Refresh Programs or use Windows Installed apps.')
        path = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / path.name
    path = path.resolve(strict=True)
    if not path.is_file() or path.suffix.casefold() != '.exe':
        raise ValueError('The registered uninstall executable is unavailable.')
    if path.name.casefold() == 'msiexec.exe':
        # A registry /I entry opens maintenance. Explicit uninstall means /X.
        arguments = re.sub(r'(?i)(?<!\S)/i(?=\s|\{)', '/X', arguments, count=1)
        # Do not allow an unattended MSI reboot to cut across the queue.
        arguments = re.sub(r'(?i)(?<!\S)/(?:force|prompt)restart(?=\s|$)', '', arguments)
        arguments = re.sub(r'(?i)(?<!\S)REBOOT=(?:"[^"]*"|\S+)', '', arguments)
        arguments = arguments.strip() + ' REBOOT=ReallySuppress'
    return str(path), subprocess.list2cmdline([str(path)]) + (' ' + arguments if arguments else '')


class WindowsUninstallProcess:
    """An observable process family with no kill-on-close behavior."""
    def __init__(self, job, process, record, *, thread=None, started=False):
        self.job, self.process, self.thread = job, process, thread
        self.record = dict(record)
        self.started = started
        self.exit_code = self.record.get('exit_code')

    @classmethod
    def prepare(cls, entry):
        if sys.platform != 'win32':
            raise RuntimeError('Installed program removal is available on Windows only.')
        import win32api
        import win32job
        import win32process
        executable, command = resolve_command(entry)
        name = 'Local\\Final Zero.ProgramUninstall.' + uuid4().hex
        job = win32job.CreateJobObject(None, name)
        process = thread = None
        try:
            startup = win32process.STARTUPINFO()
            process, thread, pid, tid = win32process.CreateProcess(
                executable, command, None, None, False, 0x4, None,
                str(Path(executable).parent), startup)
            win32job.AssignProcessToJobObject(job, process)
            created = win32process.GetProcessTimes(process)['CreationTime'].timestamp()
            return cls(job, process, {'job_name': name, 'pid': pid, 'tid': tid,
                       'created': created, 'command': command, 'exit_code': None}, thread=thread)
        except Exception:
            # This process is still suspended: no vendor code has run.
            if process is not None:
                win32api.TerminateProcess(process, 1)
            for handle in (thread, process, job):
                if handle is not None:
                    handle.Close()
            raise

    @classmethod
    def reopen(cls, record):
        import win32api
        import win32job
        import win32process
        name = str(record.get('job_name') or '')
        if not re.fullmatch(r'Local\\Final Zero\.ProgramUninstall\.[a-f0-9]{32}', name):
            raise ValueError('The saved uninstaller monitor identity is invalid.')
        if _watch_result(record) is not None:
            return cls(None, None, record, started=True)
        try:
            job = win32job.OpenJobObject(0x4, False, name)  # JOB_OBJECT_QUERY
        except Exception as error:
            if getattr(error, 'winerror', error.args[0] if error.args else None) == 2:
                # Losing the last user handle can remove the job name while a
                # vendor child still runs. Absence alone proves no outcome.
                return None
            raise
        process = None
        try:
            try:
                process = win32api.OpenProcess(0x1000 | 0x100000, False, int(record['pid']))
                created = win32process.GetProcessTimes(process)['CreationTime'].timestamp()
                if created != record.get('created'):
                    process.Close()
                    process = None
            except Exception as error:
                if getattr(error, 'winerror', error.args[0] if error.args else None) not in (87, 1168):
                    raise
                process = None
            return cls(job, process, record, started=True)
        except Exception:
            job.Close()
            raise

    def arm_watcher(self, directory):
        """A separate, non-terminating helper owns custody through GUI exit."""
        directory = Path(directory)
        descriptor = directory / (self.record['job_name'].rsplit('.', 1)[-1] + '.json')
        if descriptor.exists():
            raise ValueError('The uninstaller monitor request already exists.')
        self.record['monitor_path'] = str(descriptor.resolve())
        _atomic_json(descriptor, {'schema': 1, 'record': self.record, 'owner': _owner()})
        if getattr(sys, 'frozen', False):
            args = [sys.executable, '--program-job-monitor', str(descriptor)]
            cwd = str(Path(sys.executable).parent)
        else:
            pythonw = Path(sys.executable).with_name('pythonw.exe')
            args = [str(pythonw if pythonw.is_file() else sys.executable),
                    '-m', 'final_zero.program_queue', '--job-monitor', str(descriptor)]
            cwd = str(Path(__file__).resolve().parents[1])
        watcher = subprocess.Popen(args, shell=False, cwd=cwd, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        deadline = time.monotonic() + 15
        state_file = _watch_file(self.record, '.state.json')
        while time.monotonic() < deadline:
            if state_file.exists():
                state = json.loads(state_file.read_text(encoding='utf-8'))
                if state.get('job_name') == self.record['job_name'] and state.get('ready'):
                    return
                if state.get('error'):
                    raise RuntimeError('Uninstaller monitor could not start: ' + state['error'])
            if watcher.poll() is not None:
                raise RuntimeError('Uninstaller monitor exited before custody was ready.')
            time.sleep(.03)
        raise TimeoutError('Uninstaller monitor did not become ready. No vendor code was started.')

    def start(self):
        if not self.started:
            if not self.record.get('monitor_path'):
                raise RuntimeError('The independent uninstaller monitor must be ready before starting.')
            # The helper, not this desktop process, owns ResumeThread. A desktop
            # crash after the durable request cannot strand a suspended vendor.
            _atomic_json(_watch_file(self.record, '.start.json'), {'job_name': self.record['job_name']})
            self.started = True
            self.thread.Close()
            self.thread = None

    def abort_before_start(self):
        if not self.started and self.process is not None:
            import win32api
            win32api.TerminateProcess(self.process, 1)
        self.close()

    def poll(self):
        import win32event
        import win32job
        import win32process
        result = _watch_result(self.record)
        if result is not None:
            self.exit_code = result.get('exit_code')
            self.record['exit_code'] = self.exit_code
            return {'complete': True, 'exit_code': self.exit_code, 'active_processes': 0}
        if self.process is not None and win32event.WaitForSingleObject(self.process, 0) == 0:
            self.exit_code = win32process.GetExitCodeProcess(self.process)
            self.record['exit_code'] = self.exit_code
        active = win32job.QueryInformationJobObject(self.job, win32job.JobObjectBasicAccountingInformation)['ActiveProcesses']
        # The helper writes the final result before releasing its handle. Wait
        # for that receipt instead of racing post-bootstrap work or disk I/O.
        if active == 0 and self.record.get('monitor_path'):
            state_path = _watch_file(self.record, '.state.json')
            if state_path.exists():
                state = json.loads(state_path.read_text(encoding='utf-8'))
                if state.get('error'):
                    raise RuntimeError('Uninstaller completion could not be recorded: ' + state['error'])
            return {'complete': False, 'exit_code': self.exit_code, 'active_processes': 0}
        return {'complete': active == 0, 'exit_code': self.exit_code, 'active_processes': active}

    def close(self):
        for name in ('thread', 'process', 'job'):
            handle = getattr(self, name, None)
            if handle is not None:
                handle.Close()
                setattr(self, name, None)


class ProgramQueue:
    """One persisted queue, with completed reviews retained in a history folder."""
    def __init__(self, journal_path, *, inventory=None, launcher=None, process_lookup=None, registration_lookup=None,
                 wait_limit=1800, poll_interval=.2):
        self.path = Path(journal_path).resolve()
        self.inventory = inventory or uninstaller.list_installed_programs
        self.registration_lookup = registration_lookup or (
            uninstaller.read_program_registration if inventory is None else self._inventory_lookup)
        self.launcher = launcher or WindowsUninstallProcess.prepare
        self.process_lookup = process_lookup or WindowsUninstallProcess.reopen
        self.wait_limit = max(0.0, float(wait_limit))
        self.poll_interval = max(.001, float(poll_interval))
        self._run_lock = threading.Lock()
        self._monitors = {}

    def _inventory_lookup(self, entry):
        identity = program_identity(entry)
        return next((row for row in self.inventory() if program_identity(row) == identity), None)

    def _read(self):
        if not self.path.exists():
            return {}
        value = json.loads(self.path.read_text(encoding='utf-8-sig'))
        if (not isinstance(value, dict) or value.get('schema') != 1 or
                not re.fullmatch(r'[a-f0-9]{32}', str(value.get('id', ''))) or
                not isinstance(value.get('items'), list)):
            raise ValueError('The program-removal journal is damaged. It was preserved; no uninstaller was started.')
        for item in value['items']:
            if not isinstance(item, dict) or not isinstance(item.get('entry'), dict) or not item.get('id'):
                raise ValueError('The program-removal journal contains an invalid item. It was preserved.')
            program_identity(item['entry'])
        return value

    def _write(self, queue):
        queue['updated_at'] = _now()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(prefix=self.path.name + '.', suffix='.tmp', dir=self.path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(queue, stream, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.path)
        finally:
            Path(temp).unlink(missing_ok=True)

    def _save(self, queue):
        with cleanup_log_io._locked(self.path):
            existing = self._read()
            if existing and existing['id'] != queue['id']:
                raise RuntimeError('Another program-removal review replaced this queue.')
            self._write(queue)

    def _monitor(self, item):
        monitor = self._monitors.get(item['id'])
        if monitor is None and item.get('process'):
            monitor = self.process_lookup(item['process'])
            if monitor is not None:
                self._monitors[item['id']] = monitor
        return monitor

    def snapshot(self, recover=True):
        with cleanup_log_io._locked(self.path):
            queue = self._read()
            if not queue or not recover or _owner_alive(queue.get('owner')):
                return deepcopy(queue)
            changed = False
            for item in queue['items']:
                if item['status'] not in ACTIVE and not (item['status'] == 'interrupted' and item.get('process')):
                    continue
                monitor = self._monitor(item)
                item['status'] = 'awaiting_completion' if monitor is not None else 'interrupted'
                item['message'] = ('Resume monitoring the existing uninstaller; it will not be launched again.'
                                   if monitor is not None else
                                   'Final Zero was interrupted and could not recover the uninstaller monitor. Its completion is unknown; refresh the saved queue, or restart Windows before reviewing a new removal queue.')
                queue['state'] = 'awaiting_completion' if monitor is not None else 'needs_review'
                queue['message'] = item['message']
                changed = True
            if changed:
                queue['owner'] = None
                self._write(queue)
            return deepcopy(queue)

    def prepare(self, entries):
        selected = [deepcopy(entry) for entry in entries]
        if not selected:
            raise ValueError('Choose at least one installed program.')
        identities = [program_identity(entry) for entry in selected]
        if len(set(identities)) != len(identities):
            raise ValueError('The same program registration was selected more than once.')
        self.snapshot()
        with cleanup_log_io._locked(self.path):
            previous = self._read()
            if previous and (previous.get('state') in {'running', 'awaiting_completion'} or
                             any(item['status'] in ACTIVE for item in previous['items'])):
                raise ValueError('An existing vendor uninstaller still needs monitoring. Resume it before starting another queue.')
            if previous and previous.get('boot') == _boot() and any(
                    item['status'] == 'interrupted' and item.get('process') for item in previous['items']):
                raise ValueError('A previous vendor process has an unknown result. Refresh its monitor record; if it cannot be recovered, restart Windows before preparing another queue.')
            if previous and previous.get('boot') == _boot() and any(
                    item['status'] == 'restart_required' for item in previous['items']):
                raise ValueError('A vendor uninstaller requires a Windows restart. Restart Windows, refresh Programs, then review a new removal queue for the remaining registrations.')
            for entry, identity in zip(selected, identities):
                fresh = self.registration_lookup(entry)
                if fresh is None or fresh.get('_unreadable_registration') or _review_signature(fresh) != _review_signature(entry):
                    raise ValueError('A selected program registration changed. Refresh Programs and review it again.')
            if previous:
                history = self.path.with_name(self.path.stem + '-history')
                history.mkdir(parents=True, exist_ok=True)
                destination = history / (previous['id'] + '.json')
                if destination.exists() and destination.read_bytes() != self.path.read_bytes():
                    raise ValueError('A previous removal journal already exists with different contents. It was preserved.')
                if not destination.exists():
                    with destination.open('xb') as stream:
                        stream.write(self.path.read_bytes())
                        stream.flush()
                        os.fsync(stream.fileno())
            queue = {'schema': 1, 'id': uuid4().hex, 'state': 'ready', 'message':
                     'Review the selected programs. Their official uninstallers run one at a time.',
                     'created_at': _now(), 'updated_at': _now(), 'boot': _boot(), 'owner': None, 'items': []}
            for entry in selected:
                queue['items'].append({'id': uuid4().hex, 'entry': entry, 'status': 'queued',
                    'message': 'Waiting for your confirmation.', 'exit_code': None,
                    'registration_present': True, 'process': None, 'started_at': None, 'finished_at': None})
            self._write(queue)
            return deepcopy(queue)

    def retry(self, item_ids):
        queue = self.snapshot()
        wanted = set(item_ids)
        entries = [item['entry'] for item in queue.get('items', []) if item['id'] in wanted and item['status'] in RETRYABLE]
        if not wanted or len(entries) != len(wanted):
            raise ValueError('Only unstarted, cancelled, failed or blocked items can be reviewed for retry. Inspect unknown results first.')
        return self.prepare(entries)

    @staticmethod
    def _cancel_pending(queue):
        for item in queue['items']:
            if item['status'] == 'queued':
                item.update(status='cancelled', message='Not started because the queue was stopped.', finished_at=_now())

    def run(self, cancel, progress=lambda value: None):
        if not self._run_lock.acquire(blocking=False):
            raise ValueError('This program queue is already running.')
        queue = None
        try:
            queue = self.snapshot()
            if not queue:
                raise ValueError('Review a program-removal queue first.')
            with cleanup_log_io._locked(self.path):
                queue = self._read()
                if _owner_alive(queue.get('owner')):
                    raise ValueError('Another Final Zero session is monitoring this queue.')
                if any(item['status'] == 'interrupted' for item in queue['items']):
                    raise ValueError('Refresh the saved queue to recover its monitor. If completion remains unknown, restart Windows, refresh Programs and review a fresh selection. The interrupted command will not be relaunched automatically.')
                queue.update(state='running', owner=_owner(), message='Running official uninstallers one at a time.')
                self._write(queue)
            for item in queue['items']:
                if item['status'] not in {'queued', 'awaiting_completion'}:
                    continue
                if cancel.is_set():
                    self._cancel_pending(queue)
                    queue.update(state='awaiting_completion' if item['status'] == 'awaiting_completion' else 'cancelled',
                                 message='Queue stopped. Existing vendor uninstallers are left running.')
                    break
                if item['status'] == 'queued':
                    fresh = self.registration_lookup(item['entry'])
                    if fresh is None:
                        item.update(status='blocked', registration_present=False,
                                    message='The registration disappeared after review. No uninstaller was started.', finished_at=_now())
                        self._save(queue)
                        continue
                    if fresh.get('_unreadable_registration') or _review_signature(fresh) != _review_signature(item['entry']):
                        item.update(status='blocked', message='The registration changed after review. Refresh and review it again.', finished_at=_now())
                        self._save(queue)
                        continue
                    item.update(status='starting', started_at=_now(), message='Preparing the reviewed official uninstaller.')
                    self._save(queue)  # Durable intent precedes process creation.
                    monitor = None
                    try:
                        monitor = self.launcher(deepcopy(fresh))
                        self._monitors[item['id']] = monitor
                        if hasattr(monitor, 'arm_watcher'):
                            monitor.arm_watcher(self.path.parent / 'program-monitor-custody')
                        item['process'] = deepcopy(monitor.record)
                        self._save(queue)  # Durable process identity precedes execution.
                        if cancel.is_set():
                            monitor.abort_before_start()
                            self._monitors.pop(item['id'], None)
                            item.update(status='cancelled', message='Stopped before the vendor uninstaller started.',
                                        finished_at=_now())
                            self._cancel_pending(queue)
                            queue.update(state='cancelled', message='Queue stopped before the vendor uninstaller started.')
                            self._save(queue)
                            break
                        monitor.start()
                    except Exception as error:
                        if monitor is not None and monitor.started:
                            item.update(status='awaiting_completion', message=f'Monitoring paused after launch: {error}. The vendor process was left running.')
                            queue.update(state='awaiting_completion', message=item['message'])
                            self._save(queue)
                            break
                        if monitor is not None:
                            monitor.abort_before_start()
                            self._monitors.pop(item['id'], None)
                        item.update(status='blocked', message=f'Uninstaller could not start: {error}', finished_at=_now())
                        self._save(queue)
                        continue
                else:
                    monitor = self._monitor(item)
                    if monitor is None:
                        item.update(status='interrupted', message='The earlier uninstaller monitor could not be recovered. Completion is unknown; refresh the saved queue, or restart Windows before reviewing a new removal queue.', finished_at=_now())
                        queue.update(state='needs_review', message=item['message'])
                        break
                item.update(status='running', message='The vendor uninstaller is running. Complete any prompts in its window.')
                self._save(queue)
                deadline = time.monotonic() + self.wait_limit
                previous_exit = item['process'].get('exit_code')
                while True:
                    state = monitor.poll()
                    item['process'] = deepcopy(monitor.record)
                    if state.get('exit_code') != previous_exit:
                        previous_exit = state.get('exit_code')
                        self._save(queue)
                    if state['complete']:
                        self._finish_item(item, state.get('exit_code'))
                        monitor.close()
                        self._monitors.pop(item['id'], None)
                        self._save(queue)
                        break
                    progress({'program_queue': deepcopy(queue), 'completed': False})
                    if cancel.is_set() or time.monotonic() >= deadline:
                        if cancel.is_set():
                            self._cancel_pending(queue)
                        item.update(status='awaiting_completion', message='Monitoring paused. The existing vendor uninstaller was left running; resume monitoring before continuing.')
                        queue.update(state='awaiting_completion', message=item['message'])
                        break
                    cancel.wait(self.poll_interval)
                if item['status'] == 'awaiting_completion':
                    break
                if item['status'] in {'restart_required', 'needs_review', 'interrupted'}:
                    self._cancel_pending(queue)
                    queue.update(state='needs_review', message=item['message'])
                    break
                progress({'program_queue': deepcopy(queue), 'completed': False})
            if queue['state'] == 'running':
                queue['state'] = 'completed'
                queue['message'] = 'Queue finished. Review each result and any remaining program data.'
            queue['owner'] = None
            self._save(queue)
            rows = self.inventory()
            progress({'program_queue': deepcopy(queue), 'completed': True})
            return {'queue': deepcopy(queue), 'rows': rows, 'message': queue['message']}
        except Exception:
            if queue:
                queue['owner'] = None
                for item in queue['items']:
                    if item['status'] in {'starting', 'running'}:
                        item.update(status='awaiting_completion' if item.get('process') else 'interrupted',
                                    message='Monitoring stopped unexpectedly. Review this result before proceeding.')
                queue['state'] = 'awaiting_completion' if any(i['status'] in ACTIVE for i in queue['items']) else 'needs_review'
                try:
                    self._save(queue)
                except OSError:
                    pass  # Preserve the last durable journal; never start another item.
            raise
        finally:
            self._run_lock.release()

    def _finish_item(self, item, code):
        present = self.registration_lookup(item['entry']) is not None
        item.update(exit_code=code, registration_present=present, finished_at=_now())
        if code in (1641, 3010):
            item.update(status='restart_required', message='The vendor reported that a restart is required. Remaining items were not started; restart Windows yourself before reviewing the next queue.')
        elif code == 1602:
            item.update(status='cancelled', message='The vendor reported cancellation. Review Programs before retrying.')
        elif code == 1618:
            item.update(status='needs_review', message='Windows Installer reports another installation is running. Wait for it to finish before reviewing this queue again.')
        elif code is None:
            item.update(status='needs_review', message='The process family ended, but its exit result could not be recovered. Review Programs; no completion is assumed.')
        elif code != 0:
            item.update(status='failed', message=f'The vendor uninstaller returned exit code {code}. Review its result before retrying.')
        elif present:
            item.update(status='needs_review', message='The uninstaller exited successfully, but the program registration remains. Review it before starting another removal.')
        else:
            item.update(status='success', message='The uninstaller finished and its registration is gone. Review possible leftovers separately; full removal is not assumed.')


def run_job_monitor(descriptor_path):
    """Hold job/root handles and persist completion independently of the GUI.

    This helper never starts a new command from its JSON input. It can only
    resume the reviewed, already-created suspended process in the named job.
    """
    import win32api
    import win32event
    import win32job
    import win32process
    descriptor = Path(descriptor_path).resolve(strict=True)
    request = json.loads(descriptor.read_text(encoding='utf-8'))
    record = request.get('record', {})
    if (request.get('schema') != 1 or record.get('monitor_path') != str(descriptor) or
            not re.fullmatch(r'Local\\Final Zero\.ProgramUninstall\.[a-f0-9]{32}', str(record.get('job_name', '')))):
        raise ValueError('The uninstaller monitor request is invalid.')
    state_path = _watch_file(record, '.state.json')
    job = process = thread = None
    started = verified_suspended = False
    try:
        job = win32job.OpenJobObject(0x4, False, record['job_name'])
        process = win32api.OpenProcess(0x1000 | 0x100000 | 0x1, False, int(record['pid']))
        if (win32process.GetProcessTimes(process)['CreationTime'].timestamp() != record['created'] or
                not win32job.IsProcessInJob(process, job)):
            raise ValueError('The uninstaller process identity no longer matches its job.')
        thread = win32api.OpenThread(0x2 | 0x40, False, int(record['tid']))
        # OpenThread can encounter a recycled ID; verify the owning process.
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetProcessIdOfThread.argtypes = [wintypes.HANDLE]
        kernel.GetProcessIdOfThread.restype = wintypes.DWORD
        if kernel.GetProcessIdOfThread(int(thread)) != record['pid']:
            raise ValueError('The suspended uninstaller thread identity changed.')
        verified_suspended = True
        _atomic_json(state_path, {'job_name': record['job_name'], 'ready': True, 'started': False})
        deadline = time.monotonic() + 60
        start_path = _watch_file(record, '.start.json')
        while not start_path.exists():
            if not _owner_alive(request.get('owner')) or time.monotonic() >= deadline:
                # No start request was committed; this is still our suspended
                # process. It has not executed vendor code or changed the host.
                win32api.TerminateProcess(process, 1)
                return 1
            if win32event.WaitForSingleObject(process, 0) == 0:
                return 1
            time.sleep(.05)
        if json.loads(start_path.read_text(encoding='utf-8')).get('job_name') != record['job_name']:
            raise ValueError('The uninstaller start request changed.')
        win32process.ResumeThread(thread)
        started = True
        thread.Close()
        thread = None
        _atomic_json(state_path, {'job_name': record['job_name'], 'ready': True, 'started': True})
        while win32job.QueryInformationJobObject(job, win32job.JobObjectBasicAccountingInformation)['ActiveProcesses']:
            time.sleep(.1)
        code = win32process.GetExitCodeProcess(process)
        _atomic_json(_watch_file(record, '.result.json'),
                     dict(record, complete=True, exit_code=code, completed_at=_now()))
        return 0
    except Exception as error:
        if process is not None and verified_suspended and not started:
            win32api.TerminateProcess(process, 1)
        _atomic_json(state_path, {'job_name': record.get('job_name'), 'error': str(error), 'started': started})
        return 1
    finally:
        for handle in (thread, process, job):
            if handle is not None:
                handle.Close()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--job-monitor', required=True, type=Path)
    raise SystemExit(run_job_monitor(parser.parse_args().job_monitor))
