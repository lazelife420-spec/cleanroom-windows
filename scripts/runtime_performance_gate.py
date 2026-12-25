"""Measure the real Qt event loop, tray overhead and scan cancellation in isolation.

python scripts/runtime_performance_gate.py --output build/runtime-review --soak-seconds 120

Only a new temporary demo workspace is scanned or written. System counters are
read-only. A two-minute run is a short regression gate, not 24-hour qualification.
CPU percentages use one logical core as 100%; normalized host percentages are
reported separately. Measurements include this harness's 16 ms heartbeat and
one-second resource polling, and depend on the machine and concurrent workload.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--soak-seconds', type=float, default=120)
    parser.add_argument('--idle-seconds', type=float, default=20)
    parser.add_argument('--scan-files', type=int, default=10_000)
    parser.add_argument('--offscreen', action='store_true', help='Do not claim native Windows tray acceptance')
    parser.add_argument('--max-idle-cpu', type=float, default=5.0, help='Percent of one logical core')
    parser.add_argument('--max-monitor-cpu', type=float, default=10.0, help='Percent of one logical core')
    parser.add_argument('--max-heartbeat-gap-ms', type=float, default=250)
    parser.add_argument('--max-rss-growth-mib', type=float, default=32)
    parser.add_argument('--max-cancel-ms', type=float, default=1000)
    args = parser.parse_args()
    if not (10 <= args.soak_seconds <= 86_400 and 5 <= args.idle_seconds <= 300
            and 1000 <= args.scan_files <= 100_000):
        parser.error('Use soak 10..86400 seconds, idle 5..300 seconds, and 1000..100000 scan files.')
    output = args.output.resolve()
    if output.exists():
        parser.error('Use a new output directory so previous evidence is preserved.')
    output.mkdir(parents=True)
    if args.offscreen:
        os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    else:
        os.environ.pop('QT_QPA_PLATFORM', None)

    from final_zero.app import create_demo_workspace
    workspace, config = create_demo_workspace()
    os.environ['LOCALAPPDATA'] = str(workspace / 'Profile')
    import yaml
    scan_root = workspace / 'Runtime scan fixture'
    scan_root.mkdir()
    for index in range(args.scan_files):
        folder = scan_root / f'{index // 250:04d}'
        folder.mkdir(exist_ok=True)
        path = folder / f'{index:06d}.zip'
        path.write_bytes(b'isolated cancellation fixture')
        os.utime(path, (1, 1))
    settings = yaml.safe_load(config.read_text(encoding='utf-8'))
    settings.update(paths=[str(scan_root)], desktop={'close_to_tray': False,
                    'tray_monitor': {'mode': 'logo', 'interval_ms': 500}})
    config.write_text(yaml.safe_dump(settings), encoding='utf-8')

    import psutil
    from PySide6.QtCore import QEventLoop, QTimer, Qt
    from PySide6.QtWidgets import QApplication
    from final_zero.service import FinalZeroService
    from final_zero.widgets import apply_theme
    from final_zero.window import FinalZeroWindow

    app = QApplication([])
    apply_theme(app)
    app.setQuitOnLastWindowClosed(False)
    window = FinalZeroWindow(FinalZeroService(config, sandbox_root=workspace), auto_load=False)
    window.set_demo_mode()
    window.show()
    process = psutil.Process()
    logical_cpus = psutil.cpu_count() or 1
    # Keep harness memory bounded too, including an explicitly requested day run.
    counters = {'received': 0, 'valid': 0}

    def received(snapshot):
        counters['received'] += 1
        if snapshot.cpu_percent is not None and snapshot.ram_percent is not None:
            counters['valid'] += 1

    window.tray.sampler.snapshotReady.connect(received)
    report = {
        'ok': False, 'started_utc': datetime.now(timezone.utc).isoformat(),
        'windows': platform.platform(), 'python': platform.python_version(),
        'logical_cpus': logical_cpus, 'qt_platform': app.platformName(),
        'workspace': str(workspace), 'phases': {}, 'checks': [], 'error': '',
        'scope': 'Source Qt desktop and real read-only tray counters; temporary demo files only.',
        'limits': ['Not a packaged-executable measurement.', 'No reboot or Explorer restart performed.',
                   'Not 24-hour qualification unless the measured monitoring phase reaches 86400 seconds.'],
        'budgets': {'idle_cpu_one_core_percent': args.max_idle_cpu,
                    'monitor_cpu_one_core_percent': args.max_monitor_cpu,
                    'max_heartbeat_gap_ms': args.max_heartbeat_gap_ms,
                    'monitor_rss_growth_mib': args.max_rss_growth_mib,
                    'scan_cancel_ms': args.max_cancel_ms},
    }

    def write(stage):
        report['stage'] = stage
        (output / 'runtime-performance.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        print(stage, flush=True)

    def check(name, passed):
        report['checks'].append({'name': name, 'passed': bool(passed)})

    def measure(name, seconds):
        write(name)
        loop = QEventLoop()
        start = time.perf_counter()
        cpu_start = sum(process.cpu_times()[:2])
        sample_start = dict(counters)
        heartbeats = {'last': start, 'max': 0.0, 'count': 0, 'histogram': {}}
        resources = {'first': None, 'last': None, 'rss_peak': 0.0, 'max_threads': 0}

        def beat():
            now = time.perf_counter()
            gap = (now - heartbeats['last']) * 1000
            heartbeats['last'] = now
            heartbeats['max'] = max(heartbeats['max'], gap)
            heartbeats['count'] += 1
            bucket = min(10_000, math.ceil(gap))
            histogram = heartbeats['histogram']
            histogram[bucket] = histogram.get(bucket, 0) + 1

        def quantile(fraction):
            threshold = math.ceil(heartbeats['count'] * fraction)
            seen = 0
            for bucket, count in sorted(heartbeats['histogram'].items()):
                seen += count
                if seen >= threshold:
                    return round(heartbeats['max'], 3) if bucket == 10_000 else bucket
            return round(heartbeats['max'], 3)

        def resource():
            value = {'rss_mib': process.memory_info().rss / 1024 ** 2,
                     'handles': process.num_handles() if sys.platform == 'win32' else None,
                     'telemetry_threads': sum(t.name == 'Final Zero telemetry' for t in threading.enumerate())}
            resources['first'] = resources['first'] or value
            resources['last'] = value
            resources['rss_peak'] = max(resources['rss_peak'], value['rss_mib'])
            resources['max_threads'] = max(resources['max_threads'], value['telemetry_threads'])

        heartbeat = QTimer()
        heartbeat.setInterval(16)
        heartbeat.timeout.connect(beat)
        polling = QTimer()
        polling.setInterval(1000)
        polling.timeout.connect(resource)
        finish = QTimer()
        finish.setSingleShot(True)
        finish.setTimerType(Qt.TimerType.PreciseTimer)
        finish.timeout.connect(loop.quit)
        resource()
        heartbeat.start()
        polling.start()
        finish.start(round(seconds * 1000))
        loop.exec()
        heartbeat.stop()
        polling.stop()
        resource()
        end = time.perf_counter()
        beat()
        elapsed = end - start
        cpu = (sum(process.cpu_times()[:2]) - cpu_start) / elapsed * 100
        result = {
            'seconds': round(elapsed, 3), 'cpu_one_core_percent': round(cpu, 3),
            'cpu_host_normalized_percent': round(cpu / logical_cpus, 4),
            'rss_start_mib': round(resources['first']['rss_mib'], 3),
            'rss_end_mib': round(resources['last']['rss_mib'], 3),
            'rss_peak_mib': round(resources['rss_peak'], 3),
            'rss_growth_mib': round(resources['last']['rss_mib'] - resources['first']['rss_mib'], 3),
            'handles_start': resources['first']['handles'], 'handles_end': resources['last']['handles'],
            'max_telemetry_threads': resources['max_threads'],
            'heartbeat_max_gap_ms': round(heartbeats['max'], 3),
            'heartbeat_p99_gap_ms': quantile(.99),
            'heartbeat_median_gap_ms': quantile(.5),
            'heartbeat_quantile_resolution_ms': 1,
            'received_samples': counters['received'] - sample_start['received'],
            'valid_cpu_ram_samples': counters['valid'] - sample_start['valid'],
            'tray_history_count': len(window.tray.history),
        }
        report['phases'][name] = result
        write(name + ' complete')
        return result

    try:
        # Let first paint and Qt's resource setup settle before measuring idle.
        measure('warmup', 3)
        idle = measure('idle_logo', args.idle_seconds)
        check('logo_mode_disables_sampler', not window.tray.sampler.active and idle['received_samples'] == 0)
        check('idle_cpu_within_budget', idle['cpu_one_core_percent'] <= args.max_idle_cpu)
        check('native_tray_available', window.tray.available and not args.offscreen)
        window.tray.apply_settings({'mode': 'cpu_ram', 'style': 'graph', 'interval_ms': 500})
        measure('monitor_warmup', 3)
        monitor = measure('monitor_soak', args.soak_seconds)
        check('monitor_samples_are_live', monitor['valid_cpu_ram_samples'] >= args.soak_seconds)
        check('monitor_history_is_bounded', monitor['tray_history_count'] <= 60)
        check('one_telemetry_worker', monitor['max_telemetry_threads'] == 1)
        check('monitor_cpu_within_budget', monitor['cpu_one_core_percent'] <= args.max_monitor_cpu)
        check('monitor_memory_within_budget', monitor['rss_growth_mib'] <= args.max_rss_growth_mib)
        check('monitor_ui_responsive', monitor['heartbeat_max_gap_ms'] <= args.max_heartbeat_gap_ms)
        window.tray.apply_settings({'mode': 'logo'})
        disabled = measure('monitor_disabled', 5)
        check('disabled_monitor_stops_sampling', disabled['received_samples'] == 0 and
              disabled['max_telemetry_threads'] == 0 and not window.tray.sampler.active)

        loop = QEventLoop()
        result = {}
        cancellation = {'requested_at': None, 'requested_after_files': 0}
        watchdog = QTimer()
        watchdog.setSingleShot(True)
        watchdog.timeout.connect(loop.quit)

        def progress(value):
            if value.get('files_checked', 0) and cancellation['requested_at'] is None:
                cancellation.update(requested_at=time.perf_counter(), requested_after_files=value['files_checked'])
                window.stop_btn.click()

        def completed(kind, value):
            if kind == 'scan':
                result.update(value)
                cancellation['finished_at'] = time.perf_counter()
                loop.quit()

        def failed(kind, message):
            result['error'] = message
            loop.quit()

        window.runner.progress.connect(progress)
        window.runner.completed.connect(completed)
        window.runner.failed.connect(failed)
        window.navigate(1)
        write('scan cancellation')
        window.start_scan()
        watchdog.start(15_000)
        loop.exec()
        watchdog.stop()
        requested = cancellation['requested_at']
        finished = cancellation.get('finished_at')
        latency = (finished - requested) * 1000 if requested is not None and finished is not None else None
        report['scan_cancellation'] = {
            'fixture_files': args.scan_files, 'files_before_request': cancellation['requested_after_files'],
            'files_checked': result.get('progress', {}).get('files_checked'),
            'stopped': result.get('stopped', False), 'latency_ms': round(latency, 3) if latency is not None else None,
            'error': result.get('error', ''),
        }
        check('scan_cancelled_before_finishing', result.get('stopped') and
              result.get('progress', {}).get('files_checked', args.scan_files) < args.scan_files)
        check('scan_cancel_within_budget', latency is not None and latency <= args.max_cancel_ms)
        check('fixture_files_preserved', sum(1 for p in scan_root.rglob('*.zip') if p.is_file()) == args.scan_files)
        window.grab().save(str(output / 'runtime-window.png'))
        report['ok'] = all(c['passed'] for c in report['checks'])
    except Exception as error:
        report['error'] = f'{type(error).__name__}: {error}'
    finally:
        window.runner.stop()
        window.tray.stop()
        # Worker cancellation must finish before destroying Qt objects.
        deadline = time.monotonic() + 5
        while window.runner.task and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        if window.runner.task:
            report['ok'] = False
            report['error'] += ' Scan worker did not stop during teardown.'
        window.request_quit()
        app.processEvents()
        report['completed_utc'] = datetime.now(timezone.utc).isoformat()
        write('complete' if report['ok'] else 'failed')
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
