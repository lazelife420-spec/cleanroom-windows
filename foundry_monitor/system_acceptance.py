"""Real Monitor service acceptance restricted to the prepared disposable guest."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import threading
import time
from uuid import uuid4


def service_fixture_main(name):
    # This is an inert SCM fixture, never a general service-management entry.
    if not re.fullmatch(r'FoundryMonitorAcceptance-[0-9a-f]{32}', name):
        raise PermissionError('Only the uniquely named Sandbox service fixture is accepted.')
    import ctypes
    from ctypes import wintypes
    if sys.platform != 'win32' or not getattr(sys, 'frozen', False):
        raise PermissionError('The packaged Windows fixture is required.')
    user = ctypes.create_unicode_buffer(257)
    length = wintypes.DWORD(len(user))
    if not ctypes.windll.advapi32.GetUserNameW(user, ctypes.byref(length)) or user.value.casefold() != 'local service':
        raise PermissionError('This inert fixture only runs under its dedicated LocalService token.')
    marker = json.loads((Path('C:/FinalZeroAcceptance') / name / 'fixture.json').read_text(encoding='utf-8'))
    if (marker.get('guest_manifest_kind') != 'cleanroom-windows-sandbox-acceptance' or
            marker.get('kind') != 'foundry-monitor-inert-service-fixture' or marker.get('service') != name or
            Path(marker.get('executable', '')).resolve() != Path(sys.executable).resolve()):
        raise PermissionError('The prepared guest fixture record is required.')
    api = ctypes.WinDLL('advapi32', use_last_error=True)
    class Status(ctypes.Structure):
        _fields_ = [(field, wintypes.DWORD) for field in ('service_type', 'state', 'accepted',
            'win32_exit', 'service_exit', 'checkpoint', 'wait_hint')]
    callback_type = ctypes.WINFUNCTYPE(wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                     wintypes.LPVOID, wintypes.LPVOID)
    main_type = ctypes.WINFUNCTYPE(None, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR))
    class Table(ctypes.Structure):
        _fields_ = [('name', wintypes.LPWSTR), ('main', main_type)]
    api.RegisterServiceCtrlHandlerExW.argtypes = [wintypes.LPCWSTR, callback_type, wintypes.LPVOID]
    api.RegisterServiceCtrlHandlerExW.restype = wintypes.HANDLE
    api.SetServiceStatus.argtypes = [wintypes.HANDLE, ctypes.POINTER(Status)]
    api.SetServiceStatus.restype = wintypes.BOOL
    api.StartServiceCtrlDispatcherW.argtypes = [ctypes.POINTER(Table)]
    api.StartServiceCtrlDispatcherW.restype = wintypes.BOOL
    stop = threading.Event()
    handle = [None]
    def update(state):
        value = Status(16, state, 1 if state == 4 else 0, 0, 0, 0, 2000 if state in (2, 3) else 0)
        api.SetServiceStatus(handle[0], ctypes.byref(value))
    @callback_type
    def control(code, event, data, context):
        if code == 1:
            update(3)
            stop.set()
        return 0
    @main_type
    def entry(argc, argv):
        handle[0] = api.RegisterServiceCtrlHandlerExW(name, control, None)
        if not handle[0]:
            return
        update(4)
        stop.wait(90)
        update(1)
    table = (Table * 2)(Table(name, entry), Table(None, main_type()))
    return 0 if api.StartServiceCtrlDispatcherW(table) else 1


def run_system_acceptance(report_path):
    from foundry_monitor.acceptance_guard import sandbox_manifest
    root, report_path = sandbox_manifest(report_path)
    # The guard precedes files, handles, registry/service creation or mutations.
    import win32service as api
    from foundry_monitor.service_control import review_service, recorded_service_action
    from foundry_monitor import system_tools
    name = 'FoundryMonitorAcceptance-' + uuid4().hex
    workspace = root / name
    workspace.mkdir()
    report = {'ok': False, 'checks': [], 'error': '',
              'scope': 'Real disposable Windows service and read-only system inspection in prepared Sandbox only.'}
    def write():
        report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    def check(label, condition):
        report['checks'].append({'name': label, 'passed': bool(condition)})
        write()
        if not condition:
            raise RuntimeError(label)
    manager = handle = None
    created = False
    try:
        if not getattr(sys, 'frozen', False):
            raise RuntimeError('This guest acceptance requires the packaged Monitor executable.')
        manager = api.OpenSCManager(None, None, api.SC_MANAGER_CREATE_SERVICE | api.SC_MANAGER_CONNECT)
        (workspace / 'fixture.json').write_text(json.dumps({'kind': 'foundry-monitor-inert-service-fixture',
            'service': name, 'executable': sys.executable,
            'guest_manifest_kind': 'cleanroom-windows-sandbox-acceptance'}), encoding='utf-8')
        command = f'"{sys.executable}" --acceptance-service {name}'
        handle = api.CreateService(manager, name, name, api.SERVICE_ALL_ACCESS,
            api.SERVICE_WIN32_OWN_PROCESS, api.SERVICE_DEMAND_START, api.SERVICE_ERROR_NORMAL,
            command, None, 0, None, 'NT AUTHORITY\\LocalService', None)
        created = True
        review = review_service(name)
        check('owned_service_created_stopped', review['state'] == 1 and review['allowed'] == ['start'])
        journal = workspace / 'actions.jsonl'
        started = recorded_service_action(review, 'start', journal=journal)
        check('owned_service_started', started['state'] == 'running')
        live = review_service(name)
        check('owned_service_process_identity_available', live['pid'] > 4 and bool(live['created']))
        restarted = recorded_service_action(live, 'restart', journal=journal)
        check('owned_service_restarted', restarted['state'] == 'running')
        current = review_service(name)
        check('restart_has_new_process_generation', (current['pid'], current['created']) != (live['pid'], live['created']))
        try:
            recorded_service_action(live, 'stop', journal=journal)
        except ValueError:
            stale_refused = True
        else:
            stale_refused = False
        check('stale_review_refused', stale_refused and review_service(name)['state'] == 4)
        stopped = recorded_service_action(current, 'stop', journal=journal)
        check('owned_service_stopped', stopped['state'] == 'stopped')
        records = [json.loads(line) for line in journal.read_text(encoding='utf-8').splitlines()]
        check('durable_service_action_records', len(records) == 6 and all(r['service'] == name for r in records))
        for key, operation in [('services', system_tools.service_inventory), ('drivers', system_tools.driver_inventory),
            ('adapters', system_tools.network_adapters), ('sessions', system_tools.session_inventory),
            ('users', system_tools.user_inventory), ('windows', system_tools.windows_inventory),
            ('system', system_tools.system_information)]:
            data = operation(threading.Event())
            check('read_only_' + key + '_available', bool(data['rows']))
        report['ok'] = True
    except Exception as error:
        report['error'] = f'{type(error).__name__}: {error}'
    finally:
        if handle is not None:
            try:
                if api.QueryServiceStatusEx(handle)['CurrentState'] != api.SERVICE_STOPPED:
                    api.ControlService(handle, api.SERVICE_CONTROL_STOP)
                    until = time.monotonic() + 15
                    while time.monotonic() < until and api.QueryServiceStatusEx(handle)['CurrentState'] != api.SERVICE_STOPPED:
                        time.sleep(0.1)
                if created:
                    api.DeleteService(handle)
            except Exception as error:
                report['ok'] = False
                report['cleanup_error'] = type(error).__name__
            api.CloseServiceHandle(handle)
        if manager is not None:
            api.CloseServiceHandle(manager)
        write()
    return 0 if report['ok'] else 1
