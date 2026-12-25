"""Remove only integrations targeting the executable being uninstalled; no Qt."""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys


SHELL_ROOTS = (r'Software\Classes\*\shell', r'Software\Classes\Directory\shell',
               r'Software\Classes\Directory\Background\shell', r'Software\Classes\Drive\shell')


def _path_identity(path):
    return os.path.normcase(str(Path(path).resolve()))


def _first_executable(command):
    """Unquoted paths containing spaces remain ambiguous and are never removed."""
    match = re.match(r'^\s*(?:"([^"]+)"|([^\s"]+))(?:\s|$)', str(command))
    if not match:
        return None
    path = match.group(1) or match.group(2)
    return _path_identity(path) if Path(path).is_absolute() else None


def _tokens(arguments):
    # The owned launchers emit quoted paths without embedded quote characters.
    # Reject unmatched quoting instead of interpreting a partial command.
    if str(arguments).count('"') % 2:
        return []
    return [a if a else b for a, b in re.findall(r'"([^"\r\n]*)"|(\S+)', str(arguments))]


class RegistryIntegrations:
    def __init__(self):
        import winreg
        self.registry = winreg

    def candidates(self):
        reg = self.registry
        found = []
        for base in SHELL_ROOTS:
            try:
                with reg.OpenKey(reg.HKEY_CURRENT_USER, base) as key:
                    count = reg.QueryInfoKey(key)[0]
                    names = [reg.EnumKey(key, i) for i in range(count)]
            except FileNotFoundError:
                continue
            for name in names:
                if not name.casefold().startswith('final zero.'):
                    continue
                path = base + '\\' + name
                try:
                    with reg.OpenKey(reg.HKEY_CURRENT_USER, path + r'\command') as key:
                        command, _ = reg.QueryValueEx(key, '')
                except FileNotFoundError:
                    continue
                found.append((path, command))
        return found

    def remove_if_unchanged(self, path, expected_command):
        reg = self.registry
        if not any(path.casefold().startswith(base.casefold() + '\\final zero.')
                   and '\\' not in path[len(base) + 1:] for base in SHELL_ROOTS):
            raise ValueError('Explorer registration is outside the supported Final Zero keys.')
        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, path + r'\command') as key:
                command, _ = reg.QueryValueEx(key, '')
            if command != expected_command:
                return False
            reg.DeleteKey(reg.HKEY_CURRENT_USER, path + r'\command')
            reg.DeleteKey(reg.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            return False
        return True

    def remove_receipt_for(self, executable):
        """Retire per-user/machine associations only when this executable owns them."""
        removed = False
        for hive in (self.registry.HKEY_CURRENT_USER, self.registry.HKEY_LOCAL_MACHINE):
            removed = self._remove_receipt_root(executable, hive) or removed
        return removed

    def _remove_receipt_root(self, executable, hive):
        reg = self.registry
        base = r'Software\Classes\FinalZeroReceipt'
        command_key = base + r'\shell\open\command'
        try:
            with reg.OpenKey(hive, command_key) as key:
                command, _ = reg.QueryValueEx(key, '')
        except FileNotFoundError:
            return False
        if _first_executable(command) != _path_identity(executable):
            return False
        with reg.OpenKey(hive, command_key) as key:
            current, _ = reg.QueryValueEx(key, '')
        if current != command:
            return False
        for path in (command_key, base + r'\shell\open', base + r'\shell',
                     base + r'\DefaultIcon', base):
            try:
                reg.DeleteKey(hive, path)
            except FileNotFoundError:
                pass
        extension = r'Software\Classes\.finalzero-receipt'
        try:
            with reg.OpenKey(hive, extension, access=reg.KEY_QUERY_VALUE | reg.KEY_SET_VALUE) as key:
                for name, expected in (('', 'FinalZeroReceipt'), ('Content Type', 'application/x-finalzero-receipt')):
                    try:
                        value, _ = reg.QueryValueEx(key, name)
                    except FileNotFoundError:
                        continue
                    if value == expected:
                        reg.DeleteValue(key, name)
                empty = reg.QueryInfoKey(key)[:2] == (0, 0)
            if empty:
                reg.DeleteKey(hive, extension)
        except FileNotFoundError:
            pass
        return True


class ScheduledIntegration:
    def __init__(self):
        from task_scheduler import WindowsTaskScheduler
        self.scheduler = WindowsTaskScheduler()

    @staticmethod
    def matches(task, executable):
        actions = task.Definition.Actions
        if actions.Count != 1:
            return False
        action = actions.Item(1)
        tokens = _tokens(action.Arguments)
        lower = [token.casefold() for token in tokens]
        if _path_identity(action.Path) == _path_identity(executable):
            return '--headless-clean' in lower
        if Path(action.Path).name.casefold() not in ('powershell.exe', 'pwsh.exe') or '-file' not in lower:
            return False
        index = lower.index('-file') + 1
        wrapper = Path(executable).parent / 'run_scheduled.ps1'
        if index >= len(tokens) or not Path(tokens[index]).is_absolute() or _path_identity(tokens[index]) != _path_identity(wrapper):
            return False
        for option, expected in (('-exepath', Path(executable)), ('-tooldir', Path(executable).parent)):
            if option in lower:
                index = lower.index(option) + 1
                if (index >= len(tokens) or not Path(tokens[index]).is_absolute()
                        or _path_identity(tokens[index]) != _path_identity(expected)):
                    return False
        return True

    def remove_for(self, executable):
        from task_scheduler import TASK_NAME
        def remove(service, folder):
            task = self.scheduler._get(folder)
            if task is None:
                return 'absent'
            if not self.matches(task, executable):
                return 'other'
            if task.State == 4:
                raise RuntimeError('The Final Zero schedule is running. Wait for it to finish before uninstalling.')
            # Read the current definition once more before deleting this exact task.
            current = self.scheduler._get(folder)
            if current is None:
                return 'absent'
            if not self.matches(current, executable):
                return 'changed'
            if current.State == 4:
                raise RuntimeError('The Final Zero schedule started during review. Wait for it to finish.')
            folder.DeleteTask(TASK_NAME, 0)
            return 'removed'
        return self.scheduler._execute(remove)


def remove_installation_integrations(executable=None, *, registry=None, scheduler=None):
    """Default targets this frozen binary; explicit targets require test adapters.

    No settings, receipts, archive data or startup backups are changed. Explorer
    registrations are per current user. Unrelated installation paths are kept.
    """
    if executable is None:
        if not getattr(sys, 'frozen', False):
            raise ValueError('Installation cleanup is available only in the packaged application.')
        executable = Path(sys.executable).resolve()
    elif registry is None or scheduler is None:
        raise ValueError('Explicit executable paths require injected registry and scheduler adapters.')
    executable = Path(executable).resolve()
    if executable.name.casefold() not in ('finalzero.exe', 'finalzeroqt.exe'):
        raise ValueError('The installation executable must be FinalZero.exe or FinalZero.exe.')
    result = {'ok': True, 'removed_shell_keys': [], 'removed_schedule': False,
              'removed_receipt_association': False,
              'skipped': [], 'errors': []}
    try:
        registry = registry if registry is not None else RegistryIntegrations()
        for path, command in registry.candidates():
            if _first_executable(command) != _path_identity(executable):
                result['skipped'].append(path)
                continue
            try:
                if registry.remove_if_unchanged(path, command):
                    result['removed_shell_keys'].append(path)
                else:
                    result['skipped'].append(path)
            except Exception as error:
                result['errors'].append(f'Could not remove Explorer command {path}: {error}')
    except Exception as error:
        result['errors'].append(f'Could not inspect Final Zero Explorer commands: {error}')
    try:
        if registry is not None:
            result['removed_receipt_association'] = registry.remove_receipt_for(executable)
    except Exception as error:
        result['errors'].append(f'Could not remove the owned receipt association: {error}')
    try:
        scheduler = scheduler if scheduler is not None else ScheduledIntegration()
        state = scheduler.remove_for(executable)
        result['removed_schedule'] = state == 'removed'
        if state not in ('removed', 'absent'):
            result['skipped'].append('FinalZeroDaily belongs to another or changed installation.')
    except Exception as error:
        result['errors'].append(f'Could not remove the Final Zero schedule: {error}')
    result['ok'] = not result['errors']
    return result
