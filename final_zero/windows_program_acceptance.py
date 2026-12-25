"""Real Windows uninstaller-queue fixtures, restricted to disposable Sandbox."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import threading
import time
from uuid import uuid4


def _ps_literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def run_program_acceptance(report_path):
    # Resolve the guest-only identity/workspace guard before any write, registry
    # import or process creation. This entry point must refuse the owner host.
    from final_zero.windows_acceptance import sandbox_manifest
    root, report_path = sandbox_manifest(report_path)

    import winreg
    import uninstaller
    from final_zero.program_queue import ProgramQueue

    run_id = uuid4().hex
    workspace = root / ('program-queue-' + run_id)
    workspace.mkdir()
    powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    registry_root = r'Software\Microsoft\Windows\CurrentVersion\Uninstall'
    created = []
    queues = []
    report = {'ok': False, 'checks': [], 'error': '', 'workspace': str(workspace),
              'scope': 'Real Windows process jobs and exact HKCU fixture registrations in disposable Sandbox',
              'process_restart_recovery_tested': False}

    def write():
        report_path.write_text(json.dumps(report, indent=2), encoding='utf-8')

    def check(name, condition):
        report['checks'].append({'name': name, 'passed': bool(condition)})
        write()
        if not condition:
            raise RuntimeError('Programs acceptance failed: ' + name)

    def write_script(name, text):
        path = workspace / (name + '.ps1')
        path.write_text(text, encoding='utf-8-sig')
        return path

    def key_path(label):
        return registry_root + '\\FinalZeroQueueFixture-' + run_id + '-' + label

    def script_guard(label):
        # All script destinations and registry identities are generated here;
        # no environment scan or user-selected registration is ever removed.
        return (
            "$ErrorActionPreference = 'Stop'\n"
            "if ($env:USERNAME -ne 'WDAGUtilityAccount') { throw 'Sandbox fixture identity required' }\n"
            '$fixtureKey = ' + _ps_literal('HKCU:\\' + key_path(label)) + '\n'
            '$fixtureOwner = ' + _ps_literal(run_id) + '\n'
            "if ((Get-ItemProperty -LiteralPath $fixtureKey).AcceptanceOwner -ne $fixtureOwner) { throw 'Fixture ownership changed' }\n"
        )

    def register(label, script):
        path = key_path(label)
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path):
                raise RuntimeError('The unique fixture key unexpectedly exists.')
        except FileNotFoundError:
            pass
        arguments = subprocess.list2cmdline([str(powershell), '-NoProfile', '-NonInteractive',
            '-WindowStyle', 'Hidden', '-ExecutionPolicy', 'Bypass', '-File', str(script)])
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, access=winreg.KEY_READ | winreg.KEY_WRITE) as key:
            created.append(path)
            for name, value in {'DisplayName': 'Final Zero queue fixture ' + label + ' ' + run_id,
                                'DisplayVersion': '1.0', 'Publisher': 'Disposable acceptance fixture',
                                'InstallLocation': str(workspace), 'UninstallString': arguments,
                                'AcceptanceOwner': run_id}.items():
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        identity = {'hive': 'HKEY_CURRENT_USER', 'key': registry_root, 'subkey': path.rsplit('\\', 1)[1]}
        row = uninstaller.read_program_registration(identity)
        if row is None:
            raise RuntimeError('The created fixture registration was not readable.')
        return row

    def bootstrap(label, *, delay_ms):
        parent_marker = workspace / (label + '-parent-starts.txt')
        child_started = workspace / (label + '-child-started.txt')
        child_done = workspace / (label + '-child-finished.txt')
        child = write_script(label + '-child', script_guard(label)
            + '[IO.File]::WriteAllText(' + _ps_literal(child_started) + ', [string]$PID)\n'
            + f'Start-Sleep -Milliseconds {delay_ms}\n'
            + "if ((Get-ItemProperty -LiteralPath $fixtureKey).AcceptanceOwner -ne $fixtureOwner) { throw 'Fixture ownership changed' }\n"
            + 'Remove-Item -LiteralPath $fixtureKey\n'
            + '[IO.File]::WriteAllText(' + _ps_literal(child_done) + ", 'child completed')\nexit 0\n")
        child_args = subprocess.list2cmdline(['-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden',
                                             '-ExecutionPolicy', 'Bypass', '-File', str(child)])
        parent = write_script(label + '-parent', script_guard(label)
            + '[IO.File]::AppendAllText(' + _ps_literal(parent_marker) + ', ([string]$PID + [Environment]::NewLine))\n'
            + '$start = New-Object Diagnostics.ProcessStartInfo\n'
            + '$start.FileName = ' + _ps_literal(powershell) + '\n'
            + '$start.Arguments = ' + _ps_literal(child_args) + '\n'
            + '$start.UseShellExecute = $false\n$start.CreateNoWindow = $true\n'
            + '$child = [Diagnostics.Process]::Start($start)\n'
            + "if ($null -eq $child) { throw 'Child fixture did not start' }\nexit 0\n")
        return parent, parent_marker, child_started, child_done

    try:
        a_script, a_parent, a_started, a_done = bootstrap('A', delay_ms=1600)
        b_marker = workspace / 'B-after-child.txt'
        b_script = write_script('B-failure', script_guard('B')
            + 'if (-not (Test-Path -LiteralPath ' + _ps_literal(a_done) + ")) { exit 91 }\n"
            + '$childPid = [int](Get-Content -LiteralPath ' + _ps_literal(a_started) + ")\n"
            + "if (Get-Process -Id $childPid -ErrorAction SilentlyContinue) { exit 92 }\n"
            + '[IO.File]::WriteAllText(' + _ps_literal(b_marker) + ", 'earlier child exited')\nexit 37\n")
        c_marker = workspace / 'C-restart-result.txt'
        c_script = write_script('C-restart', script_guard('C')
            + 'Remove-Item -LiteralPath $fixtureKey\n'
            + '[IO.File]::WriteAllText(' + _ps_literal(c_marker) + ", 'restart requested; no reboot performed')\nexit 3010\n")
        d_marker = workspace / 'D-should-not-start.txt'
        d_script = write_script('D-unstarted', script_guard('D')
            + '[IO.File]::WriteAllText(' + _ps_literal(d_marker) + ", 'unexpected execution')\nexit 0\n")
        entries = [register(label, script) for label, script in
                   [('A', a_script), ('B', b_script), ('C', c_script), ('D', d_script)]]
        journal = workspace / 'program-removal.json'
        queue = ProgramQueue(journal, wait_limit=15, poll_interval=.05)
        queues.append(queue)
        prepared = queue.prepare(entries)
        check('review_persisted_before_any_vendor_launch', journal.is_file()
              and all(item['status'] == 'queued' and item['process'] is None for item in prepared['items'])
              and not a_parent.exists())
        parent_exited_with_child_running = False

        def progress(value):
            nonlocal parent_exited_with_child_running
            first = value['program_queue']['items'][0]
            if (first['status'] == 'running' and (first.get('process') or {}).get('exit_code') == 0
                    and a_started.exists() and not a_done.exists()):
                parent_exited_with_child_running = True

        result = queue.run(threading.Event(), progress)
        state = result['queue']
        report['queue'] = state
        check('parent_exit_did_not_end_child_monitoring', parent_exited_with_child_running)
        check('next_uninstaller_started_after_prior_child_exit', b_marker.is_file()
              and state['items'][1]['exit_code'] == 37)
        check('real_job_queue_reports_each_outcome', [item['status'] for item in state['items']]
              == ['success', 'failed', 'restart_required', 'cancelled'])
        check('restart_request_stops_remaining_queue_without_reboot', state['state'] == 'needs_review'
              and state['items'][2]['exit_code'] == 3010 and c_marker.is_file()
              and state['items'][3]['process'] is None and not d_marker.exists())
        check('successful_fixture_registrations_absent', all(
            uninstaller.read_program_registration(entries[index]) is None for index in (0, 2)))
        check('failed_and_unstarted_registrations_preserved', all(
            uninstaller.read_program_registration(entries[index]) is not None for index in (1, 3)))
        saved = json.loads(journal.read_text(encoding='utf-8'))
        check('final_journal_matches_observed_outcomes', saved == state and saved['owner'] is None
              and all(item.get('started_at') and item.get('finished_at') for item in saved['items'][:3]))
        custody = []
        for item in saved['items'][:3]:
            process = item['process']
            receipt = json.loads(Path(process['monitor_path']).with_suffix('.result.json').read_text(encoding='utf-8'))
            custody.append(receipt.get('complete') is True and all(
                receipt.get(field) == process.get(field) for field in ('job_name', 'pid', 'created', 'exit_code')))
        check('independent_monitors_saved_exact_process_outcomes', all(custody))
        check('bootstrap_parent_launched_once', len(a_parent.read_text(encoding='utf-8-sig').splitlines()) == 1)

        # Drop every desktop monitor handle and recover only from the journal
        # and independent helper. This does not claim a literal desktop crash.
        e_script, e_parent, e_started, e_done = bootstrap('E', delay_ms=3500)
        e_entry = register('E', e_script)
        paused_path = workspace / 'paused-removal.json'
        paused = ProgramQueue(paused_path, wait_limit=1, poll_interval=.02)
        queues.append(paused)
        paused.prepare([e_entry])
        first = paused.run(threading.Event())['queue']
        check('bounded_wait_preserves_running_vendor', first['state'] == 'awaiting_completion'
              and first['items'][0]['status'] == 'awaiting_completion' and not e_done.exists())
        for monitor in paused._monitors.values():
            monitor.close()
        paused._monitors.clear()
        recovered = ProgramQueue(paused_path, wait_limit=15, poll_interval=.02)
        queues.append(recovered)
        recovered_state = recovered.snapshot()
        check('new_queue_recovers_monitor_from_durable_journal',
              recovered_state['state'] == 'awaiting_completion'
              and recovered_state['items'][0]['status'] == 'awaiting_completion'
              and recovered_state['items'][0]['process'] == first['items'][0]['process'])
        resumed = recovered.run(threading.Event())['queue']
        report['resumed_queue'] = resumed
        check('resume_monitors_existing_vendor_without_relaunch', resumed['items'][0]['status'] == 'success'
              and e_started.is_file() and e_done.is_file()
              and len(e_parent.read_text(encoding='utf-8-sig').splitlines()) == 1)
        report['desktop_handle_recovery_tested'] = True
        report['ok'] = True
    except Exception as error:
        report['error'] = str(error)
    finally:
        cleanup_errors = []
        # Fixtures have bounded scripts. Allow owned children to finish, release
        # only their handles, and never terminate a vendor process as cleanup.
        for queue in queues:
            for monitor in list(queue._monitors.values()):
                try:
                    deadline = time.monotonic() + 8
                    while not monitor.poll()['complete'] and time.monotonic() < deadline:
                        time.sleep(.05)
                    if not monitor.poll()['complete']:
                        cleanup_errors.append('An owned fixture process is still running.')
                    monitor.close()
                except Exception as error:
                    cleanup_errors.append(str(error))
            queue._monitors.clear()
        for path in created:
            try:
                try:
                    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
                except FileNotFoundError:
                    continue
                with key:
                    owner, _ = winreg.QueryValueEx(key, 'AcceptanceOwner')
                    if owner != run_id:
                        raise RuntimeError('Fixture key changed ownership; cleanup left it untouched.')
                # All fixtures are leaf keys. A foreign subkey prevents deletion.
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
            except Exception as error:
                cleanup_errors.append(str(error))
        report['checks'].append({'name': 'only_owned_fixture_registrations_cleaned',
                                 'passed': not cleanup_errors})
        if cleanup_errors:
            report['ok'] = False
            report['error'] += '\nFixture cleanup: ' + '; '.join(cleanup_errors)
        write()
    return 0 if report['ok'] else 1
