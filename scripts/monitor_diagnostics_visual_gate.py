"""Native Qt diagnostic layout captures using explicitly labelled fixture data."""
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
    os.environ['QT_SCALE_FACTOR'] = args.scale
    # Qt documents this process-only test switch to remove the host display's
    # automatic 125% factor, then apply the requested exact test DPR below.
    # No display settings or product application environment are changed.
    os.environ['QT_ENABLE_HIGHDPI_SCALING'] = '0'
    os.environ.pop('QT_SCREEN_SCALE_FACTORS', None)
    os.environ['LOCALAPPDATA'] = str(output / 'isolated-profile')
    from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QTimer
    from PySide6.QtWidgets import QApplication, QAbstractButton, QComboBox
    from final_zero.widgets import apply_theme
    from foundry_monitor.backend import ProcessIdentity, normalized_executable
    from foundry_monitor.process_panel import ProcessInspector
    from foundry_monitor.handle_panel import HandleInspector
    from foundry_monitor.diagnostics_panel import DumpDialog
    from foundry_monitor.dumps import pe_metadata
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)
    identity = ProcessIdentity(4200, 100, normalized_executable('C:/Visual fixture/FoundryMonitor.exe'))
    report = {'platform': app.platformName(), 'scale': args.scale, 'captures': [],
              'scope': 'Native shared-material Qt widgets. Process/handle/graph data are labelled synthetic fixtures; PE facts read this Python executable. No capture, process actions, uploads, or host process inspection.'}
    cases = [('process', (1160, 790), (860, 600)), ('handles', (1160, 700), (850, 540)),
             ('diagnostics', (960, 650), (720, 520))]
    active = []

    def capture(widget, name, wanted):
        pixmap = widget.grab()
        controls = []
        for control in widget.findChildren(QAbstractButton) + widget.findChildren(QComboBox):
            if not control.isVisible():
                continue
            position = control.mapTo(widget, QPoint(0, 0))
            bounds = control.rect().translated(position)
            hint = control.minimumSizeHint()
            controls.append({'label': control.text() if isinstance(control, QAbstractButton) else control.currentText(),
                'bounds': [bounds.x(), bounds.y(), bounds.width(), bounds.height()],
                'minimum': [hint.width(), hint.height()],
                'fits': widget.rect().contains(bounds) and control.width() >= hint.width() and control.height() >= hint.height()})
        report['captures'].append({'path': name + '.png', 'saved': pixmap.save(str(output / (name + '.png'))),
            'logical_size': [widget.width(), widget.height()], 'requested_size': list(wanted),
            'physical_size': [pixmap.width(), pixmap.height()], 'device_ratio': pixmap.devicePixelRatio(),
            'scale_honoured': abs(pixmap.devicePixelRatio() - float(args.scale)) < .01,
            'size_honoured': (widget.width(), widget.height()) == wanted, 'controls': controls})

    def build(kind):
        if kind == 'process':
            widget = ProcessInspector(None, identity, journal=output / 'unused-actions.jsonl', auto_start=False)
            widget.status.setText('VISUAL FIXTURE · verified process layout · sample values below are simulated for layout review')
            widget.overview.model.replace([{'field': key, 'value': value} for key, value in [
                ('Process ID', 4200), ('Executable', identity.executable), ('Owner', 'Visual fixture'),
                ('Priority', 'Normal'), ('Logical processor affinity', '0, 1, 2, 3'), ('Resident memory', '128 MiB · fixture')]])
            for index in range(180):
                widget.cpu_graph.append(12 + (index % 40) / 4)
                widget.memory_graph.append(120 + index / 20)
        elif kind == 'handles':
            widget = HandleInspector(identity, auto_start=False)
            widget.started = time.monotonic()
            widget._completed('handles', {'rows': [
                {'pid': 4200, 'process': 'Visual fixture', 'handle_value': 256 + index * 4,
                 'handle': f'0x{256 + index * 4:04X}', 'type': kind, 'name': name,
                 'access': '0x00120089', 'attributes': '', 'state': 'Fixture'}
                for index, (kind, name) in enumerate([('File', r'C:\Visual fixture\sample.log'),
                    ('Event', r'\BaseNamedObjects\FixtureReady'), ('Section', '(unnamed fixture)')])],
                'named': 2, 'partial': True, 'warnings': ['Visual fixture; no host handles queried.']}, '')
        else:
            widget = DumpDialog(None, identity, journal=output / 'unused-actions.jsonl', auto_start=False)
            widget._completed('facts', pe_metadata(sys.executable), '')
            widget.destination.setText(str(output / 'not-created.dmp'))
            widget.status.setText('VISUAL FIXTURE · executable facts belong to the test runner. No diagnostic capture is performed.')
            widget._sync()
        return widget

    def next_case():
        if active:
            widget = active.pop()
            widget.close()
            widget.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        if not cases:
            report['ok'] = report['platform'] == 'windows' and all(row['saved'] and row['size_honoured'] and row['scale_honoured'] and
                all(control['fits'] for control in row['controls']) for row in report['captures'])
            (output / 'visual-report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
            app.exit(0 if report['ok'] else 1)
            return
        kind, normal, narrow = cases.pop(0)
        widget = build(kind)
        active.append(widget)
        widget.resize(*normal)
        widget.move(30, 30)
        widget.show()
        def narrow_capture():
            capture(widget, kind + '-narrow', narrow)
            QTimer.singleShot(50, next_case)
        def normal_capture():
            capture(widget, kind + '-normal', normal)
            widget.resize(*narrow)
            QTimer.singleShot(150, narrow_capture)
        QTimer.singleShot(150, normal_capture)
    QTimer.singleShot(0, next_case)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
