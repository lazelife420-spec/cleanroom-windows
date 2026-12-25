"""Exercise the real scheduler adapter against COM-shaped fakes, never host tasks."""
from pathlib import Path
from types import SimpleNamespace
import json
import subprocess
import sys
import weakref

import pytest

import task_scheduler as scheduler


class ComError(Exception):
    def __init__(self, message, hresult, scode=None):
        super().__init__(message)
        self.hresult = hresult
        self.excepinfo = (None, None, None, None, None, scode)


class Collection:
    def __init__(self):
        self.items = []

    @property
    def Count(self):
        return len(self.items)

    def Item(self, index):
        return self.items[index - 1]

    def Create(self, kind):
        item = SimpleNamespace(Type=kind)
        self.items.append(item)
        return item


def definition():
    return SimpleNamespace(RegistrationInfo=SimpleNamespace(), Principal=SimpleNamespace(),
                           Settings=SimpleNamespace(), Actions=Collection(), Triggers=Collection())


class Task:
    def __init__(self, value):
        self.Definition = value
        self.Enabled = bool(value.Settings.Enabled)
        self.NextRunTime = '2026-11-04 09:30:00'
        self.LastRunTime = '2026-11-03 09:30:00'
        self.LastTaskResult = 0
        self.State = 3
        self.runs = []

    def Run(self, argument):
        self.runs.append(argument)
        self.State = 4


class ComFixture:
    def __init__(self):
        self.task = None
        self.created = []
        self.registered = []
        self.deleted = []
        self.get_error = None
        self.register_error = None

    def NewTask(self, flags):
        value = definition()
        self.created.append((flags, value))
        return value

    def GetTask(self, name):
        assert name == scheduler.TASK_NAME
        if self.get_error:
            raise self.get_error
        if self.task is None:
            raise ComError('not found', -2147024894)
        return self.task

    def RegisterTaskDefinition(self, *args):
        if self.register_error:
            raise self.register_error
        self.registered.append(args)
        self.task = Task(args[1])

    def DeleteTask(self, name, flags):
        self.deleted.append((name, flags))
        self.task = None


@pytest.fixture
def com_scheduler(monkeypatch, tmp_path):
    gateway = ComFixture()
    native = scheduler.WindowsTaskScheduler()
    monkeypatch.setattr(native, '_execute', lambda operation: operation(gateway, gateway))
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(tmp_path / 'FinalZero.exe'))
    return native, gateway


def settings(**updates):
    return dict(frequency='DAILY', time='09:30', days=[], dedupe=False, catch_up=False, **updates)


def test_daily_registration_fields_and_quoted_command(com_scheduler, tmp_path):
    native, com = com_scheduler
    config = tmp_path / 'config with spaces' / 'cleanup.yaml'
    state = native.save(config, settings())
    name, value, flags, username, password, logon = com.registered[0]
    assert name == scheduler.TASK_NAME and flags == 6
    assert username == password == '' and logon == 3
    assert value.Principal.LogonType == 3 and value.Principal.RunLevel == 0
    assert value.Settings.MultipleInstances == 2
    assert value.Settings.DisallowStartIfOnBatteries is True
    assert value.Settings.StopIfGoingOnBatteries is False
    assert value.Settings.ExecutionTimeLimit == 'PT2H'
    assert value.Settings.StartWhenAvailable is False
    trigger = value.Triggers.Item(1)
    assert trigger.Type == 2 and trigger.DaysInterval == 1 and trigger.Enabled
    assert trigger.StartBoundary.endswith('T09:30:00')
    action = value.Actions.Item(1)
    assert action.Type == 0 and action.Path == sys.executable
    assert action.Arguments == subprocess.list2cmdline(['--headless-clean', '--config', str(config.resolve())])
    assert action.WorkingDirectory == str(Path(sys.executable).parent)
    assert state['exists'] and state['owned'] and state['enabled']
    assert state['frequency'] == 'DAILY' and state['time'] == '09:30'
    assert 'prune' not in action.Arguments and 'delete' not in action.Arguments


def test_weekly_mask_dedupes_days_and_reports_current_status(com_scheduler, tmp_path):
    native, com = com_scheduler
    state = native.save(tmp_path / 'config.yaml', {
        'frequency': 'WEEKLY', 'time': '08:05', 'days': ['SUN', 'MON', 'WED', 'SUN'],
        'dedupe': True, 'catch_up': True})
    value = com.task.Definition
    assert value.Triggers.Item(1).Type == 3
    assert value.Triggers.Item(1).DaysOfWeek == 11
    assert value.Triggers.Item(1).WeeksInterval == 1
    assert value.Settings.StartWhenAvailable is True
    assert state['days'] == ['SUN', 'MON', 'WED']
    assert state['dedupe'] and state['catch_up']
    assert state['last_result'] == 0 and state['last_run'] == '2026-11-03 09:30:00'


