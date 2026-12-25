"""Bounded real-Windows Foundry Monitor runtime and tray acceptance.

The workload reads counters and uses an isolated temporary profile. It never
terminates processes, changes services or writes Windows registrations.
"""
from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import threading
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@lru_cache(maxsize=1)
def _is_window_visible_api():
    from ctypes import wintypes
    function = ctypes.WinDLL('user32', use_last_error=True).IsWindowVisible
    function.argtypes = [wintypes.HWND]
    function.restype = wintypes.BOOL
    return function


def native_window_visible(window):
    return os.name == 'nt' and bool(_is_window_visible_api()(int(window.winId())))


def _diagnostic_application_class(base, events, phase_label):
    """Time complete Qt dispatch only for explicitly instrumented QA runs."""
    class DiagnosticApplication(base):
        def notify(self, receiver, event):
            event_type = int(event.type())
            started = time.monotonic()
            try:
                return super().notify(receiver, event)
            finally:
                elapsed = (time.monotonic()-started)*1000
                if elapsed >= 40 and len(events) < 500:
                    # Dispatch may delete the QObject, so inspect only its
                    # Python class; do not call it or record content/labels.
                    events.append({'event_type': event_type, 'receiver_class': type(receiver).__name__,
                        'milliseconds': round(elapsed, 3), 'monotonic': round(started, 6),
                        'phase': phase_label['name'], 'thread': threading.current_thread().name})
    return DiagnosticApplication


def _phase_heartbeat_gaps(delivered, last_beat, finished_at):
    """A phase-end timer can run before the overdue heartbeat after a stall."""
    return sorted([*delivered, max(0.0, (finished_at-last_beat)*1000)])


