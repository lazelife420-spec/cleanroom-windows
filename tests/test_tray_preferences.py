"""Saved tray preferences, usable mode combinations, and truthful preview state."""
from types import SimpleNamespace
from pathlib import Path

import yaml
from PySide6.QtGui import QColor, QImage

from final_zero.tray_metrics import HISTORY_LIMIT, normalize_tray_settings
from final_zero.tray_preferences import TrayPreferences
from tests.test_qt_desktop import native as native_fixture, qt_app as qt_app_fixture, wait_for

native = native_fixture


def test_shared_theme_does_not_rebuild_existing_window_styles(qt_app, monkeypatch):
    from final_zero.widgets import apply_theme
    apply_theme(qt_app)
    original_style = qt_app.style()
    changes = []
    set_style = qt_app.setStyle

    def record_style(value):
        changes.append(value)
        return set_style(value)

    monkeypatch.setattr(qt_app, 'setStyle', record_style)
    apply_theme(qt_app)
    apply_theme(qt_app)
    assert not changes
    assert qt_app.style() is original_style
qt_app = qt_app_fixture


def select(combo, value):
    index = combo.findData(value)
    assert index >= 0
    combo.setCurrentIndex(index)


def test_modes_keep_percentage_legible_and_preserve_colors(qt_app):
    panel = TrayPreferences({'mode': 'cpu', 'style': 'number', 'interval_ms': 2000,
                             'primary': '#ff8844', 'secondary': '#5599ee'})
    assert panel.values()['style'] == 'number'
    select(panel.mode, 'cpu_ram')
    assert panel.values()['style'] == 'bars'
    assert not panel.style.model().item(panel.style.findData('number')).isEnabled()
    select(panel.mode, 'network')
    assert panel.values()['mode'] == 'network'
    assert 'bytes per second' in panel.description.text()
    assert panel.values()['primary'] == '#ff8844'
    select(panel.mode, 'ram')
    select(panel.style, 'number')
    assert panel.values()['style'] == 'number'
    assert panel.values()['interval_ms'] == 2000
    panel.close()


def test_save_applies_tray_settings_and_discard_preserves_saved_config(native):
    window, app, _ = native
    window.service.config['desktop'] = {'close_to_tray': False, 'unrelated_preference': 'keep'}
    original = window.service.config_path.read_bytes()
    panel = window.tray_preferences
    select(panel.mode, 'ram')
    select(panel.style, 'number')
    select(panel.interval, 5000)
    panel.primary_color = '#eeaa44'
    assert window.service.config_path.read_bytes() == original
    assert window.tray.settings['mode'] != 'ram'
    window.save_settings()
    wait_for(app, lambda: window.runner.task is None)
    saved = yaml.safe_load(window.service.config_path.read_text(encoding='utf-8'))
    assert saved['other_setting'] == 'preserve me'
    assert saved['desktop']['unrelated_preference'] == 'keep'
    assert saved['desktop']['tray_monitor'] == window.tray.settings == panel.values()
    assert saved['desktop']['tray_monitor']['primary'] == '#eeaa44'
    saved_bytes = window.service.config_path.read_bytes()
    select(panel.mode, 'network')
    select(panel.interval, 500)
    panel.primary_color = '#112233'
    window.discard_settings()
    assert panel.values() == saved['desktop']['tray_monitor']
    assert window.service.config_path.read_bytes() == saved_bytes
    assert window.settings_section.findText('Tray monitor') >= 0


def test_previews_distinguish_examples_live_and_stopped_readings(qt_app):
    panel = TrayPreferences()
    panel.resize(680, 520)
    panel.show()
    qt_app.processEvents()
    assert 'example readings' in panel.preview_status.text()
    for i in range(HISTORY_LIMIT + 10):
        panel.set_snapshot(SimpleNamespace(sampled_at=float(i), cpu_percent=21,
            ram_percent=54, ram_used=8 * 1024**3, ram_total=16 * 1024**3,
            disk_read_bps=0, disk_write_bps=0, net_recv_bps=0, net_sent_bps=0, error=''))
    assert len(panel._history) == HISTORY_LIMIT
    assert 'Live preview' in panel.preview_status.text()
    assert len(panel.preview_labels) == 6
    for widget, size in panel.preview_labels:
        pixmap = widget.pixmap()
        assert not pixmap.isNull()
        assert pixmap.deviceIndependentSize().width() == size
    panel.set_snapshot(None)
    assert 'example readings' in panel.preview_status.text()
    assert not panel._history
    panel.close()


def test_custom_artwork_selection_and_emblem_fallback(qt_app, tmp_path, monkeypatch):
    panel = TrayPreferences({'mode': 'logo'})
    image_path = tmp_path / 'tray.png'
    image = QImage(24, 24, QImage.Format.Format_ARGB32)
    image.fill(QColor('#eebb44'))
    assert image.save(str(image_path))
    monkeypatch.setattr('final_zero.tray_preferences.QFileDialog.getOpenFileName',
                        lambda *args, **kwargs: (str(image_path), ''))
    panel._choose_artwork()
    assert panel.values()['custom_icon'] == str(image_path.resolve())
    assert 'Keep this image' in panel.artwork_status.text()
    panel.set_values({'mode': 'logo'})
    assert not panel.custom_icon.text()
    assert 'custom_icon' not in panel.values()
    assert panel.values() == normalize_tray_settings({'mode': 'logo'})
    assert not panel.style.isEnabled()
    assert 'Artwork preview' in panel.preview_status.text()
    panel.close()


def test_network_artwork_rejected_before_filesystem_access(qt_app, tmp_path, monkeypatch):
    previous = str(tmp_path / 'saved.png')
    panel = TrayPreferences({'mode': 'logo', 'custom_icon': previous})
    monkeypatch.setattr('final_zero.tray_preferences.QFileDialog.getOpenFileName',
                        lambda *args, **kwargs: (r'\\server\share\icon.png', ''))

    def unexpected_resolve(*args, **kwargs):
        raise AssertionError('A network path must not be resolved before rejection.')

    monkeypatch.setattr(Path, 'resolve', unexpected_resolve)
    panel._choose_artwork()
    assert panel.custom_icon.text() == previous
    assert panel.artwork_status.text() == 'Choose a local PNG or ICO image.'
    panel.close()
