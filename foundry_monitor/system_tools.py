"""Bounded Windows system inspection. No memory, environment or secret-store reads."""
from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import platform
import re
import socket
import threading
import time

import psutil


def display_text(value):
    text = str(value or '')
    return re.sub(r'https?://pf-mcp-gateway[^\s/"\']*\.workers\.dev/[^\s"\']*',
                  '[private gateway URL]', text, flags=re.IGNORECASE)


def executable_target(command):
    """Return only the executable target. Arguments are never displayed/exported."""
    command = str(command or '').strip()
    if command.startswith('"'):
        target = command[1:].split('"', 1)[0]
    else:
        match = re.match(r'(.+?\.(?:exe|com|sys|dll|bat|cmd))(?=\s|$)', command, re.IGNORECASE)
        target = match.group(1) if match else command.split(' ', 1)[0]
    if '://' in target:
        return '[URL target omitted]'
    return display_text(target)


def result(rows, warnings=(), **extra):
    return {'rows': rows, 'warnings': list(warnings), 'partial': bool(warnings),
            'sampled_at': time.time(), **extra}


def service_inventory(cancel=None):
    from foundry_monitor.backend import services
    data = services()
    rows = []
    for item in data['rows']:
        rows.append({'name': item['name'], 'display_name': item.get('display_name') or 'Unavailable',
                     'state': item.get('status') or 'Unavailable', 'startup': item.get('start_type') or 'Unavailable',
                     'pid': item.get('pid'), 'target': executable_target(item.get('binpath')),
                     'account': item.get('username') or 'Unavailable',
                     'unavailable_fields': ', '.join(item.get('unavailable_fields', []))})
    warnings = [data['error']] if data.get('error') else []
    if data.get('unavailable'):
        warnings.append(f"{data['unavailable']} services have unavailable fields.")
    return result(rows, warnings)


def driver_inventory(cancel=None, limit=5000):
    import win32service as api
    cancel = cancel or threading.Event()
    manager = api.OpenSCManager(None, None, api.SC_MANAGER_ENUMERATE_SERVICE | api.SC_MANAGER_CONNECT)
    rows, warnings = [], []
    try:
        for name, display, state in api.EnumServicesStatus(manager, api.SERVICE_DRIVER, api.SERVICE_STATE_ALL):
            if cancel.is_set() or len(rows) >= limit:
                warnings.append('Driver inventory stopped before completion.')
                break
            row = {'name': name, 'display_name': display, 'state': {1: 'Stopped', 4: 'Running'}.get(state[1], str(state[1])),
                   'startup': 'Unavailable', 'target': 'Unavailable'}
            handle = None
            try:
                handle = api.OpenService(manager, name, api.SERVICE_QUERY_CONFIG)
                cfg = api.QueryServiceConfig(handle)
                row.update(startup={0: 'Boot', 1: 'System', 2: 'Automatic', 3: 'Manual', 4: 'Disabled'}.get(cfg[1], str(cfg[1])),
                           target=executable_target(cfg[3]))
            except Exception:
                row['unavailable'] = 'Configuration access unavailable'
            finally:
                if handle is not None:
                    api.CloseServiceHandle(handle)
            rows.append(row)
    finally:
        api.CloseServiceHandle(manager)
    denied = sum(bool(row.get('unavailable')) for row in rows)
    if denied:
        warnings.append(f'{denied} driver configurations were unavailable.')
    return result(rows, warnings)


def network_connections(cancel=None, provider=psutil, limit=20_000):
    rows, warnings = [], []
    try:
        connections = provider.net_connections(kind='inet')
    except (psutil.Error, OSError) as error:
        return result([], [f'Network connection inventory unavailable: {type(error).__name__}'])
    def address(value):
        if not value:
            return ''
        host = f'[{value.ip}]' if ':' in value.ip else value.ip
        return f'{host}:{value.port}'
    for item in connections:
        if (cancel is not None and cancel.is_set()) or len(rows) >= limit:
            warnings.append('Connection inventory stopped before completion.')
            break
        rows.append({'name': address(item.laddr), 'local': address(item.laddr), 'remote': address(item.raddr),
                     'protocol': 'TCP' if item.type == socket.SOCK_STREAM else 'UDP',
                     'family': 'IPv6' if item.family == socket.AF_INET6 else 'IPv4',
                     'state': item.status, 'pid': item.pid})
    return result(rows, warnings, scope='Read-only socket snapshot; connections may change immediately after sampling.')