def _resource_boundary_status(sample, generation, deadline, now):
    # A ready worker sample cannot excuse a GUI callback arriving too late.
    if now >= deadline:
        return 'expired'
    return 'ready' if sample is not None and sample.generation >= generation else 'waiting'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seconds', type=int, default=120)
    parser.add_argument('--diagnostics', action='store_true', help='Time slow Python callbacks for investigation.')
    parser.add_argument('--profile-process', action='store_true', help='Write a diagnostic cProfile for the Processes phase.')
    parser.add_argument('--device-channels', action='store_true', help='Qualify 0.3 device-selected tray channels, session journal and hardware sensors.')
    args = parser.parse_args(argv)
    if not 10 <= args.seconds <= 600:
        parser.error('--seconds must be 10–600.')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    report_path = output/'runtime-performance.json'
    if report_path.exists():
        parser.error('Use a new output directory.')
    profile = Path(tempfile.mkdtemp(prefix='foundry-monitor-performance-'))
    os.environ['LOCALAPPDATA'] = str(profile/'Local')
    os.environ.pop('QT_QPA_PLATFORM', None)
    import psutil
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from final_zero.widgets import apply_theme
    from foundry_monitor.window import MonitorWindow
    from foundry_monitor.tray import MonitorTray
    from foundry_monitor.performance import PerformancePage, HistoryGraph
    from foundry_monitor.counters import SystemCollector
    from foundry_monitor.windows_processes import WindowsProcessSampler
    from foundry_monitor.runtime_resources import ResourceSampler, BackgroundHeartbeat
    callback_timings, slow_heartbeats, close_events, slow_qt_events = [], [], [], []
    phase_label = {'name': 'construction'}
    close_original = MonitorWindow.closeEvent
    def observed_close(window, event):
        close_events.append({'at_utc': datetime.now(timezone.utc).isoformat(), 'phase': phase_label['name'],
            'spontaneous': event.spontaneous(), 'explicit_quit': window._explicit_quit,
            'already_closing': window._closing,
            'callsite': [f'{Path(frame.filename).name}:{frame.lineno}:{frame.name}' for frame in traceback.extract_stack(limit=6)]})
        close_original(window, event)
    MonitorWindow.closeEvent = observed_close
    # Bounded wall-time diagnostics distinguish a slow callback from a host
    # scheduling delay without a sampling profiler changing the workload.
    def instrument(cls, method):
        original = getattr(cls, method)
        def timed(*values, **kwargs):
            started = time.monotonic()
            try:
                return original(*values, **kwargs)
            finally:
                elapsed = (time.monotonic()-started)*1000
                if elapsed >= 40 and len(callback_timings) < 500:
                    callback_timings.append({'method': cls.__name__+'.'+method,
                        'milliseconds': round(elapsed, 3), 'phase': phase_label['name'],
                        'monotonic': round(started, 3), 'thread': threading.current_thread().name})
        setattr(cls, method, timed)
    if args.diagnostics:
        from foundry_monitor.windows_cpu import WindowsCpuProvider
        from foundry_monitor.windows_io import WindowsIoProvider
        for cls, methods in ((MonitorWindow, ('_completed', '_health', '_telemetry')),
                             (MonitorTray, ('_sample', '_paint_icons', '_health')),
                             (PerformancePage, ('update_snapshot',)), (HistoryGraph, ('paintEvent',)),
                             (SystemCollector, ('sample',)), (WindowsProcessSampler, ('sample',)),
                             (WindowsCpuProvider, ('cpu_times', 'virtual_memory', 'cpu_freq')),
                             (WindowsIoProvider, ('disk_io_counters', 'net_io_counters', 'net_if_stats', 'net_if_addrs'))):
            for method in methods:
                instrument(cls, method)
        for method in ('cpu_times', 'virtual_memory', 'disk_io_counters', 'net_io_counters',
                       'cpu_freq', 'net_if_stats', 'net_if_addrs'):
            instrument(psutil, method)
    import cProfile
    profiler = cProfile.Profile() if args.profile_process else None
    application_class = (_diagnostic_application_class(QApplication, slow_qt_events, phase_label)
                         if args.diagnostics else QApplication)
    app = application_class([])
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)
    window = MonitorWindow(profile_dir=profile/'Monitor')
    window.tabs.setCurrentWidget(window.process_page)
    window.setWindowTitle('Shadow State · read-only performance test · closes automatically')
    journal = window.system_workspace.extra_pages.get('session_journal')
    window.show()
    logical = os.cpu_count() or 1
    resources = ResourceSampler()
    background_heartbeat = BackgroundHeartbeat()
    report = {'ok': False, 'started_utc': datetime.now(timezone.utc).isoformat(),
              'windows': platform.platform(), 'qt_platform': app.platformName(),
              'device_pixel_ratio': window.devicePixelRatioF(),
              'logical_cpus': logical, 'profile': str(profile), 'phases': {}, 'checks': [],
              'slow_callbacks': callback_timings, 'slow_heartbeats': slow_heartbeats, 'close_events': close_events,
              'slow_qt_events': slow_qt_events, 'diagnostic_instrumentation': bool(args.diagnostics),
              'device_channels': args.device_channels,
              'scope': ('Packaged' if getattr(sys, 'frozen', False) else 'Source') +
                  ' whole-app native Qt plus real counters/tray; bounded read-only workload, not a 24-hour or reboot test.'}
    phases = [('warmup', 5), ('process_view', 15), ('hidden_from_processes', 10), ('six_icons_performance', args.seconds),
              ('hidden_monitoring', 10), ('paused', 5)]
    current = {}
    phase_index = -1
    heartbeat = {'last': time.monotonic(), 'gaps': []}

    def write():
        report['qa_resources'] = resources.diagnostics()
        report['background_heartbeat'] = background_heartbeat.diagnostics()
        report_path.write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')

    def beat():
        now = time.monotonic()
        if current:
            gap = (now-heartbeat['last'])*1000
            heartbeat['gaps'].append(gap)
            if gap > 100 and len(slow_heartbeats) < 500:
                slow_heartbeats.append({'milliseconds': round(gap, 3), 'phase': phase_label['name'],
                                        'monotonic': round(now, 3)})
        heartbeat['last'] = now

    def measure():
        if not current or report.get('stage') == 'aborted':
            return
        if window._shutdown_complete and report.get('stage') != 'complete':
            finish_phase()
            report.update(ok=False, stage='aborted', error='The test window closed before the workload completed.')
            write()
            app.exit(2)
            return
        if current['name'] == 'six_icons_performance' and (window.tabs.currentWidget() is not window.performance_page or window.performance_page.tabs.currentIndex() != 0):
            finish_phase()
            report.update(ok=False, stage='aborted', error='The selected workspace changed during the Performance workload.',
                          unexpected_workspace=window.tabs.currentIndex())
            write()
            window.request_quit()
            def finish_abort():
                if not window._shutdown_complete:
                    QTimer.singleShot(50, finish_abort)
                    return
                write()
                app.exit(2)
            finish_abort()
            return
        sample = resources.latest()
        if sample is not None and sample.observed_at >= current['start']:
            current['rss_peak'] = max(current['rss_peak'], sample.rss)
            current['handles_peak'] = max(current['handles_peak'], sample.handles)
        current['counter_workers'] = max(current['counter_workers'], sum(t.name == 'Foundry system counters' for t in threading.enumerate()))
        if window.last_sample != current['last_process_sample']:
            current['process_sample_changes'] += 1
            current['last_process_sample'] = window.last_sample

    def sampled(snapshot):
        if current:
            current['samples'] += 1
            current['valid_samples'] += int(snapshot.get('cpu_percent') is not None and snapshot.get('ram_percent') is not None)
            current['gpu_samples'] += int(snapshot.get('gpu_percent') is not None)
            current['gpu_memory_samples'] += int(bool(snapshot.get('gpu_memory')))
            current['thermal_samples'] += int(any(row.get('temperature_c') is not None for row in snapshot.get('sensor_devices', [])))

    window.tray.snapshotReady.connect(sampled)

    def finish_phase(resource=None):
        if not current:
            return
        finished_at = time.monotonic()
        if profiler is not None and current['name'] == 'process_view':
            profiler.disable()
            profiler.dump_stats(str(output/'process-profile.pstats'))
        resource = resource or resources.latest()
        if resource is None:
            return
        elapsed = max(0.000001, resource.observed_at-current['start'])
        cpu = resource.cpu_seconds-current['cpu']
        rss = resource.rss
        gaps = _phase_heartbeat_gaps(heartbeat['gaps'], heartbeat['last'], finished_at)
        terminal_gap = (finished_at-heartbeat['last'])*1000
        if terminal_gap > 100 and len(slow_heartbeats) < 500:
            slow_heartbeats.append({'milliseconds': round(terminal_gap, 3), 'phase': phase_label['name'],
                                    'monotonic': round(finished_at, 3), 'terminal': True})
        report['phases'][current['name']] = {
            'seconds': round(elapsed, 3),
            'cpu_one_core_percent': round(cpu/elapsed*100, 3),
            'cpu_host_normalized_percent': round(cpu/elapsed/logical*100, 4),
            'rss_start_mib': round(current['rss']/2**20, 3), 'rss_end_mib': round(rss/2**20, 3),
            'rss_peak_mib': round(max(current['rss_peak'], rss)/2**20, 3), 'rss_growth_mib': round((rss-current['rss'])/2**20, 3),
            'handles_start': current['handles'], 'handles_end': resource.handles,
            'handles_peak': max(current['handles_peak'], resource.handles), 'counter_workers': current['counter_workers'],
            'resource_start_monotonic': current['start'], 'resource_end_monotonic': resource.observed_at,
            'resource_start_uptime_ms': current['uptime_ms'], 'resource_end_uptime_ms': resource.uptime_ms,
            'resource_start_generation': current['resource_generation'], 'resource_end_generation': resource.generation,
            'resource_start_read_ms': current['resource_read_ms'],
            'resource_end_read_ms': round((resource.completed_at-resource.started_at)*1000, 3),
            'resource_start_native_reads': current['resource_native_reads'],
            'resource_end_native_reads': list(resource.reads),
            'heartbeat_max_gap_ms': round(max(gaps, default=0), 3),
            'heartbeat_p99_gap_ms': round(gaps[min(len(gaps)-1, int(len(gaps)*.99))], 3) if gaps else 0,
            'samples': current['samples'], 'valid_samples': current['valid_samples'],
            'gpu_samples': current['gpu_samples'], 'history_length': len(window.tray.history),
            'gpu_memory_samples': current['gpu_memory_samples'], 'thermal_samples': current['thermal_samples'],
            'session_listener': bool(journal and journal.sink.registered),
            'session_retained_rows': len(journal.rows) if journal else 0,
            'session_unsaved_rows': journal.writer.dropped if journal else None,
            'native_pointer_types_start': current['pointer_types'], 'native_pointer_types_end': len(ctypes._pointer_type_cache),
            'process_sample_changes': current['process_sample_changes'],
            'qt_window_visible': window.isVisible(), 'native_window_visible': native_window_visible(window),
            'process_count': len(window.rows),
            'tray_icons': len(window.tray.icons), 'sampler_active': window.tray.sampler.active}
        write()

    def fresh_resources(callback):
        """Asynchronous boundaries never use stale CPU/RSS/handle readings."""
        generation = resources.request()
        deadline = time.monotonic()+2.0
        def poll():
            sample = resources.latest()
            status = _resource_boundary_status(sample, generation, deadline, time.monotonic())
            if status == 'expired' or resources.diagnostics()['errors']:
                report.update(ok=False, stage='aborted',
                              error='The native QA resource worker did not return a fresh phase boundary.')
                write()
                window.request_quit()
                def finish_abort():
                    if not window._shutdown_complete:
                        QTimer.singleShot(50, finish_abort)
                        return
                    app.exit(2)
                finish_abort()
                return
            if status == 'ready':
                callback(sample)
                return
            QTimer.singleShot(10, poll)
        poll()

    def next_phase():
        if report.get('stage') == 'aborted':
            return
        if current:
            fresh_resources(advance_phase)
        else:
            advance_phase(None)

    def advance_phase(resource):
        nonlocal phase_index, current
        finish_phase(resource)
        current = {}
        phase_index += 1
        if phase_index >= len(phases):
            complete()
            return
        name, seconds = phases[phase_index]
        phase_label['name'] = name
        resources.set_phase(name)
        background_heartbeat.set_phase(name)
        if profiler is not None and name == 'process_view':
            profiler.enable()
        if name == 'hidden_from_processes':
            window.hide()
        elif name == 'six_icons_performance':
            icons = [{'mode': mode} for mode in ('cpu', 'ram', 'disk', 'network', 'gpu', 'logo')]
            if args.device_channels:
                recent = window.tray.history[-1] if window.tray.history else {}
                icons = [{'mode': 'cpu', 'target': '0'}, {'mode': 'ram'},
                    {'mode': 'disk', 'target': next(iter(recent.get('disk_history', {})), '')},
                    {'mode': 'network', 'target': next(iter(recent.get('network_history', {})), '')},
                    {'mode': 'gpu', 'target': next(iter(recent.get('gpu_history', {})), '')},
                    {'mode': 'gpu_memory', 'target': next(iter(recent.get('sensor_history', {})), '')}]
                report['selected_instruments'] = icons
            window.tray.apply_settings({'icons': icons,
                'interval_ms': 500, 'history_seconds': 120}, persist=False)
            window.tabs.setCurrentWidget(window.performance_page)
            window.show()
        elif name == 'hidden_monitoring':
            window.grab().save(str(output/'performance.png'))
            window.hide()
        elif name == 'paused':
            window.tray.set_paused(True)
        def start_phase(sample):
            nonlocal current
            current = {'name': name, 'start': sample.observed_at, 'cpu': sample.cpu_seconds, 'rss': sample.rss,
                       'rss_peak': sample.rss, 'handles': sample.handles, 'handles_peak': sample.handles,
                       'resource_generation': sample.generation,
                       'uptime_ms': sample.uptime_ms,
                       'resource_read_ms': round((sample.completed_at-sample.started_at)*1000, 3),
                       'resource_native_reads': list(sample.reads),
                       'pointer_types': len(ctypes._pointer_type_cache), 'process_sample_changes': 0,
                       'last_process_sample': window.last_sample,
                       'counter_workers': 0, 'samples': 0, 'valid_samples': 0, 'gpu_samples': 0,
                       'gpu_memory_samples': 0, 'thermal_samples': 0}
            heartbeat['gaps'].clear()
            heartbeat['last'] = time.monotonic()
            report['stage'] = name
            write()
            QTimer.singleShot(seconds*1000, next_phase)
        fresh_resources(start_phase)

    def complete():
        normal = report['phases']['process_view']
        hidden_processes = report['phases']['hidden_from_processes']
        active = report['phases']['six_icons_performance']
        hidden = report['phases']['hidden_monitoring']
        paused = report['phases']['paused']
        background = background_heartbeat.diagnostics()
        checks = {
            'native_windows_platform': app.platformName() == 'windows',
            'live_process_inventory': normal['process_count'] > 0,
            'process_window_is_natively_visible': normal['native_window_visible'],
            'process_ui_heartbeat_under_250ms': normal['heartbeat_max_gap_ms'] < 250,
            'process_cpu_under_30_percent_one_core': normal['cpu_one_core_percent'] < 30,
            'six_real_notification_icons': active['tray_icons'] == 6,
            'performance_window_is_natively_visible': active['native_window_visible'],
            'live_cpu_memory_counters': active['valid_samples'] >= max(5, args.seconds),
            'single_system_sampler': active['counter_workers'] == 1,
            'bounded_history': active['history_length'] <= 241,
            'native_counter_types_do_not_accumulate': active['native_pointer_types_end'] == active['native_pointer_types_start'],
            'memory_growth_under_32_mib': active['rss_growth_mib'] < 32,
            'peak_memory_under_350_mib': active['rss_peak_mib'] < 350,
            'cpu_under_30_percent_one_core': active['cpu_one_core_percent'] < 30,
            'ui_heartbeat_under_250ms': active['heartbeat_max_gap_ms'] < 250,
            'handles_bounded': active['handles_end']-active['handles_start'] < 40,
            'hidden_monitoring_continues': hidden['valid_samples'] >= 5 and not hidden['native_window_visible'],
            'hidden_process_inventory_does_not_poll': hidden_processes['process_sample_changes'] <= 1,
            'hidden_process_tray_stays_live': hidden_processes['valid_samples'] >= 5 and hidden_processes['sampler_active'],
            'pause_stops_system_sampler': not paused['sampler_active'] and paused['samples'] == 0,
            'tray_pause_synchronizes_whole_app': window.paused and window.system_workspace.paused,
            'no_extra_system_workers_when_paused': paused['counter_workers'] == 0,
            'native_capture_saved': (output/'performance.png').is_file(),
            'qa_resource_phase_boundaries_fresh': not resources.diagnostics()['errors'] and all(
                phase['resource_end_generation'] > phase['resource_start_generation'] and
                phase['resource_end_monotonic'] > phase['resource_start_monotonic']
                for phase in report['phases'].values()),
            'qa_background_heartbeat_recorded': not background['errors'] and all(
                background['phases'].get(name, {}).get('beats', 0) > 0 for name, _ in phases),
        }
        if args.device_channels:
            checks.update(session_listener_remains_live_when_counters_paused=paused['session_listener'],
                session_records_have_no_drops=paused['session_unsaved_rows'] == 0,
                initial_session_snapshot_is_present=bool(journal and any(row['kind'] == 'baseline' for row in journal.rows)),
                sensor_capability_is_explicit=bool(window.tray.latest.get('sensor_devices') or window.tray.latest.get('sensor_error')),
                npu_unavailable_is_explicit=bool(window.tray.latest.get('npu_error')))
            report['sensor_capabilities'] = {key: window.tray.latest.get(key) for key in
                ('sensor_error', 'gpu_memory_error', 'npu_error')}
        report['checks'] = [{'name': key, 'passed': bool(value)} for key, value in checks.items()]
        report['ok'] = all(checks.values())
        report['stage'] = 'complete'
        report['completed_utc'] = datetime.now(timezone.utc).isoformat()
        write()
        window.tray.stop()
        window._explicit_quit = True
        window.close()
        def finish_close():
            if not window._shutdown_complete:
                QTimer.singleShot(50, finish_close)
                return
            if args.device_channels:
                flushed = bool(journal and journal.writer.finished.is_set() and journal.writer.dropped == 0)
                report['checks'].append({'name': 'session_writer_flushed_before_exit', 'passed': flushed})
                report['ok'] = report['ok'] and flushed
                write()
            app.exit(0 if report['ok'] else 1)
        finish_close()

    heartbeat_timer = QTimer()
    heartbeat_timer.setInterval(16)
    heartbeat_timer.timeout.connect(beat)
    heartbeat_timer.start()
    resource_timer = QTimer()
    resource_timer.setInterval(200)
    resource_timer.timeout.connect(measure)
    resource_timer.start()
    QTimer.singleShot(0, next_phase)
    try:
        code = app.exec()
    finally:
        heartbeat_timer.stop()
        resource_timer.stop()
        stopped = resources.stop()
        heartbeat_stopped = background_heartbeat.stop()
        report['checks'].append({'name': 'qa_measurement_workers_stopped', 'passed': stopped and heartbeat_stopped})
        report['ok'] = report['ok'] and stopped and heartbeat_stopped
        write()
    if not report['ok'] and code == 0:
        code = 1
    print(report_path)
    return code


