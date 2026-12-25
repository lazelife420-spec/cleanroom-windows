"""Read-only native replay acceptance with a self-exiting, test-owned child."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from uuid import uuid4

import psutil
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from final_zero.widgets import apply_theme
from foundry_monitor import VERSION
from foundry_monitor.replay_storage import export_report, load_incident, save_incident
from foundry_monitor.replay_qualification import (
    EventDispatchProbe, ResponsivenessTrace, finalize_responsiveness, qualified_application, source_binding,
)
from foundry_monitor.window import MonitorWindow
from foundry_monitor.worker import QueryWorker


def run(report_path):
    path = Path(report_path).resolve()
    if path.exists():
        raise ValueError('Replay acceptance requires a new report path.')
    path.parent.mkdir(parents=True, exist_ok=True)
    profile = path.parent / ('owned-profile-' + uuid4().hex)
    profile.mkdir()
    app = QApplication.instance() or qualified_application([sys.argv[0]])
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)
    trace = None

    class TracedWindow(MonitorWindow):
        def closeEvent(self, event):
            if trace is None:
                return super().closeEvent(event)
            with trace.span('shutdown.window_close_event', force=True):
                return super().closeEvent(event)

    process = psutil.Process()
    threads_before = tuple(threading.enumerate())
    rss_before = process.memory_info().rss
    construction_started = time.perf_counter()
    window = TracedWindow(enable_tray=False, profile_dir=profile)
    construction_ms = (time.perf_counter()-construction_started)*1000
    threads_after = tuple(threading.enumerate())
    startup_measurements = {
        'window_construction_ms': construction_ms,
        'python_threads_before': len(threads_before), 'python_threads_after': len(threads_after),
        'query_threads_before': sum(thread.name == 'Shadow State query' for thread in threads_before),
        'query_threads_after': sum(thread.name == 'Shadow State query' for thread in threads_after),
        'query_thread_name': 'Shadow State query',
        'rss_before_mib': rss_before/1024**2, 'rss_after_mib': process.memory_info().rss/1024**2,
        'scope': 'MonitorWindow construction, including its worker startup, before show and heartbeat collection. '
                 'Reported separately without a startup threshold; excludes imports, QApplication and theme setup, and is not total cold-launch time.',
    }
    window.setWindowTitle('Shadow State · real local collection · test closes automatically')
    binding = source_binding()
    trace = ResponsivenessTrace()
    event_probe = EventDispatchProbe(trace)
    trace.event_probe = event_probe
    event_probe.attach(app)
    event_probe.register_window_roles(window)
    trace.phase('replay_window_show_requested')
    trace.start_watchdog()
    window.show()
    trace.phase('replay_window_shown')
    started = trace.started
    baseline_cpu = sum(process.cpu_times()[:2])
    peak_rss = process.memory_info().rss
    ingest_ms = []
    report = {'ok': False, 'product': 'Shadow State', 'version': VERSION, 'checks': [], 'scope':
        'Real read-only native Windows collection and replay. One owned child exits itself. '
        'Local isolated profile and private diagnostic files; no owner process controls, install, upload or service changes.',
        'packaged': bool(getattr(sys, 'frozen', False)), 'qt_platform': app.platformName(),
        'dpr': window.devicePixelRatioF(), 'profile': str(profile), 'execution_binding': binding,
        'startup_measurements': startup_measurements}
    child = None
    state = {'stage': 0, 'finishing': False, 'window_destroyed': False}
    storage_originals = {}
    phases = {0: 'initial_live_collection', 8: 'steady_live_collection', 1: 'owned_child_collection',
              2: 'recorded_exit_observation', 3: 'incident_save', 4: 'incident_open',
              5: 'diagnostic_export', 9: 'diagnostic_reopen', 6: 'corruption_refusal', 7: 'resume_and_navigation'}
    trace.phase(phases[0])

    def check(name, condition):
        report['checks'].append({'name': name, 'passed': bool(condition)})
        if not condition:
            raise RuntimeError(name)

    for name in ('add_system', 'add_process'):
        original = getattr(window.replay, name)

        def timed(*args, operation=original, **kwargs):
            begin = time.perf_counter()
            try:
                return operation(*args, **kwargs)
            finally:
                ingest_ms.append((time.perf_counter()-begin)*1000)
        setattr(window.replay, name, timed)

    for owner, name in ((window.overview, 'refresh'), (window.overview, 'set_incident'),
                        (window, '_render_processes')):
        original = getattr(owner, name)
        def timed_ui(*args, operation=original, key=name, **kwargs):
            begin = time.perf_counter()
            try:
                with trace.span('ui.' + key):
                    return operation(*args, **kwargs)
            finally:
                costs = report.setdefault('ui_method_max_ms', {})
                costs[key] = round(max(costs.get(key, 0), (time.perf_counter()-begin)*1000), 3)
        setattr(owner, name, timed_ui)

    from foundry_monitor import replay_storage
    for name in ('_canonical', '_strict_json', 'diagnostic_report', 'validate_incident'):
        original = getattr(replay_storage, name)
        storage_originals[name] = original
        def timed_storage(*args, operation=original, key=name, **kwargs):
            begin = time.perf_counter()
            try:
                return operation(*args, **kwargs)
            finally:
                cost = (time.perf_counter()-begin)*1000
                costs = report.setdefault('storage_max_ms', {})
                costs[key] = round(max(costs.get(key, 0), cost), 3)
                events = report.setdefault('storage_events', [])
                if cost > 20 and len(events) < 120:
                    events.append({'operation': key, 'start_seconds': round(begin-started, 3),
                                   'cost_ms': round(cost, 3), 'thread': threading.current_thread().name})
        setattr(replay_storage, name, timed_storage)

    shutdown_operations = [(window, '_save_view'), (window.tray, 'stop'), (window.tray.sampler, 'stop'),
                           (window.system_workspace, 'shutdown')]
    for key, page in window.system_workspace.extra_pages.items():
        shutdown_operations.append((page, 'shutdown'))
        if hasattr(page, 'sink'):
            shutdown_operations.append((page.sink, 'stop'))
        if hasattr(page, 'writer'):
            shutdown_operations.append((page.writer, 'stop'))
    for owner, name in shutdown_operations:
        original = getattr(owner, name)
        label = 'shutdown.' + type(owner).__name__ + '.' + name

        def timed_shutdown(*args, operation=original, key=label, **kwargs):
            with trace.span(key, force=True):
                return operation(*args, **kwargs)
        setattr(owner, name, timed_shutdown)

    def heartbeat():
        now = time.monotonic()
        gap = trace.tick()
        if state['stage'] == 8 and now-started >= state['steady_start']:
            state['steady_gap'] = max(state['steady_gap'], gap)

    beat = QTimer()
    beat.setInterval(16)
    beat.timeout.connect(heartbeat)
    beat.start()

    def deferred_cleanup_finished():
        trace.pending('after_deferred_window_cleanup')
        trace.phase('event_loop_exit_requested')
        # This is only Qt's provisional return. The real native result is
        # calculated after app.exec returns, never from this optimistic zero.
        app.exit(0)

    def window_destroyed(*_):
        state['window_destroyed'] = True
        trace.phase('window_destroyed_signal')
        # destroyed is emitted before QObject children finish destruction.
        # The next event-loop turn therefore follows that deferred cleanup.
        QTimer.singleShot(0, deferred_cleanup_finished)

    window.destroyed.connect(window_destroyed)
    app.aboutToQuit.connect(lambda: (trace.phase('qt_about_to_quit'), trace.pending('qt_about_to_quit')))

    def finish(error=''):
        if state['finishing']:
            return
        state['finishing'] = True
        report['error'] = str(error)
        timer.stop()
        trace.phase('shutdown_requested')
        state['owned_threads'] = [worker.thread for worker in window.findChildren(QueryWorker) if worker.thread]
        if window.tray.sampler.thread:
            state['owned_threads'].append(window.tray.sampler.thread)
        for page in window.system_workspace.extra_pages.values():
            writer = getattr(page, 'writer', None)
            if writer is not None:
                state['owned_threads'].append(writer.thread)
        with trace.span('shutdown.request_quit', force=True):
            window.request_quit()
        trace.phase('shutdown_wait_for_owned_work')

        def closed():
            alive = any(thread.is_alive() for thread in state['owned_threads'])
            if not window._shutdown_complete or alive or (child is not None and child.poll() is None):
                if time.monotonic()-started > 100:
                    report['error'] = report['error'] or 'Owned work did not shut down within its bounded test.'
                    trace.phase('shutdown_timeout')
                    app.exit(1)
                    return
                QTimer.singleShot(50, closed)
                return
            report['checks'].append({'name': 'owned_io_and_collectors_stopped', 'passed':
                not window.replay_worker.active and not window.tray.sampler.active and not alive})
            report['checks'].append({'name': 'owned_child_exited', 'passed': child is None or child.returncode == 0})
            state['retained_frames'] = len(window.replay.frames)
            state['retained_bytes'] = window.replay.bytes_used
            trace.phase('deferred_window_cleanup')
            with trace.span('shutdown.schedule_delete_later', force=True):
                window.deleteLater()
        QTimer.singleShot(50, closed)

    def write_report():
        elapsed = time.monotonic()-started
        cpu = sum(process.cpu_times()[:2])-baseline_cpu
        report['measurements'] = {'seconds': round(elapsed, 3),
            'cpu_one_core_percent': round(cpu/elapsed*100, 3),
            'cpu_whole_host_percent': round(cpu/elapsed/(os.cpu_count() or 1)*100, 4),
            'rss_peak_mib': round(peak_rss/1024**2, 3),
            'replay_ingest_max_ms': round(max(ingest_ms, default=0), 3),
            'retained_frames': state.get('retained_frames'), 'retained_encoded_bytes': state.get('retained_bytes')}
        report['steady_collection'] = state.get('steady_measurements')
        report['qt_event_diagnostics'] = event_probe.snapshot()
        if not event_probe.attached or event_probe.error_kind:
            report['error'] = '; '.join(filter(None, [report.get('error', ''),
                'Required Qt event diagnostic unavailable or failed: ' + (event_probe.error_kind or 'not attached')]))
        code = finalize_responsiveness(report, trace, steady_gap_seconds=state.get('steady_gap'))
        with path.open('x', encoding='utf-8') as stream:
            stream.write(json.dumps(report, indent=2)+'\n')
        return code

    def frames():
        return [frame.decode() for frame in window.replay.frames]

    def step():
        nonlocal child, peak_rss
        step_started = time.perf_counter()
        step_stage = state['stage']
        try:
            elapsed = time.monotonic()-started
            peak_rss = max(peak_rss, process.memory_info().rss)
            if elapsed > 90:
                raise TimeoutError('Native replay acceptance exceeded 90 seconds.')
            stage = state['stage']
            if stage == 0 and elapsed >= 4:
                check('native_windows_platform', app.platformName() == 'windows')
                user = ctypes.WinDLL('user32', use_last_error=True)
                user.IsWindowVisible.argtypes = [ctypes.c_void_p]
                user.IsWindowVisible.restype = ctypes.c_bool
                check('native_window_visible', window.isVisible() and user.IsWindowVisible(int(window.winId())))
                check('process_page_is_primary', window.tabs.currentWidget() is window.process_page)
                window.tabs.setCurrentWidget(window.overview)
                captured = frames()
                systems = [frame for frame in captured if frame['stream'] == 'system']
                processes = [frame for frame in captured if frame['stream'] == 'process']
                check('both_streams_real_and_timestamped', len(systems) >= 2 and len(processes) >= 2 and
                      all(frame['recorded_at_utc'] and frame['sampled_at'] > 0 for frame in captured))
                check('real_cpu_and_memory', any(frame['data'].get('cpu_percent') is not None and
                      frame['data'].get('ram_percent') is not None for frame in systems))
                check('native_creation_identity_retained', any(row.get('native_created') for row in processes[-1]['data']['rows']))
                check('no_extra_system_sampler', window.tray.replay_collection and window.tray.sampler.active)
                check('live_screenshot_saved', window.grab().save(str(path.with_suffix('.live.png'))))
                state.update(stage=8, steady_start=elapsed+1, steady_end=elapsed+16, steady_gap=0.,
                             steady_cpu=sum(process.cpu_times()[:2]), steady_at=time.monotonic())
            elif stage == 8 and elapsed >= state['steady_end']:
                state['steady_gap'] = max(state['steady_gap'], time.monotonic()-trace.last_tick)
                seconds = time.monotonic()-state['steady_at']
                core_cpu = (sum(process.cpu_times()[:2])-state['steady_cpu'])/seconds*100
                state['steady_measurements'] = {'seconds': round(seconds, 3),
                    'cpu_one_core_percent': round(core_cpu, 3),
                    'cpu_whole_host_percent': round(core_cpu/(os.cpu_count() or 1), 4),
                    'gui_max_gap_ms': round(state['steady_gap']*1000, 3),
                    'scope': 'Live Overview and both collectors, after startup; excludes screenshot/file-verification test work.'}
                check('steady_live_overview_responsive', state['steady_gap'] < .250)
                command = ([sys.executable, '--replay-fixture-child'] if getattr(sys, 'frozen', False) else
                           [sys.executable, str(Path(__file__).resolve().parents[1]/'foundry_monitor.py'), '--replay-fixture-child'])
                child = subprocess.Popen(command, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                state['child_started'] = elapsed
                state['stage'] = 1
            elif stage == 1 and elapsed >= state['child_started']+4:
                process_frames = [frame for frame in window.replay.frames if frame.stream == 'process']
                matched = [(frame, row) for frame in process_frames for row in frame.decode()['data'].get('rows', [])
                           if row['pid'] == child.pid]
                check('owned_child_observed', bool(matched))
                chosen, row = matched[-1]
                state['selected_id'], state['identity'] = chosen.id, row['identity']
                window.overview.select_frame(chosen.id)
                state['selected_data'] = window.overview.selected_data
                check('scrub_uses_recorded_process_generation', window.overview.is_replay and
                      any(item['identity'] == row['identity'] for item in window.overview.process_model.rows))
                state['stage'] = 2
            elif stage == 2 and child.poll() is not None and elapsed >= state['child_started']+11:
                check('selection_does_not_follow_live_arrivals', window.overview.selected_frame_id == state['selected_id'] and
                      window.overview.selected_data == state['selected_data'])
                observations = frames()
                events = [event for frame in observations for event in frame['events']]
                check('owned_exit_is_observed_not_live_pid', any(event.get('kind') == 'no_longer_observed' and
                      event.get('identity') == state['identity'] for event in events))
                check('historical_exited_process_still_inspectable', any(row['identity'] == state['identity']
                      for row in window.overview.process_model.rows))
                check('replay_has_no_live_action_buttons', not hasattr(window.overview, 'terminate_button') and
                      not hasattr(window.overview, 'inspect_button'))
                check('replay_screenshot_saved', window.grab().save(str(path.with_suffix('.replay.png'))))
                window.set_paused(True)
                state['paused_count'] = len(window.replay.frames)
                state['pause_time'] = elapsed
                capture = window.replay.capture(selected_id=state['selected_id'])
                state['incident'] = path.with_suffix('.ssincident')
                check('save_uses_background_worker', window._replay_io('incident-save', lambda:
                      save_incident(state['incident'], capture.materialize())))
                state['stage'] = 3
            elif stage == 3 and not window.replay_worker.active and elapsed >= state['pause_time']+1.2:
                check('pause_prevents_additional_samples', len(window.replay.frames) == state['paused_count'])
                check('pause_recorded_as_gap', any(frame.status == 'gap' for frame in window.replay.frames))
                check('incident_saved_without_error', state['incident'].exists() and not window.replay_io_error)
                check('open_uses_background_worker', window._replay_io('incident-open', lambda: load_incident(state['incident'])))
                state['stage'] = 4
            elif stage == 4 and not window.replay_worker.active:
                check('incident_reopened_verified', window.overview.imported and not window.replay_io_error)
                check('replay_roundtrip_exact_sample', window.overview.selected_data == state['selected_data'])
                check('paused_and_replay_states_separate', 'PAUSED' in window.overview.collection_state.text() and
                      'REPLAY' in window.overview.view_state.text())
                payload = window.overview.incident_payload()
                state['payload'] = payload
                check('privacy_allowlist', all(not {'executable', 'username', 'cmdline', 'environ', 'connections'} & set(row)
                      for frame in payload['frames'] for row in frame['data'].get('rows', [])))
                state['report_file'] = path.with_suffix('.diagnostic.json')
                check('export_uses_background_worker', window._replay_io('incident-report', lambda:
                      export_report(state['report_file'], payload)))
                state['stage'] = 5
            elif stage == 5 and not window.replay_worker.active:
                check('portable_report_exported', state['report_file'].exists() and not window.replay_io_error)
                check('portable_report_open_uses_background_worker', window._replay_io('incident-open', lambda:
                      load_incident(state['report_file'])))
                state['stage'] = 9
            elif stage == 9 and not window.replay_worker.active:
                check('portable_report_reopens', not window.replay_io_error and
                      window.overview.incident_payload() == state['payload'])
                document = {'format': 'shadow-state/report-v1', 'sha256': '0'*64, 'payload': {}, 'report': {}}
                state['corrupt'] = path.with_suffix('.corrupted-fixture.json')
                state['corrupt'].write_text(json.dumps(document), encoding='utf-8')
                window._replay_io('incident-open', lambda: load_incident(state['corrupt']))
                state['stage'] = 6
            elif stage == 6 and not window.replay_worker.active:
                check('corrupt_report_refused_without_view_loss', bool(window.replay_io_error) and
                      window.overview.selected_data == state['selected_data'])
                window.replay_io_error = ''
                window.overview.return_live()
                check('return_live_does_not_resume_paused_collection', not window.overview.is_replay and window.paused)
                window.set_paused(False)
                window.tabs.setCurrentWidget(window.process_page)
                check('process_workspace_preserved', window.tabs.currentWidget() is window.process_page and bool(window.rows))
                window.cpu_reading.click()
                check('performance_navigation_preserved', window.tabs.currentWidget() is window.performance_page)
                window.tabs.setCurrentWidget(window.system_workspace)
                check('system_workspace_preserved', window.tabs.currentWidget() is window.system_workspace)
                window.tabs.setCurrentWidget(window.overview)
                state['resume_time'] = elapsed
                state['stage'] = 7
            elif stage == 7 and elapsed > state['resume_time']+2:
                check('live_collection_resumed', len(window.replay.frames) > state['paused_count'])
                check('bounded_retention_bytes', window.replay.bytes_used <= window.replay.max_bytes)
                check('bounded_ingest_cost', max(ingest_ms, default=0) < 250)
                report['responsiveness_scope'] = 'Includes collection, native tables, replay, snapshots, test assertions, deferred window destruction and actual Qt event-loop return; not a long soak.'
                finish()
        except Exception as error:
            finish(f'{type(error).__name__}: {error}')
        finally:
            costs = report.setdefault('test_step_max_ms', {})
            key = str(step_stage)
            costs[key] = round(max(costs.get(key, 0), (time.perf_counter()-step_started)*1000), 3)
            if not state['finishing'] and state['stage'] != step_stage:
                trace.phase(phases[state['stage']])

    timer = QTimer()
    timer.setInterval(100)
    timer.timeout.connect(step)
    timer.start()
    qt_exit = app.exec()
    trace.phase('qt_event_loop_returned')
    trace.pending('qt_event_loop_returned')
    beat.stop()
    trace.stop_watchdog()
    event_probe.detach()
    for name, original in storage_originals.items():
        setattr(replay_storage, name, original)
    report['qt_provisional_exit'] = qt_exit
    report['checks'].append({'name': 'deferred_window_destroyed_before_final_decision', 'passed': state['window_destroyed']})
    if qt_exit != 0:
        report['error'] = report.get('error') or f'Qt exited with provisional code {qt_exit}.'
    return write_report()