def network_adapters(cancel=None, provider=psutil):
    addresses, states, counters = provider.net_if_addrs(), provider.net_if_stats(), provider.net_io_counters(pernic=True)
    rows = []
    for name in sorted(set(addresses) | set(states)):
        state, counter = states.get(name), counters.get(name)
        values = addresses.get(name, [])
        rows.append({'name': name, 'state': 'Up' if state and state.isup else 'Down / unavailable',
            'speed_mbps': state.speed if state else None, 'mtu': state.mtu if state else None,
            'addresses': ', '.join(a.address for a in values if a.family in (socket.AF_INET, socket.AF_INET6)),
            'sent': counter.bytes_sent if counter else None, 'received': counter.bytes_recv if counter else None,
            'errors': counter.errin + counter.errout if counter else None})
    return result(rows)


def session_inventory(cancel=None):
    import win32ts as api
    states = {0: 'Active', 1: 'Connected', 2: 'Connect query', 3: 'Shadow', 4: 'Disconnected',
              5: 'Idle', 6: 'Listen', 7: 'Reset', 8: 'Down', 9: 'Initializing'}
    rows, warnings = [], []
    for entry in api.WTSEnumerateSessions(api.WTS_CURRENT_SERVER_HANDLE, 1, 0):
        identifier = entry['SessionId']
        row = {'name': entry['WinStationName'] or f'Session {identifier}', 'session_id': identifier,
               'state': states.get(entry['State'], str(entry['State']))}
        for key, info in [('user', api.WTSUserName), ('domain', api.WTSDomainName), ('client', api.WTSClientName)]:
            try:
                row[key] = display_text(api.WTSQuerySessionInformation(api.WTS_CURRENT_SERVER_HANDLE, identifier, info))
            except Exception:
                row[key] = 'Unavailable'
                warnings.append(f'Session {identifier}: {key} unavailable.')
        rows.append(row)
    return result(rows, warnings)


def user_inventory(cancel=None, limit=1000):
    import win32net
    import win32netcon
    import win32security
    rows, warnings, resume = [], [], 0
    while True:
        entries, _, resume = win32net.NetUserEnum(None, 0, win32netcon.FILTER_NORMAL_ACCOUNT, resume)
        for entry in entries:
            if len(rows) >= limit or (cancel is not None and cancel.is_set()):
                return result(rows, warnings + ['User inventory stopped before completion.'])
            name = entry['name']
            row = {'name': name, 'full_name': '', 'state': 'Unavailable', 'sid': ''}
            try:
                info = win32net.NetUserGetInfo(None, name, 20)
                sid, _, _ = win32security.LookupAccountName(None, name)
                row.update(full_name=display_text(info.get('full_name')), state='Disabled' if info['flags'] & 2 else 'Enabled',
                           sid=win32security.ConvertSidToStringSid(sid))
            except Exception:
                warnings.append(f'Account details unavailable: {name}')
            rows.append(row)
        if not resume:
            break
    return result(rows, warnings, scope='Local user accounts only; no passwords or credentials queried.')


def autorun_inventory(cancel=None, limit=5000):
    import winreg
    rows, warnings, seen = [], [], set()
    for hive_name, hive in [('Current user', winreg.HKEY_CURRENT_USER), ('Machine', winreg.HKEY_LOCAL_MACHINE)]:
        for view_name, view in [('64-bit', winreg.KEY_WOW64_64KEY), ('32-bit', winreg.KEY_WOW64_32KEY)]:
            for suffix in ('Run', 'RunOnce'):
                path = r'Software\Microsoft\Windows\CurrentVersion' + '\\' + suffix
                try:
                    with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view) as key:
                        for i in range(winreg.QueryInfoKey(key)[1]):
                            name, command, _ = winreg.EnumValue(key, i)
                            identity = (hive_name, path, name, str(command))
                            if identity in seen:
                                continue
                            seen.add(identity)
                            rows.append({'name': name, 'source': f'{hive_name} {view_name} {suffix}',
                                         'target': executable_target(command), 'state': 'Registered',
                                         'location': hive_name + '\\' + path})
                except FileNotFoundError:
                    pass
                except OSError:
                    warnings.append(f'{hive_name} {view_name} {suffix} unavailable.')
    for scope, base in [('Current user', os.environ.get('APPDATA')), ('All users', os.environ.get('PROGRAMDATA'))]:
        if not base:
            continue
        folder = Path(base) / 'Microsoft/Windows/Start Menu/Programs/Startup'
        try:
            for child in folder.iterdir():
                if child.is_file():
                    rows.append({'name': child.name, 'source': scope + ' Startup folder', 'target': str(child),
                                 'state': 'Present', 'location': str(folder)})
        except FileNotFoundError:
            pass
        except OSError:
            warnings.append(scope + ' Startup folder unavailable.')
    try:
        import pythoncom
        from win32com.client import Dispatch
        pythoncom.CoInitialize()
        scheduler = folder = task = definition = None
        pending = []
        try:
            scheduler = Dispatch('Schedule.Service')
            scheduler.Connect()
            pending = [scheduler.GetFolder('\\')]
            inspected = 0
            while pending and inspected < limit and not (cancel is not None and cancel.is_set()):
                folder = pending.pop()
                try:
                    pending.extend(list(folder.GetFolders(0)))
                    for task in folder.GetTasks(1):
                        inspected += 1
                        definition = task.Definition
                        triggers = [int(t.Type) for t in definition.Triggers]
                        if 8 not in triggers and 9 not in triggers:
                            continue
                        targets = [executable_target(a.Path) for a in definition.Actions if int(a.Type) == 0]
                        rows.append({'name': task.Name, 'source': 'Boot/logon task', 'target': '; '.join(targets),
                                     'state': 'Enabled' if task.Enabled else 'Disabled', 'location': task.Path})
                except Exception:
                    warnings.append('One scheduled-task folder or definition was unavailable.')
            if pending:
                warnings.append('Scheduled-task inventory stopped before completion.')
        finally:
            pending.clear()
            scheduler = folder = task = definition = None
            pythoncom.CoUninitialize()
    except Exception as error:
        warnings.append('Scheduled-task inventory unavailable: ' + type(error).__name__)
    return result(rows[:limit], warnings, scope='Run/RunOnce, Startup folders and boot/logon tasks. Targets only; arguments are omitted. Management remains in Windows or Final Zero.')


