"""Bounded recovery qualification, explicitly separate from normal application use.

Maximum mode uses only labelled synthetic rows. Soak mode observes real read-only
collection for 900 seconds, preserves its evidence, and requests normal shutdown.
No foreign process, service, installer, profile or network action is performed.
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager, nullcontext
import ctypes
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys
import threading
import time
from uuid import uuid4

import psutil
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from final_zero.widgets import apply_theme
from foundry_monitor import VERSION
from foundry_monitor.replay import MAX_BYTES, MAX_PROCESSES, ReplayBuffer, prepare_process
from foundry_monitor.replay_qualification import (
    EventDispatchProbe, ResponsivenessTrace, finalize_responsiveness, qualified_application, source_binding,
)
from foundry_monitor.replay_storage import export_report, load_incident, save_incident
from foundry_monitor.window import MonitorWindow
from foundry_monitor.worker import QueryWorker

SOAK_SECONDS = 900
OPERATION_SECONDS = 300
COMMON_CHECKS = (
    'native_windows_packaged_or_source', 'overview_visible', 'historical_view_explicit',
    'saved_payload_fingerprint_exact', 'incident_reopened_exact', 'historical_scrub_identity',
    'historical_process_inspection', 'export_payload_fingerprint_exact', 'report_reopened_exact',
    'recorded_screenshot_saved', 'normal_shutdown_completed', 'deferred_window_destroyed', 'native_gui_responsive',
    'peak_total_working_set_below_1_gib', 'native_window_destroyed',
)
IO_JOBS = ('incident-save', 'incident-open-incident', 'incident-report', 'incident-open-report')


def required_checks(mode):
    materialize = 'fixture-materialize' if mode == 'maximum' else 'real-materialize'
    names = [*COMMON_CHECKS, *(name+'_bounded_time' for name in (materialize, *IO_JOBS))]
    if mode == 'maximum':
        return names + ['near_cap_fixture_coverage', 'apply_recorded_fixture_responsive', 'historical_scrub_responsive',
                        *(name+'_responsive' for name in (materialize, *IO_JOBS))]
    return names + ['full_900_seconds_181_samples', 'steady_cpu_within_2_percent',
        'steady_rss_growth_within_64_mib', 'peak_live_working_set_below_512_mib', 'both_streams_continued',
        'retention_eviction_observed', 'live_frames_have_no_gap_or_error', 'pause_froze_collection',
        'steady_live_overview_responsive']


def payload_digest(payload, cancel=None):
    """Independent canonical fingerprint with bounded worker scheduling points."""
    digest = hashlib.sha256()
    size = 0
    for text in json.JSONEncoder(sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).iterencode(payload):
        data = text.encode('utf-8')
        digest.update(data)
        size += len(data)
        if size >= 65536:
            size = 0
            if cancel is not None and cancel.is_set():
                raise InterruptedError('Qualification fingerprint cancelled.')
            if threading.current_thread() is not threading.main_thread():
                time.sleep(.001)
    return digest.hexdigest()


MAXIMUM_WORKER_STAGE_NAMES = ('construct_process_rows', 'prepare_and_append_ring',
                              'capture_materialize', 'payload_digest')


def recovery_application(arguments, *, plain_qt):
    """Explicit QA-only control: plain mode must not inherit Python notify."""
    if type(plain_qt) is not bool:
        raise ValueError('The recovery Qt mode must be an explicit boolean.')
    app = QApplication.instance()
    if app is None:
        app = QApplication(arguments) if plain_qt else qualified_application(arguments)
    compatible = (type(app) is QApplication if plain_qt else
                  type(app).__dict__.get('_replay_notify_supported') is True)
    if not compatible:
        raise RuntimeError('Existing QApplication type conflicts with the requested recovery QA mode.')
    return app


class MaximumWorkerStages:
    """Four coarse worker spans; immutable plain metadata, no per-row hooks."""
    LIMIT = 8

    def __init__(self, trace):
        self.trace = trace
        self.completed_records = (0, ())

    @contextmanager
    def span(self, name):
        if name not in MAXIMUM_WORKER_STAGE_NAMES:
            raise ValueError('Unknown maximum-fixture stage.')
        begin = self.trace.clock()
        active = (name, begin)
        self.trace.worker_stage = active
        error_kind = ''
        try:
            yield
        except BaseException as error:
            error_kind = type(error).__name__[:80]
            raise
        finally:
            end = self.trace.clock()
            record = (name, begin, end, error_kind)
            completed, records = self.completed_records
            self.completed_records = (completed+1, (*records[-(self.LIMIT-1):], record))
            if self.trace.worker_stage is active:
                self.trace.worker_stage = None

    def snapshot(self):
        completed, records = self.completed_records  # One atomic snapshot, including cancellation.
        complete = (completed == len(MAXIMUM_WORKER_STAGE_NAMES) == len(records) and
                    tuple(row[0] for row in records) == MAXIMUM_WORKER_STAGE_NAMES and
                    all(not row[3] for row in records))
        return {'schema': 'shadow-state/maximum-worker-stages-v1', 'capacity': self.LIMIT,
            'complete': complete, 'completed': completed, 'dropped': max(0, completed-len(records)),
            'records': [{'name': row[0], 'start_seconds': round(row[1]-self.trace.started, 6),
                         'end_seconds': round(row[2]-self.trace.started, 6),
                         'cost_ms': (row[2]-row[1])*1000,
                         'status': 'error' if row[3] else 'completed', 'error_kind': row[3]} for row in records],
            'scope': 'Completed counts finalized spans including errors. Same monotonic origin as heartbeat; coarse existing fixture blocks only. '
                     'No row hooks, new yields or workload changes. Correlation does not identify a cause.'}


def maximum_fixture(cancel, *, stages=None):
    with stages.span('construct_process_rows') if stages is not None else nullcontext():
        rows = []
        for index in range(MAX_PROCESSES):
            if index % 1000 == 0 and cancel.is_set():
                raise InterruptedError('Owned maximum-size fixture cancelled.')
            rows.append({
                'pid': index + 10, 'ppid': 4, 'name': f'SYNTHETIC-{index:05d}.exe',
                'created': 1000. + index, 'native_created': 116444736000000000 + (1000 + index) * 10_000_000,
                'status': 'running', 'cpu_percent': (index % 20) / 10_000,
                'rss': 1024 * 1024 + index * 64, 'read_bps': float(index % 9 * 512),
                'write_bps': float(index % 5 * 256), 'num_threads': 2, 'num_handles': 8,
            })
    with stages.span('prepare_and_append_ring') if stages is not None else nullcontext():
        ring = ReplayBuffer(retention_seconds=3600)
        on_worker = threading.current_thread() is not threading.main_thread()
        for index in range(32):
            if cancel.is_set():
                raise InterruptedError('Owned maximum-size fixture cancelled.')
            raw = {'sampled_at': float(index + 1), 'rows': rows, 'logical_cpus': 16,
                   'recorded_at_utc': '2026-11-04T00:00:00+00:00', 'source': 'Process sampler'}
            ring.add_process(raw, prepared=prepare_process(raw))
            if on_worker:
                time.sleep(.001)
    with stages.span('capture_materialize') if stages is not None else nullcontext():
        payload = ring.capture(selected_id=ring.frames[-1].id).materialize(cancel=cancel)
    with stages.span('payload_digest') if stages is not None else nullcontext():
        digest = payload_digest(payload, cancel)
    return {'payload': payload, 'digest': digest, 'fixture': {
        'synthetic': True, 'retained_frames': len(ring.frames), 'encoded_bytes': ring.bytes_used,
        'encoded_fraction': ring.bytes_used/MAX_BYTES, 'rejected_frames': ring.rejected_frames,
        'retained_rows': sum(len(frame['data'].get('rows', [])) for frame in payload['frames'])}}


def run(mode, report_path, *, plain_qt=False):
    path = Path(report_path).resolve()
    if mode not in ('maximum', 'soak') or path.exists():
        raise ValueError('Recovery qualification requires its named mode and a new report path.')
    path.parent.mkdir(parents=True, exist_ok=True)
    profile = path.parent / ('owned-recovery-' + uuid4().hex)
    profile.mkdir()
    app = recovery_application([sys.argv[0]], plain_qt=plain_qt)
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)
    class QualifiedWindow(MonitorWindow):
        def closeEvent(self, event):
            observer = getattr(self, 'qualification_trace', None)
            if observer is None:
                return super().closeEvent(event)
            with observer.span('recovery_close_event', force=True):
                return super().closeEvent(event)

    process = psutil.Process()
    threads_before = tuple(threading.enumerate())
    rss_before = process.memory_info().rss
    construction_started = time.perf_counter()
    window = QualifiedWindow(enable_tray=True, profile_dir=profile)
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
    window.setWindowTitle('Shadow State recovery · '+('SYNTHETIC maximum-size qualification' if mode == 'maximum' else 'REAL collection continuity qualification'))
    binding = source_binding()
    native = ctypes.WinDLL('user32', use_last_error=True)
    native.IsWindowVisible.argtypes = [ctypes.c_void_p]
    native.IsWindowVisible.restype = ctypes.c_bool
    native.IsWindow.argtypes = [ctypes.c_void_p]
    native.IsWindow.restype = ctypes.c_bool
    identity = process.create_time()
    trace = ResponsivenessTrace()
    event_probe = None if plain_qt else EventDispatchProbe(trace)
    trace.event_probe = event_probe
    if event_probe is not None:
        event_probe.attach(app)
        event_probe.register_window_roles(window)
    worker_stages = MaximumWorkerStages(trace) if mode == 'maximum' else None
    window.qualification_trace = trace
    trace.phase('recovery_window_show_requested')
    trace.start_watchdog()
    window.show()
    window.tabs.setCurrentWidget(window.overview)
    trace.phase('recovery_window_shown')
    native_window = int(window.winId())
    for owner, name, label in ((window, '_save_view', 'recovery_save_view'),
                              (window.tray, 'stop', 'recovery_tray_stop'),
                              (window.system_workspace, 'shutdown', 'recovery_system_shutdown')):
        original = getattr(owner, name)
        def timed_shutdown(*args, operation=original, phase=label, **kwargs):
            with trace.span(phase, force=True):
                return operation(*args, **kwargs)
        setattr(owner, name, timed_shutdown)
    report = {'schema': 'shadow-state/recovery-qualification-v1', 'version': VERSION, 'mode': mode,
        'ok': False, 'error': '', 'checks': [], 'operations': [], 'observations': [], 'frames': [],
        'samples': [], 'execution_binding': binding, 'packaged': bool(getattr(sys, 'frozen', False)),
        'qt_platform': app.platformName(), 'profile': str(profile), 'startup_measurements': startup_measurements,
        'qt_event_probe_mode': 'plain' if plain_qt else 'instrumented',
        'qt_application_kind': 'plain-QApplication' if plain_qt else 'instrumented-QApplication',
        'qt_event_probe_required': not plain_qt,
        'qt_control_scope': 'Explicit QA-only observer control. Plain mode has no Python notify override or dispatcher hooks; '
                            'heartbeat, watchdog, fixture, worker, limits and final checks are unchanged. Not a release or source-suite waiver.',
        'scope': 'Owned local qualification only. Synthetic maximum mode is labelled; soak mode observes real collection. No foreign controls or uploads.'}
    state = {'stage': 'starting', 'seen': set(), 'last_stream_at': {}, 'last_progress': -1,
             'payload': None, 'digest': '', 'job': None, 'closing': False, 'destroyed': False,
             'operation_gap': 0., 'steady_gap': 0., 'peak_rss': 0., 'sample_index': 0}
    worker = QueryWorker(window)
    if event_probe is not None:
        event_probe.register_role(worker.timer, 'qa.recovery.worker.delivery')
    progress_path = path.with_suffix('.progress.jsonl')
    progress = progress_path.open('x', encoding='utf-8')
    incident_path, export_path = path.with_suffix('.ssincident'), path.with_suffix('.diagnostic.json')

    def check(name, condition):
        passed = bool(condition)
        report['checks'].append({'name': name, 'passed': passed})
        if not passed:
            raise AssertionError(name)

    def heartbeat():
        gap = trace.tick()
        if state['job']:
            state['operation_gap'] = max(state['operation_gap'], gap)
        if state['stage'] == 'collecting':
            state['steady_gap'] = max(state['steady_gap'], gap)

    beat = QTimer()
    beat.setInterval(16)
    beat.timeout.connect(heartbeat)
    beat.start()

    def finish(error=''):
        if state['closing']:
            return
        state['closing'] = True
        state['stage'] = 'closing'
        report['error'] = str(error)
        timer.stop()
        trace.phase('recovery_normal_close_requested')
        state['close_started'] = time.monotonic()
        if error:
            window.replay_worker.cancel.set()
        state['owned_threads'] = [query.thread for query in window.findChildren(QueryWorker) if query.thread]
        if window.tray.sampler.thread:
            state['owned_threads'].append(window.tray.sampler.thread)
        for page in window.system_workspace.extra_pages.values():
            writer = getattr(page, 'writer', None)
            if writer is not None:
                state['owned_threads'].append(writer.thread)
        worker.stop()
        with trace.span('recovery_request_quit', force=True):
            window.request_quit()
        QTimer.singleShot(25, closed)

    def destroyed(*_):
        state['destroyed'] = True
        trace.phase('recovery_window_destroyed')
        QTimer.singleShot(25, lambda: app.exit(0))

    window.destroyed.connect(destroyed)
    app.aboutToQuit.connect(lambda: trace.pending('recovery_qt_about_to_quit'))

    def closed():
        alive = any(thread.is_alive() for thread in state['owned_threads'])
        if not window._shutdown_complete or window.replay_worker.active or alive:
            if time.monotonic()-state['close_started'] > 30:
                report['error'] = report['error'] or 'Normal shutdown exceeded 30 seconds.'
                app.exit(1)
                return
            QTimer.singleShot(25, closed)
            return
        report['checks'].append({'name': 'normal_shutdown_completed', 'passed': True})
        trace.phase('recovery_delete_later_requested')
        window.deleteLater()

    def begin_job(name, operation, *, internal=False):
        label = name+'-'+state['opening'] if name == 'incident-open' else name
        trace.phase(label+'_begin')
        state['job'] = {'name': label, 'started': time.monotonic()}
        state['operation_gap'] = 0.
        accepted = worker.submit(name, operation) if internal else window._replay_io(name, operation, cancellable=True)
        if not accepted:
            raise RuntimeError('Qualification operation was not accepted: '+name)

    def end_job(error):
        job = state['job']
        trace.pending(job['name']+'_delivery')
        state['operation_gap'] = max(state['operation_gap'], time.monotonic()-trace.last_tick)
        seconds = time.monotonic()-job['started']
        report['operations'].append({'name': job['name'], 'seconds': seconds,
            'max_heartbeat_gap_ms': state['operation_gap']*1000, 'error': error})
        state['job'] = None
        trace.phase(job['name']+'_end')
        if error:
            raise RuntimeError(error)
        check(job['name']+'_bounded_time', seconds < OPERATION_SECONDS)
        if mode == 'maximum':
            check(job['name']+'_responsive', state['operation_gap'] < .250)

    def capture_real(cancel):
        if cancel.is_set():
            raise InterruptedError('Capture cancelled.')
        payload = state['capture'].materialize(cancel=cancel)
        return {'payload': payload, 'digest': payload_digest(payload, cancel)}

    def begin_flow(result):
        state['payload'], state['digest'] = result['payload'], result['digest']
        if mode == 'maximum':
            report['fixture'] = result['fixture']
            check('near_cap_fixture_coverage', .95 <= result['fixture']['encoded_fraction'] <= 1 and
                  result['fixture']['retained_rows'] >= 90000 and result['fixture']['rejected_frames'] == 0)
        before_render = time.monotonic()
        with trace.span('apply_recorded_fixture', force=True):
            window.overview.set_incident(state['payload'], validated=True)
        if mode == 'maximum':
            check('apply_recorded_fixture_responsive', time.monotonic()-before_render < .250)
        check('historical_view_explicit', window.overview.is_replay and window.paused and
              'REPLAY' in window.overview.view_state.text())
        state['stage'] = 'persisting'
        begin_job('incident-save', lambda cancel: save_incident(incident_path, state['payload'], cancel=cancel))

    def load_checked(source, cancel):
        payload = load_incident(source, cancel=cancel)
        if payload_digest(payload, cancel) != state['digest']:
            raise AssertionError('Reopened payload differs from the captured evidence.')
        return payload

    def on_internal(name, result, error):
        try:
            end_job(error)
            if name in ('fixture-materialize', 'real-materialize'):
                begin_flow(result)
        except Exception as failure:
            finish(f'{type(failure).__name__}: {failure}')

    def on_io(name, result, error):
        try:
            end_job(error)
            if name == 'incident-save':
                check('saved_payload_fingerprint_exact', result['payload_sha256'] == state['digest'])
                state['opening'] = 'incident'
                begin_job('incident-open', lambda cancel: load_checked(incident_path, cancel))
            elif name == 'incident-open' and state['opening'] == 'incident':
                check('incident_reopened_exact', not window.replay_io_error and window.overview.imported)
                ids = [frame['id'] for frame in state['payload']['frames']]
                before_scrub = time.monotonic()
                with trace.span('historical_scrub_and_inspect', force=True):
                    window.overview.select_frame(ids[0])
                    check('historical_scrub_identity', window.overview.selected_frame_id == ids[0])
                    window.overview.select_frame(state['payload']['selected_id'])
                    rows = window.overview.process_model.rows
                    row_index = next(index for index, row in enumerate(rows) if row['identity_quality'] == 'native')
                    index = window.overview.process_model.index(row_index, 0)
                    window.overview._process_detail(index)
                if mode == 'maximum':
                    check('historical_scrub_responsive', time.monotonic()-before_scrub < .250)
                check('historical_process_inspection', window.overview.process_model.rowCount() > 0 and
                      rows[row_index]['identity'] in window.overview.detail.toPlainText())
                begin_job('incident-report', lambda cancel: export_report(export_path, state['payload'], cancel=cancel))
            elif name == 'incident-report':
                check('export_payload_fingerprint_exact', result['payload_sha256'] == state['digest'])
                state['opening'] = 'report'
                begin_job('incident-open', lambda cancel: load_checked(export_path, cancel))
            else:
                check('report_reopened_exact', not window.replay_io_error and window.overview.imported)
                with trace.span('recovery_evidence_screenshot', force=True):
                    check('recorded_screenshot_saved', window.grab().save(str(path.with_suffix('.replay.png'))))
                finish()
        except Exception as failure:
            finish(f'{type(failure).__name__}: {failure}')

    worker.finished.connect(on_internal)
    window.replay_worker.finished.connect(on_io)

    def observe_frames():
        frames = tuple(window.replay.frames)
        for frame in frames:
            if frame.id in state['seen']:
                continue
            state['seen'].add(frame.id)
            previous = state['last_stream_at'].get(frame.stream, float('-inf'))
            if frame.sampled_at <= previous:
                raise AssertionError('A real stream regressed or repeated capture time.')
            state['last_stream_at'][frame.stream] = frame.sampled_at
            report['frames'].append({'id': frame.id, 'stream': frame.stream, 'sampled_at': frame.sampled_at,
                'utc': frame.recorded_at_utc, 'status': frame.status, 'process_count': frame.summary.get('process_count')})
        if (window.replay.bytes_used > window.replay.max_bytes or
                len(frames) > window.replay.max_frames or window.replay.rejected_frames):
            raise AssertionError('Live ring exceeded capacity or rejected a new sample.')
        if frames and frames[-1].sampled_at-frames[0].sampled_at > window.replay.retention_seconds:
            raise AssertionError('Live retention exceeded its configured duration.')
        return frames

    def sample_resource(elapsed, frames):
        info = process.memory_info()
        peak = getattr(info, 'peak_wset', info.rss)/1024**2
        state['peak_rss'] = max(state['peak_rss'], peak)
        latest = {stream: next((frame for frame in reversed(frames) if frame.stream == stream), None)
                  for stream in ('process', 'system')}
        row = {'index': state['sample_index'], 'elapsed_seconds': elapsed, 'cpu_total_seconds': sum(process.cpu_times()[:2]),
               'rss_mib': info.rss/1024**2, 'peak_rss_mib': peak, 'pid': process.pid, 'created': process.create_time(),
               'retained_frames': len(frames), 'retained_bytes': window.replay.bytes_used,
               'retention_seconds': window.replay.retention_seconds, 'max_bytes': window.replay.max_bytes,
               'max_frames': window.replay.max_frames, 'rejected_frames': window.replay.rejected_frames,
               'first_retained_at': frames[0].sampled_at if frames else None,
               'last_retained_at': frames[-1].sampled_at if frames else None,
               'evicted_frames': window.replay.evicted_frames, 'live_state': window.overview.collection_state.text(),
               'first_retained_id': frames[0].id if frames else None,
               'latest': {stream: {'id': frame.id, 'sampled_at': frame.sampled_at,
                          'age_seconds': time.monotonic()-frame.sampled_at} if frame else None
                          for stream, frame in latest.items()}}
        report['samples'].append(row)
        progress.write(json.dumps(row)+'\n')
        progress.flush()
        state['sample_index'] += 1
        if row['created'] != identity or peak >= 512:
            raise AssertionError('Live identity or 512 MiB resource condition failed.')
        if elapsed >= 10 and (window.paused or 'LIVE' not in row['live_state'] or
                              any(value is None or value['age_seconds'] > 5 for value in row['latest'].values())):
            raise AssertionError('Real collection became paused, stale or unavailable.')

    def conclude_soak():
        state['steady_gap'] = max(state['steady_gap'], trace.pending('steady_collection_end'))
        samples = report['samples']
        check('full_900_seconds_181_samples', len(samples) == 181 and samples[-1]['elapsed_seconds'] >= SOAK_SECONDS)
        steady_cpu = 100*(samples[180]['cpu_total_seconds']-samples[60]['cpu_total_seconds']) / (
            samples[180]['elapsed_seconds']-samples[60]['elapsed_seconds'])/(os.cpu_count() or 1)
        growth = statistics.median(row['rss_mib'] for row in samples[168:181])-statistics.median(row['rss_mib'] for row in samples[60:73])
        check('steady_cpu_within_2_percent', steady_cpu <= 2)
        check('steady_rss_growth_within_64_mib', growth <= 64)
        check('peak_live_working_set_below_512_mib', state['peak_rss'] < 512)
        check('both_streams_continued', all(sum(row['stream'] == stream for row in report['frames']) >= 600 for stream in ('process', 'system')))
        check('retention_eviction_observed', samples[-1]['evicted_frames'] > 0 and samples[-1]['first_retained_id'] != samples[60]['first_retained_id'])
        check('live_frames_have_no_gap_or_error', not any(row['status'] in ('gap', 'error') for row in report['frames']))
        report['live_measurements'] = {'seconds': samples[-1]['elapsed_seconds'], 'logical_cpus': os.cpu_count() or 1,
            'steady_cpu_percent_guest_capacity': steady_cpu, 'median_rss_growth_mib': growth,
            'peak_rss_mib': state['peak_rss'], 'heartbeat_max_ms': state['steady_gap']*1000,
            'frame_counts': dict(Counter(row['stream'] for row in report['frames']))}
        window.set_paused(True)
        state['pause_at'] = time.monotonic()
        state['pause_sequence'] = window.replay.sequence
        state['stage'] = 'paused'

    def step():
        try:
            now = time.monotonic()
            info = process.memory_info()
            if getattr(info, 'peak_wset', info.rss) >= 1024**3:
                raise MemoryError('Qualification crossed its 1 GiB process guard.')
            if state['job'] and now-state['job']['started'] >= OPERATION_SECONDS:
                raise TimeoutError('Owned operation exceeded 300 seconds.')
            if state['stage'] == 'starting' and now-trace.started >= 4:
                check('native_windows_packaged_or_source', app.platformName() == 'windows')
                check('overview_visible', window.isVisible() and native.IsWindowVisible(native_window) and
                      window.tabs.currentWidget() is window.overview)
                if mode == 'maximum':
                    window.set_paused(True)
                    state['stage'] = 'fixture'
                    begin_job('fixture-materialize', lambda cancel: maximum_fixture(cancel, stages=worker_stages), internal=True)
                else:
                    state['stage'] = 'collecting'
                    state['soak_start'] = now
                    trace.phase('real_900_second_collection_started')
            if state['stage'] == 'collecting':
                elapsed = now-state['soak_start']
                frames = observe_frames()
                if state['sample_index'] <= 180 and elapsed >= state['sample_index']*5:
                    sample_resource(elapsed, frames)
                if state['sample_index'] == 181:
                    conclude_soak()
            elif state['stage'] == 'paused' and now-state['pause_at'] >= 2:
                check('pause_froze_collection', window.paused and window.replay.sequence == state['pause_sequence'])
                selected = next(frame.id for frame in reversed(window.replay.frames) if frame.stream == 'process' and frame.status not in ('gap', 'error'))
                state['capture'] = window.replay.capture(selected_id=selected)
                state['stage'] = 'materializing'
                begin_job('real-materialize', capture_real, internal=True)
        except Exception as failure:
            finish(f'{type(failure).__name__}: {failure}')

    timer = QTimer()
    timer.setInterval(100)
    timer.timeout.connect(step)
    timer.start()
    report['qt_provisional_exit'] = app.exec()
    if report['qt_provisional_exit'] != 0:
        report['error'] = report['error'] or 'Qt returned an unexpected nonzero provisional result.'
    trace.phase('recovery_event_loop_returned')
    trace.pending('recovery_event_loop_exit_pending')
    beat.stop()
    trace.stop_watchdog()
    if event_probe is not None:
        event_probe.detach()
    progress.close()
    report['qt_event_diagnostics'] = event_probe.snapshot() if event_probe is not None else None
    report['maximum_worker_stages'] = worker_stages.snapshot() if worker_stages is not None else None
    if event_probe is not None and (not event_probe.attached or event_probe.error_kind):
        report['error'] = '; '.join(filter(None, [report['error'],
            'Required Qt event diagnostic unavailable or failed: ' + (event_probe.error_kind or 'not attached')]))
    report['checks'].append({'name': 'deferred_window_destroyed', 'passed': state['destroyed']})
    report['checks'].append({'name': 'native_window_destroyed', 'passed': not native.IsWindow(native_window)})
    report['measurements'] = {'seconds': time.monotonic()-trace.started,
        'peak_working_set_mib': getattr(process.memory_info(), 'peak_wset', process.memory_info().rss)/1024**2}
    report['checks'].append({'name': 'peak_total_working_set_below_1_gib', 'passed': report['measurements']['peak_working_set_mib'] < 1024})
    report['artifacts'] = {'incident': str(incident_path), 'report': str(export_path), 'progress': str(progress_path)}
    code = finalize_responsiveness(report, trace, steady_gap_seconds=state['steady_gap'] if mode == 'soak' else None)
    actual_names = [row['name'] for row in report['checks']]
    report['expected_checks'] = required_checks(mode)
    if sorted(actual_names) != sorted(required_checks(mode)):
        report['ok'], report['native_exit'], code = False, 1, 1
        report['error'] = '; '.join(filter(None, [report['error'], 'Recovery check contract is incomplete or duplicated.']))
    with path.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    return code
