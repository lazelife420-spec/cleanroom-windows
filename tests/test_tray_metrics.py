"""Native tray meters distinguish unavailable data and remain legible at small sizes."""
from types import SimpleNamespace

import pytest
from PySide6.QtGui import QColor, QImage

from final_zero.tray_metrics import (
    DEFAULT_TRAY_SETTINGS, HISTORY_LIMIT, ICON_SIZES, metric_icon, metric_tooltip,
    normalize_tray_settings, render_metric_image,
)
from tests.test_qt_desktop import qt_app as qt_fixture

qt_app = qt_fixture


def reading(at=100, **updates):
    values = dict(sampled_at=at, cpu_percent=38.0, ram_percent=62.0,
                  ram_used=20 * 2**30, ram_total=32 * 2**30,
                  disk_read_bps=1.5 * 2**20, disk_write_bps=260 * 2**10,
                  net_recv_bps=3.25 * 2**20, net_sent_bps=1024, error='')
    values.update(updates)
    return SimpleNamespace(**values)


def samples():
    return [reading(i + 100, cpu_percent=10 + (i * 13) % 80,
                    ram_percent=45 + (i % 21)) for i in range(HISTORY_LIMIT)]


def test_preferences_recover_from_malformed_yaml_without_io(tmp_path):
    assert normalize_tray_settings(None) == DEFAULT_TRAY_SETTINGS
    assert normalize_tray_settings(['cpu']) == DEFAULT_TRAY_SETTINGS
    normalized = normalize_tray_settings({'mode': ['cpu'], 'style': {},
        'interval_ms': 'bad', 'primary': 'transparent', 'secondary': '#FA1278',
        'custom_icon': str(tmp_path / 'credentials.json')})
    assert normalized['mode'] == 'cpu_ram'
    assert normalized['style'] == 'graph'
    assert normalized['interval_ms'] == 1000
    assert normalized['primary'] == '#70e3b2'
    assert normalized['secondary'] == '#fa1278'
    assert 'custom_icon' not in normalized
    assert normalize_tray_settings({'interval_ms': float('inf')})['interval_ms'] == 1000
    assert normalize_tray_settings({'interval_ms': 900})['interval_ms'] == 1000
    assert normalize_tray_settings({'interval_ms': 10})['interval_ms'] == 500
    assert normalize_tray_settings({'interval_ms': 10000})['interval_ms'] == 5000
    assert 'custom_icon' not in normalize_tray_settings({'custom_icon': 'relative.png'})
    assert 'custom_icon' not in normalize_tray_settings({'custom_icon': r'\\server\share\icon.png'})
    # Normalization preserves a chosen image path even before any file exists.
    path = str(tmp_path / 'chosen.png')
    assert normalize_tray_settings({'custom_icon': path})['custom_icon'] == path


def test_number_style_only_claims_a_percentage_for_single_utilization():
    assert normalize_tray_settings({'mode': 'cpu', 'style': 'number'})['style'] == 'number'
    assert normalize_tray_settings({'mode': 'ram', 'style': 'number'})['style'] == 'number'
    assert normalize_tray_settings({'mode': 'cpu_ram', 'style': 'number'})['style'] == 'bars'
    for mode in ('disk', 'network'):
        assert normalize_tray_settings({'mode': mode, 'style': 'number'})['style'] == 'graph'


@pytest.mark.parametrize('mode', ['cpu', 'ram', 'cpu_ram', 'disk', 'network', 'logo'])
def test_icon_has_native_frames_and_custom_color_changes_meter(qt_app, mode):
    history = samples()
    settings = {'mode': mode, 'style': 'graph'}
    icon = metric_icon(settings, history)
    assert not icon.isNull()
    assert {size.width() for size in icon.availableSizes()} == set(ICON_SIZES)
    for size in (16, 24, 32, 48, 64):
        frame = render_metric_image(settings, history, size)
        assert frame.width() == frame.height() == size
        assert frame.hasAlphaChannel()
        assert any(frame.pixelColor(x, y).alpha() for x in range(size) for y in range(size))
    if mode != 'logo':
        assert render_metric_image(settings, history, 16) != render_metric_image(
            dict(settings, primary='#f3bc66', secondary='#ff81c5'), history, 16)