def run_runtime_acceptance(report_path):
    """Run the frozen app workload only in the prepared disposable guest."""
    from foundry_monitor.acceptance_guard import sandbox_manifest
    _, report_path = sandbox_manifest(report_path)
    # No writes, native counter queries or Qt initialization precede this guard.
    if not getattr(sys, 'frozen', False):
        raise PermissionError('Runtime guest acceptance requires the packaged Monitor executable.')
    output = report_path.with_name(report_path.stem + '-runtime')
    if output.exists():
        raise FileExistsError('Runtime acceptance requires a new artifact directory.')
    result = {'ok': False, 'checks': [], 'error': '',
        'scope': 'Prepared disposable Windows guest; packaged native Qt and read-only counters. Guest performance is not a bare-metal host measurement.'}
    with report_path.open('x', encoding='utf-8') as stream:
        try:
            code = main(['--output', str(output), '--seconds', '120', '--device-channels', '--diagnostics'])
            details = json.loads((output / 'runtime-performance.json').read_text(encoding='utf-8'))
            result.update(details)
            result['scope'] = 'Prepared disposable Windows guest; packaged native Qt and read-only counters. Guest performance is not a bare-metal host measurement.'
            result['return_code'] = code
            result['packaged'] = True
            capture = output / 'performance.png'
            result['capture_metadata'] = {'name': capture.name, 'present': capture.is_file()}
            if capture.is_file():
                import hashlib
                if capture.stat().st_size > 16 * 1024 * 1024:
                    raise ValueError('Runtime capture exceeds the metadata inspection bound.')
                data = capture.read_bytes()
                destination = report_path.with_suffix('.png')
                with destination.open('xb') as capture_output:
                    capture_output.write(data)
                    capture_output.flush()
                    os.fsync(capture_output.fileno())
                result['capture_metadata'].update(name=destination.name, bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
            result['ok'] = code == 0 and result.get('ok') is True and all(row['passed'] for row in result['checks'])
        except Exception as error:
            result.update(ok=False, error=f'{type(error).__name__}: {error}')
        json.dump(result, stream, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    return 0 if result['ok'] else 1
