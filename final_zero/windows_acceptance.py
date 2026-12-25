"""Real Windows adapter acceptance, restricted to the prepared disposable Sandbox."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4


def sandbox_manifest(report):
    if sys.platform != 'win32':
        raise PermissionError('Windows Sandbox is required.')
    user = ctypes.create_unicode_buffer(257)
    size = ctypes.c_ulong(len(user))
    if not ctypes.windll.advapi32.GetUserNameW(user, ctypes.byref(size)) or user.value != 'WDAGUtilityAccount':
        raise PermissionError('System acceptance is restricted to WDAGUtilityAccount in Windows Sandbox.')
    root = Path('C:/FinalZeroAcceptance').resolve(strict=True)
    report = Path(report).resolve()
    if not report.is_relative_to(root) or report.exists() or not Path('C:/FinalZeroOutput').is_dir():
        raise PermissionError('A new report inside the prepared guest workspace is required.')
    manifest = json.loads(Path('C:/FinalZeroInput/acceptance-manifest.json').read_text(encoding='utf-8-sig'))
    if manifest.get('kind') != 'cleanroom-windows-sandbox-acceptance':
        raise PermissionError('The prepared acceptance manifest is required.')
    return root, report


def run_system_acceptance(report_path):
    # This check precedes every file, task and registry mutation.
    root, report_path = sandbox_manifest(report_path)
    import winreg
    import startup_manager_admin as startup
    import task_scheduler
    from final_zero.service import FinalZeroService

    run_id = uuid4().hex
    workspace = root / ('system-' + run_id)
    workspace.mkdir()
    scan = workspace / 'scan'
    scan.mkdir()
    archive = workspace / 'archive'
    config = workspace / 'config.json'
    config.write_text(json.dumps({'paths': [str(scan)], 'archive_dir': str(archive),
        'log_file': str(workspace / 'history.json'), 'dry_run': False,
        'age_days': {'temp': 7, 'installers': 30}, 'extensions_archive': ['.zip'],
        'size_threshold_mb': 100, 'desktop': {'close_to_tray': False}}), encoding='utf-8')
    service = FinalZeroService(config)
    report = {'ok': False, 'checks': [], 'error': '', 'workspace': str(workspace),
              'scope': 'Real Windows registry and Task Scheduler, disposable Sandbox only'}

    def write():
        report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')

    def check(name, condition):
        report['checks'].append({'name': name, 'passed': bool(condition)})
        write()
        if not condition:
            raise RuntimeError('Windows acceptance failed: ' + name)

    value_name = 'FinalZeroAcceptance-' + run_id
    command = '"' + str(workspace / 'missing-acceptance-program.exe') + '"'
    hive, key_path = winreg.HKEY_CURRENT_USER, startup.RUN_KEY
    old_task_name = task_scheduler.TASK_NAME
    task_scheduler.TASK_NAME = 'FinalZeroAcceptance-' + run_id
    scheduler = service.scheduler
    task_attempted = value_created = False
    try:
        with winreg.CreateKeyEx(hive, key_path, access=winreg.KEY_READ | winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_EXPAND_SZ, command)
        value_created = True
        row = {'name': value_name, 'kind': 'registry', 'hive': 'HKEY_CURRENT_USER',
               'key': key_path, 'command': command}
        disabled = service.set_startup_enabled(row, False)
        check('startup_disabled_with_backup', any(r['name'] == value_name and r['kind'] == 'disabled'
                                                 for r in disabled['rows']))
        service.set_startup_enabled(dict(row, kind='disabled'), True)
        with winreg.OpenKey(hive, key_path) as key:
            check('startup_restore_preserved_expand_type',
                  winreg.QueryValueEx(key, value_name) == (command, winreg.REG_EXPAND_SZ))
        findings = service.scan_registry({'startup': True, 'app_paths': False, 'uninstall': False})['rows']
        selected = [r['identity'] for r in findings if r.get('value_name') == value_name]
        check('registry_found_only_selected_fixture', len(selected) == 1)
        repaired = service.repair_registry(selected)
        check('registry_repair_saved_export', len(repaired['removed']) == 1 and not repaired['failed'])
        copies = [r for r in repaired['snapshot']['records'] if value_name in r['src'] and r['restorable']]
        restored = service.restore(copies)
        check('registry_export_import_roundtrip', len(restored['results']) == 1 and restored['results'][0]['ok'])
        with winreg.OpenKey(hive, key_path) as key:
            check('registry_restored_original_value_and_type',
                  winreg.QueryValueEx(key, value_name) == (command, winreg.REG_EXPAND_SZ))

        check('unique_schedule_absent', not scheduler.status()['exists'])
        payload = scan / 'scheduled-sample.zip'
        payload.write_bytes(b'Actual scheduled archive round-trip')
        os.utime(payload, (1, 1))
        task_attempted = True
        state = scheduler.save(config, {'frequency': 'DAILY', 'time': '23:59', 'days': [],
                                        'dedupe': False, 'catch_up': False})
        check('real_schedule_registered', state['exists'] and state['owned'])
        scheduler.run_now()
        deadline = time.monotonic() + 45
        state = {}
        while time.monotonic() < deadline:
            state = scheduler.status()
            if not payload.exists() and not state.get('running'):
                break
            time.sleep(.2)
        check('scheduled_installed_executable_completed', not payload.exists() and
              not state.get('running') and state.get('last_result') == 0)
        records = [r for r in service.snapshot()['records'] if r['src'] == str(payload) and r['restorable']]
        check('scheduled_archive_record_available', len(records) == 1)
        service.restore(records)
        check('scheduled_file_restored', payload.read_bytes() == b'Actual scheduled archive round-trip')
        check('real_schedule_removed', not scheduler.remove()['exists'])
        report['ok'] = True
    except Exception as error:
        report['error'] = str(error)
    finally:
        try:
            if task_attempted:
                def stop_own_task(_service, folder):
                    task = scheduler._get(folder)
                    if task is not None and scheduler._owned(task) and task.State == 4:
                        task.Stop(0)
                scheduler._execute(stop_own_task)
                scheduler.remove()
            if value_created:
                with winreg.OpenKey(hive, key_path, access=winreg.KEY_READ | winreg.KEY_WRITE) as key:
                    try:
                        current = winreg.QueryValueEx(key, value_name)
                    except FileNotFoundError:
                        current = None
                    if current == (command, winreg.REG_EXPAND_SZ):
                        winreg.DeleteValue(key, value_name)
                    elif current is not None:
                        raise RuntimeError('Acceptance value changed unexpectedly; cleanup left it untouched.')
                startup.remove_disabled(value_name, 'HKEY_CURRENT_USER', key_path)
        except Exception as error:
            report['ok'] = False
            report['error'] += '\nAcceptance cleanup: ' + str(error)
        task_scheduler.TASK_NAME = old_task_name
        write()
    return 0 if report['ok'] else 1
