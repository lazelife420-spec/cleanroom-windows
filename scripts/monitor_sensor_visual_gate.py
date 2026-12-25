"""Native read-only captures for Monitor sensors and tray source selection."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--scale', choices=('1', '1.5'), default='1')
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'visual-report.json').exists():
        parser.error('Use a fresh output directory.')
    os.environ.pop('QT_QPA_PLATFORM', None)
    os.environ['QT_SCALE_FACTOR'] = args.scale
    os.environ['QT_ENABLE_HIGHDPI_SCALING'] = '0'
    os.environ['QT_SCREEN_SCALE_FACTORS'] = '1'
    profile = Path(tempfile.mkdtemp(prefix='foundry-monitor-visual-'))
    os.environ['LOCALAPPDATA'] = str(profile / 'Local')
    from PySide6.QtCore import QTimer, QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication, QScrollArea
    from final_zero.widgets import apply_theme
    from foundry_monitor.window import MonitorWindow
    from foundry_monitor.tray import MonitorPreferencesDialog
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app)
    window = MonitorWindow(profile_dir=profile / 'Monitor')
    window.tabs.setCurrentIndex(1)
    window.show()
    report = {'platform': app.platformName(), 'scale': args.scale, 'captures': [], 'checks': [],
              'scope': 'Native Qt read-only real host counters; no sensor values are simulated.'}
    dialogs = []

    def capture(widget, name):
        pixmap = widget.grab()
        saved = pixmap.save(str(output / name))
        report['captures'].append({'path': name, 'saved': saved, 'logical_size': [widget.width(), widget.height()],
                                   'physical_size': [pixmap.width(), pixmap.height()], 'device_ratio': pixmap.devicePixelRatio()})

    def overview():
        window.resize(1280, 820)
        window.performance_page.tabs.setCurrentIndex(0)
        QTimer.singleShot(250, sensors)

    def sensors():
        capture(window, 'performance-normal.png')
        window.performance_page.tabs.setCurrentIndex(5)
        QTimer.singleShot(250, narrow)

    def narrow():
        capture(window, 'sensors-normal.png')
        window.resize(920, 650)
        QTimer.singleShot(250, tray_normal)

    def tray_normal():
        capture(window, 'sensors-narrow.png')
        settings = dict(window.tray.settings, icons=[{'mode': 'cpu', 'target': '0'}, {'mode': 'ram'},
            {'mode': 'disk'}, {'mode': 'network'}, {'mode': 'gpu'}, {'mode': 'gpu_memory'}])
        dialog = MonitorPreferencesDialog(settings, window.tray.history, window)
        dialogs.append(dialog)
        dialog.resize(680, 850)
        dialog.show()
        QTimer.singleShot(250, tray_narrow)

    def tray_narrow():
        dialog = dialogs[-1]
        capture(dialog, 'tray-normal.png')
        report['checks'].append({'name': 'source_roundtrip', 'passed': dialog.values()['icons'][0]['target'] == '0'})
        dialog.resize(500, 640)
        QTimer.singleShot(250, tray_bottom)

    def tray_bottom():
        dialog = dialogs[-1]
        capture(dialog, 'tray-narrow-top.png')
        scroll = dialog.findChild(QScrollArea)
        scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
        QTimer.singleShot(250, close)

    def close():
        capture(dialogs[-1], 'tray-narrow-bottom.png')
        for dialog in dialogs:
            dialog.close()
            dialog.deleteLater()
        window.request_quit()
        finish()

    def finish():
        if not window._shutdown_complete:
            QTimer.singleShot(50, finish)
            return
        report['checks'].append({'name': 'exact_requested_device_ratio', 'passed': all(
            abs(row['device_ratio'] - float(args.scale)) < .01 for row in report['captures'])})
        report['ok'] = app.platformName() == 'windows' and all(row['saved'] for row in report['captures']) and all(row['passed'] for row in report['checks'])
        (output / 'visual-report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.exit(0 if report['ok'] else 1)

    QTimer.singleShot(6000, overview)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
