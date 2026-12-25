"""Native activity UI layout captures with explicitly simulated process rows."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--scale', choices=('1', '1.5'), default='1')
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error('Use a new output directory.')
    output.mkdir(parents=True)
    os.environ.pop('QT_QPA_PLATFORM', None)
    os.environ['QT_ENABLE_HIGHDPI_SCALING'] = '0'
    os.environ['QT_SCALE_FACTOR'] = args.scale
    os.environ.pop('QT_SCREEN_SCALE_FACTORS', None)
    os.environ['LOCALAPPDATA'] = str(output / 'profile')
    from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QRect, QTimer
    from PySide6.QtWidgets import QApplication, QAbstractButton
    from final_zero.widgets import apply_theme
    from foundry_monitor.window import MonitorWindow

    def row(pid, name, cpu, memory, *, io=0, status='running', parent=0):
        return {'pid': pid, 'ppid': parent, 'created': 100 + pid, 'name': name,
                'executable': 'C:/Fixture/' + name, 'username': 'Fixture user',
                'cpu_percent': cpu, 'rss': memory * 2**20, 'read_bps': io, 'write_bps': io,
                'status': status, 'num_threads': 8, 'num_handles': 120, 'identity_available': False}

    rows = [row(91001, 'Workspace.exe', .25, 160),
            row(91002, 'Renderer.exe', 31.4, 1840, parent=91001),
            row(91003, 'FileTransfer.exe', .04, 68, io=12*2**20),
            row(91004, 'IdleWorker.exe', 0, 32),
            row(91005, 'SuspendedJob.exe', 0, 96, status='stopped'),
            dict(row(91006, 'CounterUnavailable.exe', None, 12), read_bps=None, write_bps=None)]

    class FixtureSampler:
        def sample(self, cancel=None):
            return {'rows': rows, 'sampled_at': time.monotonic()}

    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)
    window = MonitorWindow(sampler=FixtureSampler(), enable_tray=False, profile_dir=output/'profile/Monitor')
    window.show()
    report = {'scope': 'Native Qt layout only. Process rows are simulated fixtures and their actions are disabled.',
              'platform': app.platformName(), 'scale': args.scale, 'checks': [], 'captures': []}
    failed = []

    def check(name, passed):
        report['checks'].append({'name': name, 'passed': bool(passed)})
        if not passed:
            failed.append(name)

    def capture(name):
        pixmap = window.grab()
        check(name + '_saved', pixmap.save(str(output/name)))
        report['captures'].append({'path': name, 'logical_size': [window.width(), window.height()],
                                   'physical_size': [pixmap.width(), pixmap.height()], 'dpr': pixmap.devicePixelRatio()})

    def normal():
        window.timer.stop()
        window.worker.stop()
        records = rows + [row(91007, 'NewlyObserved.exe', 1.2, 54)]
        window._completed('processes', {'rows': records, 'sampled_at': time.monotonic()}, '')
        window.processes.expandAll()
        window.statusBar().showMessage('FIXTURE LAYOUT · simulated processes; process actions disabled')
        window.resize(1280, 820)
        QTimer.singleShot(200, narrow)

    def narrow():
        capture('activity-normal.png')
        window.resize(900, 580)
        QTimer.singleShot(200, filtered)

    def filtered():
        capture('activity-narrow.png')
        clipped = []
        for control in window.findChildren(QAbstractButton):
            if control.isVisible():
                bounds = QRect(control.mapTo(window, QPoint()), control.size())
                if not window.rect().contains(bounds):
                    clipped.append(control.text())
        check('narrow_visible_buttons_fit', not clipped)
        report['clipped_buttons'] = clipped
        window.activity_buttons['busy'].click()
        check('heavy_filter_matches_one_fixture', '1 matches / 7 sampled' in window.process_count.text())
        QTimer.singleShot(200, empty)

    def empty():
        capture('activity-filtered.png')
        window.search.setText('NoMatchingFixture')
        check('empty_filter_is_explained', not window.process_empty.isHidden())
        QTimer.singleShot(200, close)

    def close():
        capture('activity-empty.png')
        window.request_quit()
        deadline = time.monotonic() + 5

        def finish():
            if not window._shutdown_complete and time.monotonic() < deadline:
                QTimer.singleShot(50, finish)
                return
            check('shutdown_completed', window._shutdown_complete)
            report['ok'] = not failed
            (output/'visual-report.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            app.exit(0 if report['ok'] else 1)
        QTimer.singleShot(50, finish)

    QTimer.singleShot(600, normal)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