@pytest.mark.parametrize('updates', [
    {'frequency': 'MONTHLY'}, {'time': '25:00'}, {'time': None},
    {'frequency': 'WEEKLY', 'days': []}, {'frequency': 'WEEKLY', 'days': ['FUNDAY']},
    {'days': None}, {'days': ['MON', 4]},
])
def test_invalid_settings_do_not_create_any_task(com_scheduler, tmp_path, updates):
    native, com = com_scheduler
    value = settings()
    value.update(updates)
    with pytest.raises(ValueError):
        native.save(tmp_path / 'config.yaml', value)
    assert not com.created and not com.registered


def test_unrelated_task_is_not_replaced_or_removed(com_scheduler, tmp_path):
    native, com = com_scheduler
    value = definition()
    value.Settings.Enabled = True
    # Zero-action tasks must also be readable and protected.
    com.task = Task(value)
    state = native.status()
    assert state['exists'] and not state['owned']
    with pytest.raises(ValueError, match='different task'):
        native.save(tmp_path / 'config.yaml', settings())
    with pytest.raises(ValueError, match='not managed'):
        native.remove()
    assert not com.registered and not com.deleted


def test_registered_task_can_run_and_remove(com_scheduler, tmp_path):
    native, com = com_scheduler
    native.save(tmp_path / 'config.yaml', settings())
    task = com.task
    state = native.run_now()
    assert task.runs == [''] and state['running']
    state = native.remove()
    assert com.deleted == [(scheduler.TASK_NAME, 0)] and not state['exists']


def test_disabled_task_cannot_run(com_scheduler, tmp_path):
    native, com = com_scheduler
    native.save(tmp_path / 'config.yaml', settings())
    com.task.Enabled = False
    with pytest.raises(ValueError, match='enable'):
        native.run_now()
    assert not com.task.runs


def test_read_failure_is_not_reported_as_missing_task(com_scheduler):
    native, com = com_scheduler
    com.get_error = ComError('access denied', -2147024891)
    with pytest.raises(RuntimeError, match='Cannot read'):
        native.status()
    assert not com.registered and not com.deleted


def test_automation_wrapped_missing_task_reports_no_schedule(com_scheduler):
    native, com = com_scheduler
    com.get_error = ComError('Automation exception', -2147352567, -2147024894)
    assert native.status() == {'exists': False, 'owned': True, 'enabled': False}


@pytest.mark.parametrize('outer, inner', [
    (-2147352567, -2147024891),  # Automation-wrapped access denied.
    (-2147024891, -2147024894),  # Direct denial must not be masked by unrelated details.
])
def test_wrapped_or_direct_permission_failure_is_not_absence(com_scheduler, outer, inner):
    native, com = com_scheduler
    com.get_error = ComError('access denied', outer, inner)
    with pytest.raises(RuntimeError, match='Cannot read'):
        native.status()
    assert not com.registered and not com.deleted


def test_registration_failure_is_not_reported_as_saved(com_scheduler, tmp_path):
    native, com = com_scheduler
    com.register_error = ComError('registration denied', -2147024891)
    with pytest.raises(ComError, match='registration denied'):
        native.save(tmp_path / 'config.yaml', settings())
    assert com.task is None


def test_native_ownership_requires_full_flag_and_current_installation(com_scheduler, tmp_path):
    native, com = com_scheduler
    native.save(tmp_path / 'config.yaml', settings())
    action = com.task.Definition.Actions.Item(1)
    action.Arguments = '--headless-clean-other --config test.yaml'
    assert not native._owned(com.task)
    action.Arguments = '--headless-clean --config test.yaml'
    action.Path = str(tmp_path / 'unrelated' / 'FinalZero.exe')
    assert not native._owned(com.task)


def test_source_ownership_requires_exact_script_path(monkeypatch, tmp_path):
    monkeypatch.delattr(sys, 'frozen', raising=False)
    monkeypatch.setattr(sys, 'executable', str(tmp_path / 'python.exe'))
    value = definition()
    value.Settings.Enabled = True
    action = value.Actions.Create(0)
    action.Path, action.Arguments = scheduler.launch_command(tmp_path / 'config file.yaml')
    task = Task(value)
    assert scheduler.WindowsTaskScheduler._owned(task)
    action.Arguments = 'other-finalzero.py --headless-clean'
    assert not scheduler.WindowsTaskScheduler._owned(task)


