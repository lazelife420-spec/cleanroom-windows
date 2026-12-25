"""Per-user Windows Task Scheduler integration without shell command strings."""
from __future__ import annotations

import subprocess
import sys
import re
from datetime import datetime
from pathlib import Path

TASK_NAME = 'FinalZeroDaily'
DESCRIPTION = 'Final Zero scheduled archive-first cleanup. No permanent deletion.'
WEEKDAYS = ('SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT')


def launch_command(config_path, dedupe=False):
    if getattr(sys, 'frozen', False):
        executable, args = Path(sys.executable), []
    else:
        pythonw = Path(sys.executable).with_name('pythonw.exe')
        executable = pythonw if pythonw.exists() else Path(sys.executable)
        args = [str(Path(__file__).resolve().parent / 'finalzero.py')]
    args += ['--headless-clean', '--config', str(Path(config_path).resolve())]
    if dedupe:
        args.append('--dedupe')
    return str(executable), subprocess.list2cmdline(args)


def validate_settings(settings):
    result = dict(settings)
    frequency = result.get('frequency', 'DAILY')
    if frequency not in ('DAILY', 'WEEKLY'):
        raise ValueError('Choose a daily or weekly schedule.')
    try:
        value = datetime.strptime(result.get('time', ''), '%H:%M')
    except (TypeError, ValueError) as error:
        raise ValueError('Choose a valid local time (HH:MM).') from error
    result['time'] = value.strftime('%H:%M')
    raw_days = result.get('days', [])
    if not isinstance(raw_days, (list, tuple)) or any(not isinstance(d, str) for d in raw_days):
        raise ValueError('Select valid weekdays.')
    days = list(dict.fromkeys(raw_days))
    if frequency == 'WEEKLY' and (not days or any(d not in WEEKDAYS for d in days)):
        raise ValueError('Select at least one weekday.')
    result.update(frequency=frequency, days=days, dedupe=bool(result.get('dedupe')),
                  catch_up=bool(result.get('catch_up')))
    return result


