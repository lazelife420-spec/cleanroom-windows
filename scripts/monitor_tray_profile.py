"""Bounded native tray render/Windows notification timing; owned test UI only."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Use a new report path.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix='monitor-tray-profile-'))
    os.environ['LOCALAPPDATA'] = str(profile)
    os.environ.pop('QT_QPA_PLATFORM', None)
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon
    from final_zero.widgets import apply_theme
    import foundry_monitor.tray as tray_module
    from foundry_monitor.window import MonitorWindow
    samples = {name: [] for name in ('render_icon', 'windows_set_icon', 'windows_tooltip')}
    original_render, original_init = tray_module.metric_icon, tray_module.MonitorTray.__init__
    def timed_render(*args, **kwargs):
        started = time.perf_counter()
        result = original_render(*args, **kwargs)
        samples['render_icon'].append((time.perf_counter() - started) * 1000)
        return result
    class TimedIcon(QSystemTrayIcon):
        def setIcon(self, icon):
            started = time.perf_counter()
            super().setIcon(icon)
            samples['windows_set_icon'].append((time.perf_counter() - started) * 1000)
        def setToolTip(self, text):
            started = time.perf_counter()
            super().setToolTip(text)
            samples['windows_tooltip'].append((time.perf_counter() - started) * 1000)
    def timed_init(self, *args, **kwargs):
        kwargs['icon_factory'] = TimedIcon
        return original_init(self, *args, **kwargs)
    tray_module.metric_icon, tray_module.MonitorTray.__init__ = timed_render, timed_init
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)
    window = MonitorWindow(profile_dir=profile / 'Monitor')
    window.setWindowTitle('Foundry Monitor · 20-second read-only tray timing test · closes automatically')
    window.tabs.setCurrentIndex(1)
    window.tray.apply_settings({'icons': [{'mode': mode} for mode in ('cpu', 'ram', 'disk', 'network', 'gpu', 'gpu_memory')],
                               'interval_ms': 500}, persist=False)
    window.show()
    process = psutil.Process()
    report, state = {'scope': 'Native whole-app Performance workspace; real counters; six graph icons; isolated profile.'}, {}
    def threads():
        return {row.id: row.user_time + row.system_time for row in process.threads()}
    def start():
        for values in samples.values():
            values.clear()
        state.update(started=time.monotonic(), threads=threads())
        QTimer.singleShot(15000, finish)
    def finish():
        elapsed = time.monotonic() - state['started']
        current = threads()
        names = {thread.native_id: thread.name for thread in threading.enumerate()}
        report['seconds'] = elapsed
        report['threads'] = sorted([{'id': key, 'name': names.get(key, 'Native Qt / Windows thread'),
            'cpu_seconds': round(value - state['threads'].get(key, value), 4)} for key, value in current.items()],
            key=lambda row: row['cpu_seconds'], reverse=True)
        report['timings_ms'] = {name: {'calls': len(values), 'total': sum(values), 'mean': sum(values) / len(values) if values else 0,
            'max': max(values, default=0)} for name, values in samples.items()}
        report['workspace_index'] = window.tabs.currentIndex()
        report['valid_workload'] = window.isVisible() and not window._closing and window.tabs.currentIndex() == 1
        report['device_pixel_ratio'] = window.devicePixelRatioF()
        report['history_samples'] = len(window.tray.history)
        window.request_quit()
        close()
    def close():
        if not window._shutdown_complete:
            QTimer.singleShot(50, close)
            return
        args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        app.exit(0 if report['valid_workload'] else 1)
    QTimer.singleShot(5000, start)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
