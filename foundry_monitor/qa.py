"""Packaged acceptance: real Qt, read-only Windows data, and one owned child."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil
from PySide6.QtCore import QObject, QTimer

from foundry_monitor.backend import ProcessIdentity, normalized_executable
from foundry_monitor.worker import QueryWorker


class MonitorAcceptance(QObject):
    def __init__(self, app, window, report_path, isolated):
        super().__init__(window)
        self.app, self.window = app, window
        self.path, self.isolated = Path(report_path), Path(isolated)
        self.report = {'ok': False, 'checks': [], 'error': '', 'scope':
            'Real native Qt and Windows read-only adapters. Process mutations affect only an inert child created by this test.'}
        self.child = self.inspector = None
        self.worker = QueryWorker(self)
        self.worker.finished.connect(self.completed)
        self.started = self.last_tick = time.monotonic()
        self.ticks, self.max_delay = 0, 0
        self.heartbeat = QTimer(self)
        self.heartbeat.setInterval(16)
        self.heartbeat.timeout.connect(self.tick)
        self.heartbeat.start()
        QTimer.singleShot(5000, self.start)

    def tick(self):
        now = time.monotonic()
        self.max_delay = max(self.max_delay, now - self.last_tick)
        self.last_tick = now
        self.ticks += 1

    def check(self, name, value):
        self.report['checks'].append({'name': name, 'passed': bool(value)})
        if not value:
            raise RuntimeError(name)

    def start(self):
        try:
            window = self.window
            window.tabs.setCurrentWidget(window.process_page)
            self.check('native_window_visible', window.isVisible())
            self.check('live_process_inventory', bool(window.rows))
            self.check('two_sample_cpu_readings', any(row['cpu_percent'] is not None for row in window.rows))
            self.report['heartbeat'] = {'ticks': self.ticks, 'maximum_gap_ms': round(self.max_delay * 1000, 2)}
            self.check('gui_heartbeat', self.ticks >= 50 and self.max_delay < 1)
            self.check('virtual_process_model', len(window.model.nodes) == len(window.rows))
            from foundry_monitor.process_model import ACTIVITY_LABELS, ACTIVITY_ROLE
            from PySide6.QtCore import Qt
            self.check('native_activity_colors', all(node.items[11].data(ACTIVITY_ROLE) in ACTIVITY_LABELS and
                node.items[11].data(Qt.ItemDataRole.BackgroundRole) is not None for node in window.model.nodes.values()))
            window.activity_buttons['busy'].click()
            self.check('activity_filters_wired', window.proxy.activity == 'busy' and
                all(not window.proxy.matches_row(node.row) or node.row['activity_busy'] for node in window.model.nodes.values()))
            own_pid = next(row['pid'] for row in window.rows if row['pid'] == os.getpid())
            window.focus_pid(own_pid)
            self.check('process_navigation_resets_activity_filter', window.proxy.activity == 'all' and
                window.selected_row() is not None and window.selected_row()['pid'] == own_pid)
            window.search.clear()
            window.cpu_reading.click()
            cpu_navigation = window.tabs.currentWidget() is window.performance_page and window.performance_page.tabs.currentIndex() == 1
            window.ram_reading.click()
            self.check('header_instruments_navigate', cpu_navigation and window.performance_page.tabs.currentIndex() == 0)
            from foundry_monitor.preferences import load_preferences
            settings = dict(window.tray.settings, icons=[{'mode': mode, 'style': 'graph'}
                for mode in ('cpu', 'ram', 'disk', 'network', 'gpu', 'logo')])
            window.tray.apply_settings(settings)
            loaded, warning = load_preferences(window.profile / 'preferences.json')
            self.check('six_custom_tray_preferences_roundtrip', not warning and len(loaded['icons']) == 6)
            selected = dict(settings, icons=[dict(settings['icons'][0], target='0')] + settings['icons'][1:])
            window.tray.apply_settings(selected)
            loaded, warning = load_preferences(window.profile / 'preferences.json')
            self.check('per_device_tray_source_roundtrip', not warning and loaded['icons'][0]['target'] == '0')
            window.tray.set_paused(True)
            self.check('tray_pause_controls_all_workspaces', window.paused and window.system_workspace.paused)
            window.pause_button.click()
            self.check('main_resume_controls_tray', not window.paused and not window.tray.paused and not window.system_workspace.paused)
            window.tabs.setCurrentWidget(window.performance_page)
            self.check('performance_workspace_wired', window.performance_page.isVisible())
            system = window.system_workspace
            self.check('system_workspaces_wired', len(system.pages) == 11 and system.tabs.count() == 13)
            session = system.extra_pages['session_journal']
            self.check('native_session_observer_registered', session.sink.registered)
            self.check('session_baseline_is_not_logon', any(row['kind'] == 'baseline' for row in session.rows) and
                       all(row['event'] != 'Logon' for row in session.rows if row['kind'] == 'baseline'))
            self.check('update_discovery_is_explicit', not system.extra_pages['available_updates'].worker.active and
                       'NOT SEARCHED' in system.extra_pages['available_updates'].status.text())
            command = [sys.executable, '--acceptance-child'] if getattr(sys, 'frozen', False) else [
                sys.executable, str(Path(__file__).resolve().parents[1] / 'foundry_monitor.py'), '--acceptance-child']
            self.child = subprocess.Popen(command, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            process = psutil.Process(self.child.pid)
            self.identity = ProcessIdentity(process.pid, process.create_time(), normalized_executable(process.exe()))
            self.worker.submit('inspect', self.inspect)
        except Exception as error:
            self.finish(error)

    def inspect(self, cancel):
        from foundry_monitor.process_tools import inspect_process
        return inspect_process(self.identity, cancel)

    def exercise(self, cancel):
        from foundry_monitor.process_tools import PRIORITIES, executable_evidence, recorded_action
        from foundry_monitor.system_panel import VIEWS
        from foundry_monitor.recording import SessionRecorder, export_records
        process = psutil.Process(self.child.pid)
        journal = self.window.profile / 'actions.jsonl'
        original_priority, original_affinity = process.nice(), process.cpu_affinity()
        def action(name, value=None):
            result = recorded_action(self.identity, name, value, journal)
            if result['state'] != 'completed':
                raise RuntimeError(name + ': ' + result['message'])
            return result
        try:
            action('priority', 'Below normal')
            self.check('owned_child_priority', process.nice() == PRIORITIES['Below normal'])
            action('priority', next(name for name, code in PRIORITIES.items() if code == original_priority))
            action('affinity', original_affinity[:1])
            self.check('owned_child_affinity', process.cpu_affinity() == original_affinity[:1])
            action('affinity', original_affinity)
            action('suspend')
            self.check('owned_child_suspend', process.status() == psutil.STATUS_STOPPED)
            action('resume')
            self.check('owned_child_resume', process.status() != psutil.STATUS_STOPPED)
            evidence = executable_evidence(self.identity, cancel)
            self.check('owned_executable_hash_and_cached_trust', len(evidence['sha256']) == 64 and bool(evidence['signature']))
        finally:
            if self.child.poll() is None:
                process.resume()
                process.nice(original_priority)
                process.cpu_affinity(original_affinity)
        action('terminate')
        self.child.wait(timeout=5)
        self.check('owned_child_terminated_with_record', journal.is_file())
        events = [json.loads(line) for line in journal.read_text(encoding='utf-8').splitlines()]
        self.check('process_actions_have_durable_outcomes', len(events) == 14 and all(event['state'] in ('requested', 'completed') for event in events))
        from foundry_monitor.windows_processes import WindowsProcessSampler
        sampler = WindowsProcessSampler()
        sample = sampler.sample(cancel)
        self.check('standalone_sampler', bool(sample['rows']))
        recorded = self.isolated / 'samples.csv'
        recorder = SessionRecorder(recorded)
        recorder.submit(sample['rows'])
        recorder.stop()
        self.check('recorded_samples_flushed', recorder.finished.wait(10) and not recorder.error and recorder.rows_written == len(sample['rows']))
        exported = export_records(self.isolated / 'snapshot.json', sample['rows'])
        self.check('snapshot_export_readable', len(json.loads(Path(exported['path']).read_text(encoding='utf-8'))['rows']) == len(sample['rows']))
        from foundry_monitor.handles import owned_handle_acceptance
        handle_report = owned_handle_acceptance(self.isolated, cancel)
        for check in handle_report['checks']:
            self.check(check['name'], check['passed'])
        self.report['handles'] = {key: value for key, value in handle_report.items() if key != 'checks'}
        from foundry_monitor.updates import discover_updates
        updates = discover_updates(cancel, online=False, timeout=15)
        self.check('cached_update_helper_completed', isinstance(updates.get('rows'), list) and
                   (not updates.get('unavailable') or any('HRESULT' in warning or 'deadline' in warning or
                    'timed out' in warning for warning in updates.get('warnings', []))))
        self.check('update_search_does_not_go_online', updates.get('online') is False)
        self.report['update_availability'] = {key: value for key, value in updates.items() if key != 'rows'}
        self.report['update_availability']['count'] = len(updates['rows'])
        inventories = {}
        for key, spec in VIEWS.items():
            result = spec[4](cancel)
            self.check('system_adapter_' + key, isinstance(result.get('rows'), list))
            inventories[key] = result
        self.check('services_available', bool(inventories['services']['rows']))
        self.report['system_inventory'] = {key: {'records': len(result['rows']), 'partial': result.get('partial', False),
            'unavailable': result.get('unavailable', 0), 'error': result.get('error', '')} for key, result in inventories.items()}
        return inventories

    def completed(self, name, result, error):
        if error:
            self.finish(RuntimeError(error))
            return
        try:
            window = self.window
            if name == 'inspect':
                from foundry_monitor.process_panel import ProcessInspector
                self.check('owned_child_inspection', result['identity'] == self.identity)
                self.check('owned_child_native_threads_modules_maps', bool(result['threads']) and bool(result['modules']) and bool(result['memory']))
                self.inspector = ProcessInspector(window, self.identity, auto_start=False, journal=window.profile / 'actions.jsonl')
                self.inspector.show()
                self.inspector._completed('details', result, '')
                self.check('inspector_tables_populated', all(self.inspector.tables[key].model.rowCount() > 0 for key in ('threads', 'modules', 'memory')))
                self.inspector.close()
                self.worker.submit('exercise', self.exercise)
            else:
                for key, inventory in result.items():
                    window.system_workspace._completed(key, inventory, '')
                self.check('system_tables_populated', window.system_workspace.pages['services'].model.rowCount() > 0)
                window.tabs.setCurrentWidget(window.performance_page)
                self.check('live_system_telemetry', window.tray.latest is not None and window.tray.latest.get('ram_percent') is not None)
                self.check('sensor_provider_status_explicit', isinstance(window.tray.latest.get('sensor_devices'), list) and
                           ('sensor_error' in window.tray.latest) and ('npu_error' in window.tray.latest))
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.check('performance_capture_saved', window.grab().save(str(self.path.with_name(self.path.stem + '-performance.png'))))
                window.tabs.setCurrentWidget(window.process_page)
                self.check('native_capture_saved', window.grab().save(str(self.path.with_suffix('.png'))))
                self.report['ok'] = True
                self.finish()
        except Exception as failure:
            self.finish(failure)

    def finish(self, error=None):
        self.heartbeat.stop()
        if error:
            self.report['error'] = str(error)
        if self.child is not None and self.child.poll() is None:
            try:
                psutil.Process(self.child.pid).resume()
                self.child.terminate()
                self.child.wait(timeout=5)
            except (psutil.Error, OSError, subprocess.TimeoutExpired):
                self.child.kill()
        self.report['elapsed_seconds'] = round(time.monotonic() - self.started, 3)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.report, indent=2), encoding='utf-8')
        self.window.request_quit()
        self.exit_when_closed()

    def exit_when_closed(self):
        if self.window._shutdown_complete:
            self.app.exit(0 if self.report['ok'] else 1)
        else:
            QTimer.singleShot(100, self.exit_when_closed)
