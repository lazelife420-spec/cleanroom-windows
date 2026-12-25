"""Exact-pixel tray contact sheets and an isolated, short-lived Windows tray fixture.

All readings are generated fixtures. No Monitor preferences or live process
counters are read. Only the QSystemTrayIcon created here is shown or removed.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SIZES = (16, 20, 24, 32)
STATES = ('zero', 'low', 'high', 'missing', 'paused', 'stale')
MODES = ('cpu', 'ram', 'cpu_ram', 'disk', 'network', 'gpu', 'gpu_memory')
BACKGROUNDS = {'dark': '#101820', 'light': '#f2f4f6'}


def fixture_history(condition='low', *, interval_ms=1000):
    """Synthetic readings only; values also exercise each device projection."""
    rows = []
    for index in range(60):
        value = (0 if condition == 'zero' else None if condition == 'missing' else
                 100 if condition == 'high' and index == 59 else
                 92 + index % 9 if condition == 'high' else 1 + index % 7)
        secondary = None if value is None else min(100, value * .6)
        receive = None if value is None else value * 2**18
        send = None if secondary is None else secondary * 2**16
        rows.append({'sampled_at': index * interval_ms / 1000,
            'cpu_percent': value, 'ram_percent': secondary,
            'cpu_cores': [value], 'gpu_percent': value, 'gpu_memory_percent': value,
            'disk_read_bps': receive, 'disk_write_bps': send,
            'net_recv_bps': receive, 'net_sent_bps': send,
            'disk_history': {'Fixture disk': {'read_bps': receive, 'write_bps': send}},
            'network_history': {'Fixture adapter': {'recv_bps': receive, 'sent_bps': send}},
            'gpu_history': {'Fixture GPU engine': {'percent': value}},
            'sensor_history': {'nvml:GPU-fixture': {'memory_percent': value}}})
    return rows


def render_case(mode, style, condition, size):
    from foundry_monitor.artwork import render_metric_image
    from foundry_monitor.preferences import normalize_icon
    from foundry_monitor.tray import icon_history
    settings = normalize_icon({'mode': mode, 'style': style})
    render, history = icon_history(settings, fixture_history(condition), 60)
    state = condition if condition in ('paused', 'stale') else 'live'
    return render_metric_image(render, history, size, state=state)


def contact_sheet(mode):
    """Paint each frame at one image pixel per sheet pixel, without enlargement."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    styles = ('graph', 'bars') if mode in ('cpu_ram', 'disk', 'network') else ('graph', 'bars', 'number')
    cases = [(style, state) for style in styles for state in STATES]
    left, tile, row_height, top = 174, 58, 43, 82
    sheet = QImage(left + len(SIZES) * 2 * tile + 16, top + len(cases) * row_height + 36,
                   QImage.Format.Format_ARGB32_Premultiplied)
    sheet.fill(QColor('#dce2e7'))
    painter = QPainter(sheet)
    painter.setPen(QColor('#14232e'))
    font = QFont('Segoe UI')
    font.setPixelSize(15)
    painter.setFont(font)
    painter.drawText(12, 23, f'{mode.upper()} · generated fixture readings · actual pixels')
    font.setPixelSize(12)
    painter.setFont(font)
    for group, name in enumerate(BACKGROUNDS):
        x = left + group * len(SIZES) * tile
        painter.drawText(x + 4, 46, name.capitalize() + ' taskbar background')
        for column, size in enumerate(SIZES):
            painter.drawText(x + column * tile, 54, tile, 24, Qt.AlignmentFlag.AlignCenter, f'{size} px')
    for row, (style, condition) in enumerate(cases):
        y = top + row * row_height
        painter.setPen(QColor('#14232e'))
        painter.drawText(12, y, left - 20, row_height, Qt.AlignmentFlag.AlignVCenter, f'{style} · {condition}')
        for group, background in enumerate(BACKGROUNDS.values()):
            for column, size in enumerate(SIZES):
                x = left + (group * len(SIZES) + column) * tile
                painter.fillRect(x, y, tile - 2, row_height - 2, QColor(background))
                frame = render_case(mode, style, condition, size)
                painter.drawImage(x + (tile - 2 - size) // 2, y + (row_height - 2 - size) // 2, frame)
    painter.setPen(QColor('#14232e'))
    painter.drawText(12, sheet.height() - 12, 'No scaling: open at 100% zoom to inspect native tray legibility.')
    painter.end()
    return sheet, len(cases) * len(SIZES) * len(BACKGROUNDS)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--native', action='store_true', help='Register one owned Windows tray icon briefly, then remove it.')
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if output.exists():
        parser.error('Use a new output directory.')
    if args.native and os.name != 'nt':
        parser.error('--native requires Windows.')
    output.mkdir(parents=True)
    previous_local = os.environ.get('LOCALAPPDATA')
    with tempfile.TemporaryDirectory(prefix='foundry-monitor-tray-visual-') as temporary:
        os.environ['LOCALAPPDATA'] = str(Path(temporary) / 'Local')
        if args.native:
            os.environ.pop('QT_QPA_PLATFORM', None)
        else:
            os.environ['QT_QPA_PLATFORM'] = 'offscreen'
        try:
            result = _run(args, output, temporary)
        finally:
            if previous_local is None:
                os.environ.pop('LOCALAPPDATA', None)
            else:
                os.environ['LOCALAPPDATA'] = previous_local
    report_path = output / 'tray-visual-report.json'
    report = json.loads(report_path.read_text(encoding='utf-8'))
    removed = not Path(temporary).exists()
    report['checks'].append({'name': 'temporary_profile_removed', 'passed': removed})
    report['ok'] = report['ok'] and removed
    report_path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return result if report['ok'] else 1


def _run(args, output, temporary):
    from PySide6.QtCore import QCoreApplication, QEvent, QSize, QTimer
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon
    import shiboken6
    from foundry_monitor.artwork import ICON_SIZES, metric_icon
    from foundry_monitor.preferences import normalize_icon, preference_path
    from foundry_monitor.tray import icon_history

    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    report = {'ok': False, 'platform': app.platformName(), 'checks': [], 'sheets': [], 'native_frames': [],
        'scope': 'Generated fixture readings only. Contact sheets retain exact 16/20/24/32 px images; native mode registers only one owned temporary tray icon.',
        'native_requested': args.native}

    def check(name, passed):
        report['checks'].append({'name': name, 'passed': bool(passed)})

    check('preferences_isolated_without_reading_owner_profile', preference_path().is_relative_to(Path(temporary)))
    check('no_fixture_preferences_written', not preference_path().exists())
    for mode in MODES:
        sheet, count = contact_sheet(mode)
        filename = mode + '-native-pixels.png'
        check(mode + '_sheet_saved', sheet.save(str(output / filename)))
        report['sheets'].append({'path': filename, 'pixels': [sheet.width(), sheet.height()], 'frames': count})
    render, history = icon_history(normalize_icon({'mode': 'cpu', 'style': 'graph'}), fixture_history('high'), 60)
    source = metric_icon(render, history)
    check('all_native_source_frames', {value.width() for value in source.availableSizes()} == set(ICON_SIZES))
    check('requested_frames_remain_exact_size', all(source.pixmap(QSize(size, size), 1.0).size() == QSize(size, size) for size in SIZES))
    report['screen_device_ratio'] = app.primaryScreen().devicePixelRatio()
    report['source_pixel_scope'] = 'QIcon frames are requested at explicit DPR 1 for physical-pixel validation; the Windows shell chooses its display scale.'
    owned = None
    try:
        if args.native:
            check('windows_platform', app.platformName() == 'windows')
            check('system_tray_available', QSystemTrayIcon.isSystemTrayAvailable())
            if QSystemTrayIcon.isSystemTrayAvailable():
                owned = QSystemTrayIcon(source)
                owned.setToolTip('Foundry Monitor tray visual fixture · generated readings · closes automatically')
                owned.show()
                cases = [(style, state) for style in ('graph', 'bars', 'number') for state in ('live', 'paused', 'stale')]
                position = [0]

                def advance():
                    rectangle = owned.geometry()
                    report['native_frames'].append({'case': position[0], 'visible_registered': owned.isVisible(),
                        'render': list(cases[position[0]-1]) if position[0] else ['graph', 'live'],
                        'shell_geometry': [rectangle.x(), rectangle.y(), rectangle.width(), rectangle.height()],
                        'source_sizes': [value.width() for value in owned.icon().availableSizes()]})
                    if position[0] >= len(cases):
                        app.quit()
                        return
                    style, state = cases[position[0]]
                    settings, data = icon_history(normalize_icon({'mode': 'cpu', 'style': style}), fixture_history('high'), 60)
                    owned.setIcon(metric_icon(settings, data, state=state))
                    position[0] += 1
                    QTimer.singleShot(140, advance)

                QTimer.singleShot(250, advance)
                QTimer.singleShot(4000, app.quit)
                app.exec()
                check('native_fixture_completed_all_states', len(report['native_frames']) == len(cases) + 1)
                check('owned_icon_registered', owned.isVisible())
                # Windows controls taskbar/overflow placement. Empty geometry is
                # recorded as unavailable, never treated as proof of a shell size.
                report['shell_geometry_observed'] = any(row['shell_geometry'][2] > 0 for row in report['native_frames'])
                check('native_shell_geometry_observed', report['shell_geometry_observed'])
                report['shell_geometry_scope'] = 'Windows-selected icon rectangles, which may be unavailable in the overflow area; source frame sizes are separately verified.'
    finally:
        if owned is not None:
            owned.hide()
            check('owned_icon_hidden', not owned.isVisible())
            owned.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            check('owned_icon_destroyed', not shiboken6.isValid(owned))
    check('profile_remained_unwritten', not preference_path().exists())
    report['ok'] = all(row['passed'] for row in report['checks'])
    (output / 'tray-visual-report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
