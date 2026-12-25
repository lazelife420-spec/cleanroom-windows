"""Reviewed Windows service changes using held SCM handles and durable records."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import threading
import time
from uuid import uuid4

import psutil

from foundry_monitor.backend import windows_critical_process
from foundry_monitor.profile import action_journal_path


STATES = {1: 'Stopped', 2: 'Starting', 3: 'Stopping', 4: 'Running',
          5: 'Continuing', 6: 'Pausing', 7: 'Paused'}
PROTECTED = frozenset(name.casefold() for name in (
    'RpcSs', 'RpcEptMapper', 'DcomLaunch', 'SamSs', 'LSM', 'Power',
    'PlugPlay', 'BrokerInfrastructure', 'SecurityHealthService', 'WinDefend'))


def default_journal():
    return action_journal_path()


def fingerprint(name, config):
    # Full configuration is compared in memory but never written to the journal.
    encoded = json.dumps([name.casefold(), list(config)], sort_keys=True, default=str).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


class WindowsServiceController:
    @contextmanager
    def open(self, name, action=None):
        import win32service as api
        access = api.SERVICE_QUERY_CONFIG | api.SERVICE_QUERY_STATUS | api.SERVICE_ENUMERATE_DEPENDENTS
        if action in ('start', 'restart'):
            access |= api.SERVICE_START
        if action in ('stop', 'restart'):
            access |= api.SERVICE_STOP
        manager = api.OpenSCManager(None, None, api.SC_MANAGER_CONNECT)
        handle = None
        try:
            handle = api.OpenService(manager, name, access)
            yield _ServiceHandle(api, handle, name)
        finally:
            if handle is not None:
                api.CloseServiceHandle(handle)
            api.CloseServiceHandle(manager)


class _ServiceHandle:
    def __init__(self, api, handle, name):
        self.api, self.handle, self.name = api, handle, name

    def snapshot(self):
        config = self.api.QueryServiceConfig(self.handle)
        status = self.api.QueryServiceStatusEx(self.handle)
        dependents = self.api.EnumDependentServices(self.handle, self.api.SERVICE_ACTIVE)
        pid = int(status['ProcessId'])
        try:
            created = psutil.Process(pid).create_time() if pid > 4 else None
        except (psutil.Error, OSError):
            created = None
        return {'name': self.name, 'fingerprint': fingerprint(self.name, config),
                'display_name': config[8], 'service_type': int(config[0]),
                'start_type': int(config[1]), 'binary': config[3],
                'dependencies': list(config[6] or []), 'account': config[7],
                'state': int(status['CurrentState']), 'pid': pid, 'created': created,
                'controls': int(status['ControlsAccepted']),
                'active_dependents': [str(item[0]) for item in dependents]}

    def status(self):
        return self.api.QueryServiceStatusEx(self.handle)

    def start(self):
        self.api.StartService(self.handle, None)

    def stop(self):
        self.api.ControlService(self.handle, self.api.SERVICE_CONTROL_STOP)


def review_service(name, *, controller=None):
    if not name or '\x00' in str(name):
        raise ValueError('A valid service name is required.')
    controller = controller or WindowsServiceController()
    with controller.open(name) as handle:
        row = handle.snapshot()
    # Binary arguments are intentionally absent from the review/UI result.
    from foundry_monitor.system_tools import executable_target
    row['target'] = executable_target(row.pop('binary', ''))
    row['state_name'] = STATES.get(row['state'], f'State {row["state"]}')
    row['protected'] = name.casefold() in PROTECTED or bool(row['service_type'] & 0xB)
    row['allowed'] = []
    if not row['protected']:
        if row['state'] == 1 and row['start_type'] != 4:
            row['allowed'].append('start')
        if row['state'] == 4 and row['controls'] & 1 and not row['active_dependents']:
            row['allowed'].extend(('stop', 'restart'))
    return row


def _assert_reviewed(reviewed, fresh):
    for field in ('name', 'fingerprint', 'state', 'pid', 'created'):
        if reviewed.get(field) != fresh.get(field):
            raise ValueError('The service configuration or running instance changed. Refresh and review it again.')


def recorded_service_action(reviewed, action, *, journal=None, controller=None,
                            critical_check=windows_critical_process, cancel=None,
                            timeout=30, clock=time.monotonic, sleep=time.sleep):
    if action not in ('start', 'stop', 'restart'):
        raise ValueError('Unsupported service action.')
    controller = controller or WindowsServiceController()
    cancel = cancel or threading.Event()
    if not 0 < timeout <= 120:
        raise ValueError('Service wait must be bounded to 120 seconds.')
    name = str(reviewed.get('name', ''))
    if not name or name.casefold() in PROTECTED or reviewed.get('service_type', 0) & 0xB:
        raise ValueError('Essential services and drivers cannot be changed here.')
    if action not in reviewed.get('allowed', []):
        raise ValueError('This action was not available in the reviewed service state.')
    from filelock import FileLock
    path = Path(journal or default_journal())
    path.parent.mkdir(parents=True, exist_ok=True)
    event = {'id': uuid4().hex, 'kind': 'service', 'service': name, 'action': action,
             'review_fingerprint': reviewed['fingerprint'], 'reviewed_pid': reviewed.get('pid'),
             'reviewed_process_created': reviewed.get('created')}

    def append(state, **extra):
        with FileLock(str(path) + '.lock', timeout=5):
            with path.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(dict(event, state=state,
                    at=datetime.now(timezone.utc).isoformat(), **extra)) + '\n')
                stream.flush()
                os.fsync(stream.fileno())

    def wait_for(handle, wanted):
        deadline = clock() + timeout
        while True:
            status = handle.status()
            if int(status['CurrentState']) == wanted:
                return True
            if cancel.is_set() or clock() >= deadline:
                return False
            sleep(0.1)

    result = None
    with controller.open(name, action) as handle:
        fresh = handle.snapshot()
        _assert_reviewed(reviewed, fresh)
        if action in ('stop', 'restart'):
            if fresh['active_dependents']:
                raise ValueError('Running services depend on this service: ' + ', '.join(fresh['active_dependents'])
                                 + '. No dependent services were stopped.')
            if fresh['pid'] <= 4 or not fresh.get('created') or critical_check(fresh['pid']) is not False:
                raise ValueError('The service process is critical or its critical status could not be verified.')
        if cancel.is_set():
            return {'state': 'cancelled', 'message': 'Cancelled before any service change.'}
        append('requested')
        # Keep the same SCM handle and recheck immediately after durable intent.
        steps = []
        try:
            _assert_reviewed(reviewed, handle.snapshot())
            if action in ('stop', 'restart'):
                handle.stop()
                steps.append('stop')
                stopped = wait_for(handle, 1)
                if not stopped:
                    result = {'state': 'requested', 'message': 'Stop requested; Windows has not confirmed a stopped state.'}
                elif action == 'stop' or cancel.is_set():
                    result = {'state': 'stopped', 'message': 'Windows confirmed the service stopped.'}
            if result is None:
                if cancel.is_set():
                    result = {'state': 'cancelled', 'message': 'Cancelled before starting the service.'}
                else:
                    current = handle.snapshot()
                    if current['fingerprint'] != reviewed['fingerprint']:
                        raise ValueError('Service configuration changed before start. The service was not restarted.')
                    handle.start()
                    steps.append('start')
                    running = wait_for(handle, 4)
                    result = {'state': 'running' if running else 'requested',
                              'message': 'Windows confirmed the service is running.' if running else
                                         'Start requested; Windows has not confirmed a running state.'}
        except Exception as error:
            try:
                append('failed', error_type=type(error).__name__, requests_sent=steps)
            except Exception:
                pass
            if steps:
                raise RuntimeError('Service action failed after requesting ' + ', '.join(steps)
                    + '. Earlier requests are not rolled back. Refresh the service state before trying again. '
                    + str(error)) from error
            raise
    try:
        append(result['state'])
    except Exception:
        result['record_warning'] = True
        result['message'] += ' The final activity record could not be saved.'
    return result