EVENT_LABELS = {41: 'Unexpected restart / power interruption', 1074: 'Planned shutdown or restart',
                6005: 'Event log started', 6006: 'Event log stopped', 6008: 'Unexpected shutdown',
                7031: 'Service terminated unexpectedly', 7034: 'Service terminated unexpectedly',
                7036: 'Service state changed', 7040: 'Service startup type changed', 7045: 'Service installed',
                12: 'Operating system started', 13: 'Operating system shutdown', 1: 'System time or platform event'}


def machine_journal(cancel=None, limit=500):
    import win32evtlog as api
    handle = api.OpenEventLog(None, 'System')
    rows, warnings, inspected = [], [], 0
    try:
        while len(rows) < limit and inspected < 5000 and not (cancel is not None and cancel.is_set()):
            events = api.ReadEventLog(handle, api.EVENTLOG_BACKWARDS_READ | api.EVENTLOG_SEQUENTIAL_READ, 0)
            if not events:
                break
            for event in events:
                inspected += 1
                identifier = int(event.EventID) & 0xFFFF
                if identifier not in EVENT_LABELS:
                    continue
                rows.append({'name': EVENT_LABELS[identifier], 'event_id': identifier,
                    'when': event.TimeGenerated.isoformat(), 'source': display_text(event.SourceName),
                    'kind': {1: 'Error', 2: 'Warning', 4: 'Information'}.get(event.EventType, 'Event'),
                    'record': int(event.RecordNumber)})
                if len(rows) >= limit:
                    break
    finally:
        api.CloseEventLog(handle)
    if inspected >= 5000 or (cancel is not None and cancel.is_set()):
        warnings.append('The bounded journal search stopped before the end of the System log.')
    return result(rows, warnings, scope='Selected System event metadata only; Security logs and arbitrary event messages are not read.')


def windows_inventory(cancel=None, limit=10_000):
    import win32gui
    import win32process
    rows = []
    def add(handle, _):
        if len(rows) >= limit or (cancel is not None and cancel.is_set()):
            return False
        try:
            thread, pid = win32process.GetWindowThreadProcessId(handle)
            title = display_text(win32gui.GetWindowText(handle))
            rectangle = win32gui.GetWindowRect(handle)
            rows.append({'name': title or '(untitled window)', 'window': f'0x{handle:X}', 'handle': handle,
                         'pid': pid, 'thread': thread, 'class': win32gui.GetClassName(handle),
                         'state': 'Visible' if win32gui.IsWindowVisible(handle) else 'Hidden',
                         'rectangle': ', '.join(str(v) for v in rectangle)})
        except Exception:
            pass  # A window may disappear during enumeration.
        return True
    try:
        win32gui.EnumWindows(add, None)
    except Exception:
        if not (len(rows) >= limit or (cancel is not None and cancel.is_set())):
            raise
    return result(rows, ['Window enumeration stopped early.'] if len(rows) >= limit else [])


def window_under_pointer():
    import win32gui
    import win32process
    handle = win32gui.WindowFromPoint(win32gui.GetCursorPos())
    handle = win32gui.GetAncestor(handle, 2) or handle
    _, pid = win32process.GetWindowThreadProcessId(handle)
    return {'pid': pid, 'handle': handle, 'name': display_text(win32gui.GetWindowText(handle))}


