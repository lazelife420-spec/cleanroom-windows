"""Render the real Qt UI and measure native list/scan responsiveness in isolation.

python scripts/native_desktop_gate.py --output <directory> --benchmark
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--benchmark', action='store_true')
    parser.add_argument('--tools', action='store_true', help='Render system pages with isolated fixture adapters')
    args = parser.parse_args()
    import io
    original_stdout = sys.stdout
    if args.benchmark:
        sys.stdout = io.StringIO()
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from final_zero.app import create_demo_workspace
    root, config = create_demo_workspace()
    os.environ['LOCALAPPDATA'] = str(root / 'Profile')
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtWidgets import QApplication

    from final_zero.service import FinalZeroService
    from final_zero.widgets import apply_theme
    from final_zero.window import FinalZeroWindow

    app = QApplication([])
    apply_theme(app)
    if args.tools:
        from final_zero.qa import SmokeService
        service = SmokeService(config, root)
        service.program.update(size_kb=48, version='1.0', install_date='2026-10-01')
        service.startup = lambda: [
            {'name':'Example Sync', 'kind':'registry', 'state':'Enabled', 'detail':str(root/'ExampleSync.exe'),
             'hive':'HKEY_CURRENT_USER', 'key':r'Software\Microsoft\Windows\CurrentVersion\Run'},
            {'name':'Sample Maintenance', 'kind':'tasks', 'state':'Ready', 'detail':'Daily maintenance task'},
            {'name':'Archived Helper', 'kind':'disabled', 'state':'Disabled', 'detail':'Backed up startup entry'},
        ]
        service.scheduler.save(config, {'frequency':'WEEKLY','time':'09:30','days':['MON','FRI'],'catch_up':True})
    else:
        service = FinalZeroService(config, sandbox_root=root)
    previous = root / 'Downloads' / 'already-archived.zip'
    previous.write_bytes(b'p' * 96_000)
    service.archive([{'path': str(previous), 'size': previous.stat().st_size, 'reason': 'manual-review'}])
    window = FinalZeroWindow(service, auto_load=False, enable_tray=False)
    window.set_demo_mode()
    window.show()
    window._apply_snapshot(service.snapshot())
    scan = service.scan(threading.Event(), lambda value: None)
    window._apply_result('scan', scan)
    if args.tools:
        window._apply_result('startup', service.startup())
        window._apply_result('programs', service.programs())
        window.tools.apply_result('registry-scan', service.scan_registry({'startup':True}))
    args.output.mkdir(parents=True, exist_ok=True)
    pages = [(0,'home'),(1,'cleaner'),(2,'archive'),(3,'activity'),(6,'registry'),(7,'schedule'),(8,'settings')]
    if args.tools:
        pages[4:4] = [(4,'startup'),(5,'programs')]
    for page, name in pages:
        window.navigate(page)
        settle_deadline = time.monotonic() + 5
        while window.runner.task and time.monotonic() < settle_deadline:
            app.processEvents()
            time.sleep(0.005)
        if page == 1:
            model = window.cleaner.model
            for row in range(model.rowCount()):
                if model.rows[row]['name'] == 'old-setup.zip':
                    model.setData(model.index(row, 0), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
                    window.cleaner.table.selectRow(window.cleaner.proxy.mapFromSource(model.index(row, 0)).row())
        elif page in (4,5):
            (window.startup if page == 4 else window.programs).table.selectRow(0)
        app.processEvents()
        window.grab().save(str(args.output / f'final-zero-qt-{name}.png'))
    window.resize(920, 600)
    window.navigate(1)
    app.processEvents()
    window.grab().save(str(args.output / 'final-zero-qt-compact.png'))
    metrics = {'rendered_pages': [name for _,name in pages]+['compact'],
               'compact_actual_size': [window.width(), window.height()]}
    if args.benchmark:
        window.resize(1280, 820)
        rows = [{'name': f'file-{i:06d}.zip', 'path': f'benchmark/file-{i:06d}.zip',
                 'folder': 'benchmark', 'size': i, 'reason': 'manual-review'} for i in range(100_000)]
        started = time.perf_counter()
        window.cleaner.model.replace(rows)
        app.processEvents()
        metrics['table_100k_load_ms'] = round((time.perf_counter() - started) * 1000, 1)
        started = time.perf_counter()
        window.cleaner.proxy.sort(1, Qt.SortOrder.DescendingOrder)
        app.processEvents()
        metrics['table_100k_sort_ms'] = round((time.perf_counter() - started) * 1000, 1)
        started = time.perf_counter()
        window.cleaner.proxy.set_query('file-09999')
        matches = window.cleaner.proxy.rowCount()
        app.processEvents()
        metrics['table_100k_filter_ms'] = round((time.perf_counter() - started) * 1000, 1)
        metrics['filter_matches'] = matches
        window.cleaner.proxy.set_query('')
        bench = root / 'Benchmark'
        bench.mkdir()
        for i in range(5000):
            path = bench / f'file-{i:05d}{".zip" if i % 5 == 0 else ".txt"}'
            path.write_bytes(b'benchmark payload')
            os.utime(path, (1, 1))
        service.save_settings({'paths': [str(bench)]})
        ticks = [time.perf_counter()]
        timer = QTimer()
        timer.setInterval(16)
        timer.timeout.connect(lambda: ticks.append(time.perf_counter()))
        timer.start()
        started = time.perf_counter()
        window.start_scan()
        while window.runner.task:
            app.processEvents()
            time.sleep(0.001)
        ticks.append(time.perf_counter())
        timer.stop()
        metrics['scan_files'] = window.last_scan['progress']['files_checked']
        metrics['scan_candidates'] = len(window.last_scan['items'])
        metrics['scan_elapsed_ms'] = round((time.perf_counter() - started) * 1000, 1)
        metrics['scan_max_ui_heartbeat_gap_ms'] = round(max(b - a for a, b in zip(ticks, ticks[1:])) * 1000, 1)
        window.confirm = lambda *args, **kwargs: True
        before_count = window.state['available_count']
        for operation in ('archive', 'restore'):
            ticks = [time.perf_counter()]
            timer.start()
            started = time.perf_counter()
            if operation == 'archive':
                window.check_visible.click()
                window.archive_btn.click()
            else:
                records = [r for r in window.state['records'] if Path(r['src']).is_relative_to(bench) and r['restorable']]
                window.runner.start('restore', lambda cancel, progress: service.restore(records))
            while window.runner.task:
                app.processEvents()
                time.sleep(0.001)
            ticks.append(time.perf_counter())
            timer.stop()
            metrics[f'{operation}_1000_files_ms'] = round((time.perf_counter() - started) * 1000, 1)
            metrics[f'{operation}_max_ui_heartbeat_gap_ms'] = round(max(b - a for a, b in zip(ticks, ticks[1:])) * 1000, 1)
            if operation == 'archive':
                metrics['files_archived'] = window.state['available_count'] - before_count
        metrics['files_restored'] = len(list(bench.glob('*.zip')))
    (args.output / 'native-gate.json').write_text(json.dumps(metrics, indent=2), encoding='utf-8')
    sys.stdout = original_stdout
    print(json.dumps(metrics, indent=2))
    window.close()
    app.processEvents()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