@pytest.mark.parametrize('style', ['graph', 'bars', 'number'])
def test_unavailable_and_waiting_never_render_as_zero(qt_app, style):
    settings = {'mode': 'cpu', 'style': style}
    zero = render_metric_image(settings, [reading(cpu_percent=0)], 16)
    missing = render_metric_image(settings, [reading(cpu_percent=None)], 16)
    waiting = render_metric_image(settings, [], 16)
    assert zero != missing
    assert missing == waiting
    assert render_metric_image(settings, [reading(cpu_percent=float('nan'))], 16) == missing
    assert render_metric_image(settings, [reading(cpu_percent=float('inf'))], 16) == missing


def test_graph_uses_bounded_history_and_actual_elapsed_time(qt_app):
    history = samples()
    old = [reading(at=i, cpu_percent=100) for i in range(100)]
    expected = render_metric_image({'mode': 'cpu'}, history, 32)
    assert render_metric_image({'mode': 'cpu'}, old + history, 32) == expected
    # The same readings across only half the elapsed time occupy half the width.
    compressed = [reading(at=100 + i * .5, cpu_percent=s.cpu_percent) for i, s in enumerate(history)]
    assert render_metric_image({'mode': 'cpu'}, compressed, 32) != expected
    assert len(history) == HISTORY_LIMIT, 'Painting must never modify caller history.'


def test_rate_graph_autoscale_is_shared_and_tooltip_keeps_units(qt_app):
    history = [reading(at=100 + i, disk_read_bps=1024 * 2**i, disk_write_bps=512 * 2**i)
               for i in range(10)]
    scaled = [reading(at=s.sampled_at, disk_read_bps=s.disk_read_bps * 4,
                      disk_write_bps=s.disk_write_bps * 4) for s in history]
    assert render_metric_image({'mode': 'disk'}, history, 32) == render_metric_image(
        {'mode': 'disk'}, scaled, 32)
    tip = metric_tooltip(reading())
    assert 'CPU 38%' in tip and 'RAM 62%' in tip
    assert '20.0/32.0GiB' in tip
    assert '1.5MiB/s' in tip and '260KiB/s' in tip
    assert len(tip) <= 127
    unavailable = metric_tooltip(reading(cpu_percent=None, disk_read_bps=None,
        net_recv_bps=None, error='failed'))
    assert 'CPU —' in unavailable and 'Disk R —' in unavailable
    assert 'unavailable' in unavailable and len(unavailable) <= 127
    assert 'Reading CPU' in metric_tooltip(None)


def test_selected_local_image_and_unreadable_fallback(qt_app, tmp_path):
    logo = QImage(24, 24, QImage.Format.Format_ARGB32)
    logo.fill(QColor('#fc287a'))
    path = tmp_path / 'my-tray.png'
    assert logo.save(str(path))
    selected = render_metric_image({'mode': 'logo', 'custom_icon': str(path)}, [], 24)
    assert selected.pixelColor(12, 12).name() == '#fc287a'
    expected = render_metric_image({'mode': 'logo'}, [], 24)
    assert render_metric_image({'mode': 'logo', 'custom_icon': str(tmp_path / 'missing.png')}, [], 24) == expected
    path.write_bytes(b'not an image')
    assert render_metric_image({'mode': 'logo', 'custom_icon': str(path)}, [], 24) == expected


def test_custom_artwork_cache_keeps_only_icon_sized_images(qt_app, tmp_path):
    from final_zero.tray_metrics import _logo

    source = QImage(2048, 1024, QImage.Format.Format_ARGB32)
    source.fill(QColor('#275fde'))
    path = tmp_path / 'large-artwork.png'
    assert source.save(str(path))
    cached = _logo(normalize_tray_settings({'mode': 'logo', 'custom_icon': str(path)}))
    assert cached.width() == 256 and cached.height() == 128
    assert cached.sizeInBytes() <= 256 * 256 * 4
    assert cached.pixelColor(128, 64).name() == '#275fde'
