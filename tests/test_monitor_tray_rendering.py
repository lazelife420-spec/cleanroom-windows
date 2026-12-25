"""Monitor-specific tray render semantics at the physical notification sizes."""
from copy import deepcopy

import pytest
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication

from foundry_monitor import artwork
from foundry_monitor.preferences import normalize_icon
from foundry_monitor.tray import icon_history
from scripts.monitor_tray_visual_gate import SIZES, contact_sheet, fixture_history, render_case


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize('style', ['graph', 'bars', 'number'])
@pytest.mark.parametrize('size', SIZES)
def test_real_size_zero_missing_pause_and_stale_are_distinguishable(app, style, size):
    frames = {condition: render_case('cpu', style, condition, size)
              for condition in ('zero', 'high', 'missing', 'paused', 'stale')}
    for image in frames.values():
        assert image.size() == QSize(size, size) and image.hasAlphaChannel()
        assert any(image.pixelColor(x, y).alpha() for x in range(size) for y in range(size))
    assert frames['zero'] != frames['missing'], 'Valid zero must not look like a missing counter.'
    assert frames['high'] != frames['zero']
    assert frames['paused'] != frames['stale']
    assert frames['paused'] != frames['missing'] and frames['stale'] != frames['missing']


@pytest.mark.parametrize('mode', ['cpu', 'ram', 'cpu_ram', 'disk', 'network', 'gpu', 'gpu_memory', 'logo'])
def test_icon_has_all_native_frames_and_never_mutates_callers(app, mode):
    settings = normalize_icon({'mode': mode, 'style': 'graph'})
    rows = fixture_history('high')
    render, history = icon_history(settings, rows, 60)
    before = deepcopy((render, history))
    icon = artwork.metric_icon(render, history)
    assert {value.width() for value in icon.availableSizes()} == set(artwork.ICON_SIZES)
    for size in SIZES:
        assert icon.pixmap(QSize(size, size), 1.0).size() == QSize(size, size)
    assert (render, history) == before


@pytest.mark.parametrize('size', SIZES)
def test_number_extremes_and_single_sample_are_visible(app, size):
    settings = normalize_icon({'mode': 'cpu', 'style': 'number'})
    zero = artwork.render_metric_image(settings, [{'sampled_at': 0, 'cpu_percent': 0}], size)
    full = artwork.render_metric_image(settings, [{'sampled_at': 0, 'cpu_percent': 100}], size)
    missing = artwork.render_metric_image(settings, [], size)
    assert zero != full and zero != missing and full != missing


@pytest.mark.parametrize('mode', ['cpu_ram', 'disk', 'network'])
def test_paired_channels_remain_independent_and_colors_are_configurable(app, mode):
    settings = normalize_icon({'mode': mode, 'style': 'bars'})
    render, history = icon_history(settings, fixture_history('low'), 60)
    fields = {'cpu_ram': ('cpu_percent', 'ram_percent'), 'disk': ('disk_read_bps', 'disk_write_bps'),
              'network': ('net_recv_bps', 'net_sent_bps')}[mode]
    history = [dict(row, **{fields[0]: 80 if mode == 'cpu_ram' else 2**20, fields[1]: 0}) for row in history]
    first = artwork.render_metric_image(render, history, 16)
    swapped = [dict(row, **{fields[0]: row[fields[1]], fields[1]: row[fields[0]]}) for row in history]
    assert first != artwork.render_metric_image(render, swapped, 16)
    assert first != artwork.render_metric_image(dict(render, primary='#ff4da6', secondary='#ffe080'), history, 16)


def test_gpu_instrument_identity_survives_projection_to_cpu_data(app):
    images = [render_case(mode, 'graph', 'high', 16) for mode in ('cpu', 'gpu', 'gpu_memory')]
    assert images[0] != images[1] and images[1] != images[2] and images[0] != images[2]


@pytest.mark.parametrize(('interval', 'seconds'), [(2000, 30), (5000, 30), (5000, 60)])
def test_normalized_legal_intervals_draw_continuous_lines_instead_of_false_gaps(app, interval, seconds):
    settings = normalize_icon({'mode': 'cpu', 'style': 'graph', 'interval_ms': interval})
    history = fixture_history('high', interval_ms=interval)
    cutoff = history[-1]['sampled_at'] - seconds
    history = [row for row in history if row['sampled_at'] >= cutoff]
    render, normalized = icon_history(settings, history, seconds)
    segments = artwork.graph_segments(normalized, 'cpu_percent', normalized=True)
    assert len(segments) == 1 and len(segments[0]) >= 4
    assert all(0 <= point[0] <= 1 for point in segments[0])
    # Exercise the painter's wiring too; forgetting the normalization flag
    # would incorrectly turn the connected line into detached sample dots.
    assert artwork.render_metric_image(render, normalized, 32) != artwork.render_metric_image(
        dict(render, timeline_normalized=False), normalized, 32)


def test_normalized_window_clips_old_samples_and_preserves_explicit_missing_markers():
    rows = [{'sampled_at': at, 'cpu_percent': value} for at, value in
            [(-59, 100), (-29.5, 100), (0, 10), (29.5, 20), (59, 30)]]
    assert artwork.graph_segments(rows, 'cpu_percent', normalized=True) == [[(0, 10), (.5, 20), (1, 30)]]
    rows.insert(3, {'sampled_at': 15})
    assert artwork.graph_segments(rows, 'cpu_percent', normalized=True) == [[(0, 10)], [(.5, 20), (1, 30)]]


def test_sheet_keeps_small_images_at_native_pixels(app):
    sheet, count = contact_sheet('cpu')
    assert count == 3 * 6 * 4 * 2
    assert sheet.width() == 654 and sheet.height() == 892


@pytest.mark.parametrize('style', ['graph', 'bars'])
def test_expired_rate_spike_does_not_flatten_visible_window(app, style):
    settings = {'mode': 'network', 'style': style, 'timeline_normalized': True}
    current = [{'sampled_at': at, 'net_recv_bps': 1024, 'net_sent_bps': 512} for at in (0, 59)]
    spike = {'sampled_at': -59, 'net_recv_bps': 2**30, 'net_sent_bps': 2**29}
    expected = artwork.render_metric_image(settings, current, 16)
    assert artwork.render_metric_image(settings, [spike]+current, 16) == expected
    assert artwork.render_metric_image(settings, [dict(spike, sampled_at=0), current[-1]], 16) != expected