def system_information(cancel=None):
    rows, warnings = [], []
    def add(category, name, value):
        rows.append({'name': name, 'category': category, 'value': display_text(value)})
    add('Operating system', 'Windows', platform.platform())
    add('Operating system', 'Architecture', platform.machine())
    add('Operating system', 'Boot time', datetime.fromtimestamp(psutil.boot_time()).isoformat(timespec='seconds'))
    add('CPU', 'Physical cores', psutil.cpu_count(logical=False))
    add('CPU', 'Logical processors', psutil.cpu_count())
    add('Memory', 'Installed bytes', psutil.virtual_memory().total)
    try:
        import pythoncom
        from win32com.client import GetObject
        pythoncom.CoInitialize()
        wmi = instance = None
        try:
            wmi = GetObject(r'winmgmts:{impersonationLevel=impersonate}!\\.\root\cimv2')
            for category, query, fields in [
                ('Hardware', 'SELECT Manufacturer,Model FROM Win32_ComputerSystem', ['Manufacturer', 'Model']),
                ('CPU', 'SELECT Name,MaxClockSpeed,AddressWidth FROM Win32_Processor', ['Name', 'MaxClockSpeed', 'AddressWidth']),
                ('Firmware', 'SELECT Manufacturer,SMBIOSBIOSVersion FROM Win32_BIOS', ['Manufacturer', 'SMBIOSBIOSVersion']),
                ('Graphics', 'SELECT Name,DriverVersion,AdapterRAM FROM Win32_VideoController', ['Name', 'DriverVersion', 'AdapterRAM']),
                ('Mainboard', 'SELECT Manufacturer,Product FROM Win32_BaseBoard', ['Manufacturer', 'Product']),
            ]:
                try:
                    for instance in wmi.ExecQuery(query):
                        for field in fields:
                            add(category, field, getattr(instance, field, 'Unavailable'))
                except Exception:
                    warnings.append(category + ' details unavailable.')
        finally:
            wmi = instance = None
            pythoncom.CoUninitialize()
    except Exception as error:
        warnings.append('Hardware inventory unavailable: ' + type(error).__name__)
    try:
        import win32api
        for monitor, _, rectangle in win32api.EnumDisplayMonitors():
            info = win32api.GetMonitorInfo(monitor)
            add('Displays', info['Device'], f'{rectangle}; primary={bool(info["Flags"] & 1)}')
    except Exception:
        warnings.append('Display layout unavailable.')
    for disk in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(disk.mountpoint)
            add('Storage', disk.device, f'{disk.fstype}; total {usage.total:,} B; free {usage.free:,} B')
        except OSError:
            warnings.append('A storage volume was unavailable.')
    return result(rows, warnings, scope='Hardware/OS metadata only; no product keys, environment values or firmware serial numbers.')


def update_history(cancel=None, limit=100):
    scope = 'Cached Windows Update history only. No online scan, download or installation is requested.'
    try:
        import pythoncom
        from win32com.client import Dispatch
    except ImportError:
        return result([], ['Cached Windows Update history is unavailable: Windows COM support is not installed.'],
                      unavailable=1, scope=scope)
    rows, warnings = [], []
    initialized = False
    searcher = item = None
    try:
        pythoncom.CoInitialize()
        initialized = True
        searcher = Dispatch('Microsoft.Update.Session').CreateUpdateSearcher()
        count = min(searcher.GetTotalHistoryCount(), limit)
        if count:
            for item in searcher.QueryHistory(0, count):
                if cancel is not None and cancel.is_set():
                    warnings.append('Cached history query cancelled; results are partial.')
                    break
                rows.append({'name': display_text(item.Title), 'when': str(item.Date),
                    'operation': {1: 'Installation', 2: 'Uninstallation'}.get(item.Operation, str(item.Operation)),
                    'state': {0: 'Not started', 1: 'In progress', 2: 'Succeeded', 3: 'Succeeded with errors',
                              4: 'Failed', 5: 'Aborted'}.get(item.ResultCode, str(item.ResultCode)),
                    'result': f'0x{int(item.HResult) & 0xFFFFFFFF:08X}'})
    except pythoncom.com_error as error:
        # IDispatch often wraps the underlying Windows error in DISP_E_EXCEPTION.
        # A disabled service or denied user token is an unavailable source, not
        # an empty successful history and not a request to enable the service.
        detail = getattr(error, 'excepinfo', None)
        code = detail[5] if isinstance(detail, tuple) and len(detail) > 5 and isinstance(detail[5], int) else error.hresult
        code &= 0xFFFFFFFF
        reason = {0x80070422: 'the Windows Update service is disabled',
                  0x80070005: 'Windows denied access to cached update history'}.get(code, 'Windows could not provide cached update history')
        warnings.append(f'Cached Windows Update history is unavailable: {reason} (HRESULT 0x{code:08X}).')
    finally:
        searcher = item = None
        if initialized:
            pythoncom.CoUninitialize()
    return result(rows, warnings, unavailable=1 if warnings else 0, scope=scope)
