import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

import brand
from final_zero.tray_metrics import render_metric_image as shared_render
from foundry_monitor.artwork import render_metric_image


def test_missing_or_invalid_custom_artwork_uses_monitor_identity(tmp_path):
    app = QApplication.instance() or QApplication([])
    invalid = tmp_path / 'invalid.png'
    invalid.write_bytes(b'Not an image')
    icon_path = brand.BRAND_DIR / 'shadow-state-tray.ico'
    if not icon_path.is_file():
        icon_path = brand.BRAND_DIR / 'foundry-monitor-tray.ico'
    expected = shared_render({'mode': 'logo', 'custom_icon': str(icon_path)}, [], 32)
    assert not expected.isNull()
    for custom in ('', str(tmp_path / 'missing.png'), str(invalid)):
        assert render_metric_image({'mode': 'logo', 'custom_icon': custom}, [], 32) == expected
    assert render_metric_image({'mode': 'logo'}, [], 32) != shared_render({'mode': 'logo'}, [], 32)
    assert app is not None


def test_monitor_meters_are_independent_of_finalzero_frames():
    app = QApplication.instance() or QApplication([])
    sample = [{'sampled_at': 1, 'cpu_percent': 55}]
    assert render_metric_image({'mode': 'cpu'}, sample, 32) != shared_render({'mode': 'cpu'}, sample, 32)
    assert app is not None
