"""Short native process-view diagnostic: paint/role counts, not a release gate."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seconds', type=int, default=10)
    parser.add_argument('--opaque', action='store_true')
    parser.add_argument('--no-cell-counters', action='store_true')
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Use a new report file.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    os.environ.pop('QT_QPA_PLATFORM', None)
    os.environ['LOCALAPPDATA'] = tempfile.mkdtemp(prefix='monitor-view-probe-')
    import psutil
    from PySide6.QtCore import QEvent, QObject, QTimer, Qt, QCoreApplication
    from PySide6.QtGui import QColor, QPainter
    from PySide6.QtWidgets import QApplication, QTreeView
    from final_zero.widgets import apply_theme
    from foundry_monitor import process_model, window
    counts, roles, events = Counter(), Counter(), Counter()
    active = False
    original_index, original_data = process_model.ProcessModel.index, process_model.ProcessModel.data
    def index(self, *values):
        if active:
            counts['index'] += 1
        return original_index(self, *values)
    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if active:
            counts['data'] += 1
            roles[int(role)] += 1
        return original_data(self, index, role)
    if not args.no_cell_counters:
        if 'data' not in process_model.ProcessModel.__dict__:
            parser.error('Use --no-cell-counters so native model callbacks stay in C++.')
        process_model.ProcessModel.index, process_model.ProcessModel.data = index, data
    class View(QTreeView):
        def paintEvent(self, event):
            before = counts['index'], counts['data']
            if active:
                counts['paint'] += 1
                counts['paint_area'] += event.rect().width() * event.rect().height()
            if args.opaque:
                painter = QPainter(self.viewport())
                painter.fillRect(event.rect(), QColor('#111b20'))
                painter.end()
            super().paintEvent(event)
            if active:
                counts['paint_index'] += counts['index'] - before[0]
                counts['paint_data'] += counts['data'] - before[1]
    window.QTreeView = View
    class Events(QObject):
        def eventFilter(self, watched, event):
            if active and event.type() in (QEvent.Type.Paint, QEvent.Type.UpdateRequest, QEvent.Type.LayoutRequest, QEvent.Type.Resize):
                events[str(watched.property('probe-name')) + ':' + event.type().name] += 1
            return False
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)
    widget = window.MonitorWindow(profile_dir=Path(os.environ['LOCALAPPDATA']) / 'Monitor')
    if args.opaque:
        widget.processes.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
    tracker = Events(widget)
    for name, obj in [('window', widget), ('chassis', widget.centralWidget()), ('tabs', widget.tabs),
        ('process-page', widget.tabs.widget(0)), ('tree', widget.processes), ('viewport', widget.processes.viewport()),
        ('tree-header', widget.processes.header()), ('readings', widget.header_readings),
        ('status', widget.instrument_status), ('detail', widget.detail)]:
        obj.setProperty('probe-name', name)
        obj.installEventFilter(tracker)
    widget.show()
    process = psutil.Process()
    started = cpu_started = rss_started = 0
    def start():
        nonlocal active, started, cpu_started, rss_started
        started = time.monotonic()
        times = process.cpu_times()
        cpu_started = times.user + times.system
        rss_started = process.memory_info().rss
        active = True
        QTimer.singleShot(args.seconds * 1000, finish)
    def finish():
        nonlocal active
        active = False
        times = process.cpu_times()
        elapsed = time.monotonic() - started
        report = {'seconds': elapsed, 'opaque': args.opaque, 'model_storage': process_model.ProcessModel.__bases__[0].__name__,
            'cell_counters': not args.no_cell_counters, 'scope': 'Diagnostic paint instrumentation included; not release timing.',
            'cpu_one_core_percent': (times.user + times.system - cpu_started) / elapsed * 100,
            'rss_start_mib': rss_started / 2**20, 'rss_end_mib': process.memory_info().rss / 2**20,
            'handles_end': process.num_handles(),
            'counts': dict(counts), 'roles': dict(roles), 'events': dict(events),
            'rows': len(widget.rows), 'viewport_area': widget.processes.viewport().width() * widget.processes.viewport().height()}
        screenshot = args.output.with_suffix('.png')
        report['screenshot_saved'] = widget.grab().save(str(screenshot))
        args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
        widget.request_quit()
        close()
    def close():
        if not widget._shutdown_complete:
            QTimer.singleShot(50, close)
            return
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.quit()
    QTimer.singleShot(4000, start)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
