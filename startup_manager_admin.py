#!/usr/bin/env python3
"""Enable or disable startup entries with durable local recovery records.

Per-user writes use Windows permissions; computer-wide writes require admin.
"""
import ctypes
import json
import os
import sys
import tempfile
from datetime import datetime

from cleanup_log_io import _locked

# Backup store for disabled startup entries: disabling is reversible, in line
# with the app's archive-first philosophy. Per-user and writable without admin.
import brand

DISABLED_STORE = brand.user_data_dir() / 'disabled_startup.json'
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
RUN_KEYS = (RUN_KEY, r'Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run')


def _load_disabled():
    try:
        data = json.loads(DISABLED_STORE.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return []
    except (ValueError, OSError) as error:
        raise ValueError('The startup recovery store cannot be read. It has been preserved; no startup changes were made.') from error
    if not isinstance(data, list) or any(
            not isinstance(row, dict)
            or not all(isinstance(row.get(k), str) for k in ('name', 'command', 'hive', 'key'))
            or row['hive'] not in ('HKEY_CURRENT_USER', 'HKEY_LOCAL_MACHINE')
            or row['key'].casefold() not in {key.casefold() for key in RUN_KEYS}
            or row.get('value_type', 1) not in (1, 2)
            for row in data):
        raise ValueError('The startup recovery store is invalid. It has been preserved; no startup changes were made.')
    return data


def _save_disabled(entries):
    DISABLED_STORE.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=DISABLED_STORE.parent, prefix='startup-recovery-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(entries, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, DISABLED_STORE)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def list_disabled():
    """Return backed-up (disabled) startup entries."""
    return _load_disabled()


def _backup_disabled_entry(name, command, hive_name, key_path, value_type):
    entries = [e for e in _load_disabled()
               if not (e.get('name') == name and e.get('hive') == hive_name
                       and e.get('key', '').casefold() == key_path.casefold())]
    entries.append({
        'name': name,
        'command': command,
        'hive': hive_name,
        'key': key_path,
        'value_type': value_type,
        'disabled_at': datetime.now().isoformat(),
    })
    _save_disabled(entries)


def backup_disabled_entry(name, command, hive_name, key_path, value_type=1):
    """Durably save the exact value before removal; distinguish registry views."""
    with _locked(DISABLED_STORE):
        _backup_disabled_entry(name, command, hive_name, key_path, value_type)


def _remove_disabled(name, hive_name=None, key_path=None):
    entries = _load_disabled()
    kept = [e for e in entries
            if not (e.get('name') == name and (hive_name is None or e.get('hive') == hive_name)
                    and (key_path is None or e.get('key', '').casefold() == key_path.casefold()))]
    if len(kept) != len(entries):
        _save_disabled(kept)
    return len(entries) - len(kept)


def remove_disabled(name, hive_name=None, key_path=None):
    """Drop a backup after successful re-enable, preserving other registry views."""
    with _locked(DISABLED_STORE):
        return _remove_disabled(name, hive_name, key_path)


def restore_disabled(name, hive_name=None, *, key_path=None, expected_record=None):
    """Re-create a disabled startup entry from its backup.

    Returns (success: bool, message: str).
    """
    try:
        with _locked(DISABLED_STORE):
            matches = [e for e in _load_disabled() if e.get('name') == name
                       and (hive_name is None or e.get('hive') == hive_name)
                       and (key_path is None or e.get('key', '').casefold() == key_path.casefold())]
            if not matches:
                return False, f'No backup found for {name}'
            if len(matches) != 1:
                return False, 'More than one matching recovery entry exists. Select its exact registry location.'
            match = matches[0]
            # A reviewed record can be replaced while the UI is open. Compare
            # its saved fields under the same lock as lookup and restoration,
            # before touching the live registry. Display-only fields from the
            # native inventory are deliberately ignored; older callers can omit
            # this optional review guard.
            fields = ('name', 'command', 'hive', 'key', 'value_type', 'disabled_at')
            if expected_record is not None and (
                    not isinstance(expected_record, dict) or any(
                        field in expected_record and expected_record[field] != match.get(field)
                        for field in fields)):
                return False, 'The saved startup backup changed since review. Refresh and review it again; no startup value was changed.'
            ok, msg = enable_registry_run(match['name'], match['command'], match['hive'],
                key_path=match['key'], value_type=match.get('value_type', 1), consume_backup=False)
            if not ok:
                return ok, msg
            try:
                _remove_disabled(name, match['hive'], match['key'])
            except (OSError, ValueError) as error:
                return True, f'Restored {name}; its recovery record was retained: {error}'
            return True, f'Restored {name} to startup'
    except (OSError, ValueError) as error:
        return False, str(error)


def is_admin():
    """Check if running as administrator."""
    try:
        result = ctypes.windll.shell32.IsUserAnAdmin()
        return bool(result)
    except Exception:
        return False


def enable_registry_run(name: str, command: str, hive_name: str = 'HKEY_CURRENT_USER', *,
                        key_path=RUN_KEY, value_type=1, consume_backup=True):
    """Enable a startup entry in the Windows Run registry key.

    Args:
        name: Entry name (e.g., 'MyApp').
        command: Command to run (e.g., 'C:\\Path\\To\\App.exe').
        hive_name: Registry hive ('HKEY_CURRENT_USER' or 'HKEY_LOCAL_MACHINE').

    Returns:
        (success: bool, message: str)
    """
    try:
        import winreg
    except Exception:
        return False, 'winreg module not available (Windows only)'

    if hive_name not in ('HKEY_CURRENT_USER', 'HKEY_LOCAL_MACHINE'):
        return False, f'Unknown hive: {hive_name}'
    if hive_name == 'HKEY_LOCAL_MACHINE' and not is_admin():
        return False, 'Administrator privileges required for computer-wide startup entries'

    hive = getattr(winreg, hive_name, None)
    if hive is None:
        return False, f'Unknown hive: {hive_name}'
    if key_path.casefold() not in {key.casefold() for key in RUN_KEYS} or value_type not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
        return False, 'Unsupported startup registry location or value type'

    try:
        with winreg.OpenKey(hive, key_path, access=winreg.KEY_READ | winreg.KEY_WRITE) as key:
            try:
                existing = winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                existing = None
            if existing is not None and existing != (command, value_type):
                return False, f'{name} already has a different live startup value. It was not overwritten; the recovery record was kept.'
            if existing is None:
                winreg.SetValueEx(key, name, 0, value_type, command)
            if winreg.QueryValueEx(key, name) != (command, value_type):
                return False, 'The startup value changed during restore. The recovery record was kept.'
        if consume_backup:
            try:
                remove_disabled(name, hive_name, key_path)
            except (OSError, ValueError) as error:
                return True, f'Enabled {name}; its recovery record was retained: {error}'
        return True, f'Enabled {name} in registry'
    except PermissionError:
        return False, 'Permission denied (admin required)'
    except Exception as e:
        return False, f'Registry error: {e}'


def disable_registry_run(name: str, hive_name: str = 'HKEY_CURRENT_USER', *, key_path=RUN_KEY, expected_command=None):
    """Remove a startup entry from the Windows Run registry key.

    Args:
        name: Entry name to disable.
        hive_name: Registry hive.

    Returns:
        (success: bool, message: str)
    """
    try:
        import winreg
    except Exception:
        return False, 'winreg module not available (Windows only)'

    if hive_name not in ('HKEY_CURRENT_USER', 'HKEY_LOCAL_MACHINE'):
        return False, f'Unknown hive: {hive_name}'
    if hive_name == 'HKEY_LOCAL_MACHINE' and not is_admin():
        return False, 'Administrator privileges required for computer-wide startup entries'

    hive = getattr(winreg, hive_name, None)
    if hive is None:
        return False, f'Unknown hive: {hive_name}'
    if key_path.casefold() not in {key.casefold() for key in RUN_KEYS}:
        return False, 'Unsupported startup registry location'

    try:
        with _locked(DISABLED_STORE):
            with winreg.OpenKey(hive, key_path, access=winreg.KEY_READ | winreg.KEY_WRITE) as key:
                command, value_type = winreg.QueryValueEx(key, name)
                if not isinstance(command, str) or value_type not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                    return False, 'Unsupported startup value type. Nothing was changed.'
                if expected_command is not None and command != expected_command:
                    return False, 'The startup command changed since review. Refresh the inventory; nothing was changed.'
                _backup_disabled_entry(name, command, hive_name, key_path, value_type)
                if winreg.QueryValueEx(key, name) != (command, value_type):
                    return False, 'The startup value changed during backup. Nothing was removed; the recovery record was kept.'
                winreg.DeleteValue(key, name)
        return True, f'Disabled {name} (backed up — can be restored from the Disabled list)'
    except FileNotFoundError:
        return False, f'Entry {name} not found'
    except PermissionError:
        return False, 'Permission denied (admin required)'
    except Exception as e:
        return False, f'Registry error: {e}'


def main():
    import argparse
    ap = argparse.ArgumentParser(description='Enable/disable startup entries (computer-wide entries require admin)')
    ap.add_argument('--enable', type=str, metavar='NAME=COMMAND', help='Enable startup entry (format: name=C:\\path\\to\\exe.exe)')
    ap.add_argument('--disable', type=str, metavar='NAME', help='Disable startup entry by name (backed up for restore)')
    ap.add_argument('--restore', type=str, metavar='NAME', help='Restore a previously disabled entry from backup')
    ap.add_argument('--list-disabled', action='store_true', help='List backed-up (disabled) startup entries')
    ap.add_argument('--hive', choices=['HKEY_CURRENT_USER', 'HKEY_LOCAL_MACHINE'], default='HKEY_CURRENT_USER', help='Registry hive (default: HKEY_CURRENT_USER)')
    ap.add_argument('--json', action='store_true', help='Output JSON result')
    args = ap.parse_args()

    if args.list_disabled:
        entries = list_disabled()
        if args.json:
            print(json.dumps(entries, indent=2))
        else:
            for e in entries:
                print(f" - {e.get('name')}: {e.get('command')} ({e.get('hive')}, disabled {e.get('disabled_at')})")
            if not entries:
                print('No disabled entries backed up.')
        return

    result = None
    if args.restore:
        result = restore_disabled(args.restore, args.hive)
    elif args.enable:
        if '=' not in args.enable:
            result = (False, 'Invalid format. Use: name=C:\\path\\to\\exe.exe')
        else:
            name, command = args.enable.split('=', 1)
            success, msg = enable_registry_run(name, command, args.hive)
            result = (success, msg)
    elif args.disable:
        success, msg = disable_registry_run(args.disable, args.hive)
        result = (success, msg)
    else:
        ap.print_help()
        return

    if result:
        success, msg = result
        if args.json:
            print(json.dumps({'success': success, 'message': msg}))
        else:
            print(msg)
            sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