def test_wrapper_shortcuts_never_run_schtasks_or_pruning():
    root = Path(__file__).resolve().parents[1]
    registration = (root / 'register_task.ps1').read_text(encoding='utf-8')
    run = (root / 'run_scheduled.ps1').read_text(encoding='utf-8')
    assert '--tab schedule' in registration
    assert 'schtasks' not in registration.lower() and 'HIGHEST' not in registration
    assert "@('--headless-clean')" in run and 'prune_archive.py' not in run
    assert 'FINALZERO_PRUNE_APPLY' not in run


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows COM initialization lifecycle')
@pytest.mark.parametrize('connect_fails', [False, True])
def test_com_thread_initialization_is_always_released(monkeypatch, connect_fails):
    import pythoncom
    import win32com.client
    calls = []
    monkeypatch.setattr(pythoncom, 'CoInitialize', lambda: calls.append('initialize'))
    monkeypatch.setattr(pythoncom, 'CoUninitialize', lambda: calls.append('uninitialize'))
    class Service:
        def Connect(self):
            calls.append('connect')
            if connect_fails:
                raise RuntimeError('test connection failed')
        def GetFolder(self, path):
            assert path == '\\'
            return 'test folder'
    service = Service()
    monkeypatch.setattr(win32com.client, 'Dispatch', lambda name: service if name == 'Schedule.Service' else None)
    native = scheduler.WindowsTaskScheduler()
    if connect_fails:
        with pytest.raises(RuntimeError, match='test connection failed'):
            native._execute(lambda *args: pytest.fail('No operation should run after a connection failure.'))
    else:
        assert native._execute(lambda s, f: (s is service, f)) == (True, 'test folder')
    assert calls == ['initialize', 'connect', 'uninitialize']


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows COM proxy lifetime')
@pytest.mark.parametrize('operation_fails', [False, True])
def test_operation_proxies_are_released_before_com_uninitialization(monkeypatch, operation_fails):
    import pythoncom
    import win32com.client
    refs, events = [], []
    class Proxy:
        def __init__(self, name):
            self.name = name
            refs.append(weakref.ref(self))
        def __del__(self):
            events.append('release ' + self.name)
    class Service(Proxy):
        def Connect(self):
            pass
        def GetFolder(self, name):
            return Proxy('folder')
    monkeypatch.setattr(pythoncom, 'CoInitialize', lambda: events.append('initialize'))
    def uninitialize():
        assert all(ref() is None for ref in refs), 'A COM-like proxy survived into CoUninitialize.'
        events.append('uninitialize')
    monkeypatch.setattr(pythoncom, 'CoUninitialize', uninitialize)
    monkeypatch.setattr(win32com.client, 'Dispatch', lambda name: Service('service'))
    def operation(service, folder):
        task = Proxy('task')
        definition = Proxy('definition')
        assert task and definition
        if operation_fails:
            raise RuntimeError('isolated read failed')
        return {'exists': False}
    native = scheduler.WindowsTaskScheduler()
    if operation_fails:
        with pytest.raises(RuntimeError, match='isolated read failed'):
            native._execute(operation)
    else:
        assert native._execute(operation) == {'exists': False}
    assert events[0] == 'initialize' and events[-1] == 'uninitialize'


@pytest.mark.skipif(sys.platform != 'win32', reason='PowerShell argument forwarding')
@pytest.mark.parametrize('wrapper, expected', [
    ('register_task.ps1', ['--tab', 'schedule']),
    ('run_scheduled.ps1', ['--headless-clean', '--config', 'configuration with spaces.yaml', '--dedupe']),
])
def test_wrappers_forward_native_arguments_without_shell_expansion(tmp_path, wrapper, expected):
    root = Path(__file__).resolve().parents[1]
    output = tmp_path / 'arguments.json'
    fake = tmp_path / 'fake app with spaces.ps1'
    fake.write_text("ConvertTo-Json -Compress -InputObject @($args) | Set-Content -LiteralPath '"
                    + str(output).replace("'", "''") + "'\n$global:LASTEXITCODE=0\n", encoding='utf-8')
    command = ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(root / wrapper),
               '-ExePath', str(fake)]
    if wrapper == 'run_scheduled.ps1':
        command += ['-Config', 'configuration with spaces.yaml', '-Dedupe']
    proc = subprocess.run(command, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.loads(output.read_text(encoding='utf-8-sig')) == expected