class WindowsTaskScheduler:
    def _execute(self, operation):
        """Return plain values after releasing every operation's COM proxies.

        The operation callback owns task/definition/action proxies. Its frame
        ends before the connection proxies are released and COM is uninitialized.
        Exception objects are converted to plain errors while COM is still live,
        so their tracebacks cannot keep an IUnknown alive past uninitialization.
        """
        if sys.platform != 'win32':
            raise RuntimeError('Windows Task Scheduler is available on Windows only.')
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        service = folder = None
        result, failure = None, None
        try:
            service = win32com.client.Dispatch('Schedule.Service')
            service.Connect()
            folder = service.GetFolder('\\')
            result = operation(service, folder)
        except ValueError as error:
            failure = (ValueError, str(error))
        except Exception as error:
            failure = (RuntimeError, f'Windows Task Scheduler operation failed: {error}')
        finally:
            folder = service = None
            pythoncom.CoUninitialize()
        if failure is not None:
            error_type, message = failure
            raise error_type(message) from None
        return result

    @staticmethod
    def _owned(task):
        # Never replace an unrelated task that happens to share our name.
        definition = task.Definition
        actions = definition.Actions
        if actions.Count != 1:
            return False
        action = actions.Item(1)
        arguments = str(action.Arguments)
        executable_path = Path(str(action.Path)).resolve()
        executable = executable_path.name.lower()
        root = Path(__file__).resolve().parent
        # Require complete argument tokens. An unrelated task containing a
        # path/flag fragment must not be overwritten under our task name.
        tokens = [m.group(1) if m.group(1) is not None else m.group(2)
                  for m in re.finditer(r'"([^"\n]*)"|(\S+)', arguments)]
        normal = [token.casefold() for token in tokens]
        if executable in ('powershell.exe', 'pwsh.exe'):
            # Recognize only our historical wrapper in this installation.
            wrappers = {root / 'run_scheduled.ps1',
                        Path(sys.executable).resolve().parent / 'run_scheduled.ps1'}
            if '-file' not in normal:
                return False
            index = normal.index('-file') + 1
            return index < len(tokens) and Path(tokens[index]).resolve() in wrappers
        if '--headless-clean' not in normal:
            return False
        native_paths = {root / 'dist' / 'Final Zero' / 'FinalZero.exe',
                        root / 'dist' / 'FinalZero' / 'FinalZero.exe'}
        if getattr(sys, 'frozen', False):
            native_paths.add(Path(sys.executable).resolve())
        if executable in ('finalzero.exe', 'finalzeroqt.exe'):
            return executable_path in native_paths
        python_paths = {Path(sys.executable).resolve(), Path(sys.executable).resolve().with_name('pythonw.exe')}
        return executable in ('python.exe', 'pythonw.exe') and executable_path in python_paths and bool(tokens) and (
            Path(tokens[0]).resolve() == root / 'finalzero.py')

    @staticmethod
    def _get(folder):
        try:
            return folder.GetTask(TASK_NAME)
        except Exception as error:
            outer = getattr(error, 'hresult', None)
            codes = [outer]
            details = getattr(error, 'excepinfo', None)
            if isinstance(outer, int) and outer & 0xffffffff == 0x80020009 and isinstance(details, tuple) and len(details) > 5:
                codes.append(details[5])
            if any(isinstance(code, int) and code & 0xffffffff == 0x80070002 for code in codes):
                return None
            raise RuntimeError(f'Cannot read the Final Zero schedule: {error}') from error

    def status(self):
        return self._execute(self._status)

    def _status(self, service, folder):
        task = self._get(folder)
        if task is None:
            return {'exists': False, 'owned': True, 'enabled': False}
        definition = task.Definition
        if not self._owned(task):
            return {'exists': True, 'owned': False, 'enabled': bool(task.Enabled),
                    'frequency': 'Unknown', 'time': '02:00', 'next_run': str(task.NextRunTime),
                    'last_result': task.LastTaskResult, 'command': '', 'arguments': ''}
        trigger = definition.Triggers.Item(1) if definition.Triggers.Count else None
        days = [d for i, d in enumerate(WEEKDAYS)
                if trigger and trigger.Type == 3 and trigger.DaysOfWeek & (1 << i)]
        return {'exists': True, 'owned': self._owned(task), 'enabled': bool(task.Enabled),
                'frequency': 'WEEKLY' if trigger and trigger.Type == 3 else 'DAILY',
                'time': str(trigger.StartBoundary)[11:16] if trigger else '02:00', 'days': days,
                'dedupe': '--dedupe' in str(definition.Actions.Item(1).Arguments),
                'catch_up': bool(definition.Settings.StartWhenAvailable),
                'next_run': str(task.NextRunTime), 'last_run': str(task.LastRunTime),
                'last_result': task.LastTaskResult, 'running': task.State == 4,
                'command': str(definition.Actions.Item(1).Path),
                'arguments': str(definition.Actions.Item(1).Arguments)}
    def save(self, config_path, settings):
        settings = validate_settings(settings)
        def create(service, folder):
            previous = self._get(folder)
            if previous is not None and not self._owned(previous):
                raise ValueError('A different task uses the Final Zero task name. It was not changed.')
            task = service.NewTask(0)
            task.RegistrationInfo.Description = DESCRIPTION
            task.Principal.LogonType = 3  # TASK_LOGON_INTERACTIVE_TOKEN: current signed-in user
            task.Principal.RunLevel = 0  # TASK_RUNLEVEL_LUA
            task.Settings.Enabled = True
            task.Settings.StartWhenAvailable = settings['catch_up']
            task.Settings.MultipleInstances = 2  # Ignore overlapping scheduled runs.
            task.Settings.DisallowStartIfOnBatteries = True
            task.Settings.StopIfGoingOnBatteries = False
            task.Settings.ExecutionTimeLimit = 'PT2H'
            trigger = task.Triggers.Create(3 if settings['frequency'] == 'WEEKLY' else 2)
            trigger.StartBoundary = datetime.now().strftime('%Y-%m-%dT') + settings['time'] + ':00'
            trigger.Enabled = True
            if settings['frequency'] == 'WEEKLY':
                trigger.WeeksInterval = 1
                trigger.DaysOfWeek = sum(1 << WEEKDAYS.index(d) for d in settings['days'])
            else:
                trigger.DaysInterval = 1
            action = task.Actions.Create(0)
            action.Path, action.Arguments = launch_command(config_path, settings['dedupe'])
            action.WorkingDirectory = str(Path(action.Path).parent)
            folder.RegisterTaskDefinition(TASK_NAME, task, 6, '', '', 3)
        self._execute(create)
        return self.status()

    def remove(self):
        def remove(service, folder):
            task = self._get(folder)
            if task is not None:
                if not self._owned(task):
                    raise ValueError('This task is not managed by Final Zero; it was not removed.')
                folder.DeleteTask(TASK_NAME, 0)
        self._execute(remove)
        return self.status()

    def run_now(self):
        def run(service, folder):
            task = self._get(folder)
            if task is None or not self._owned(task) or not task.Enabled:
                raise ValueError('Create and enable a Final Zero schedule first.')
            task.Run('')
        self._execute(run)
        return self.status()
