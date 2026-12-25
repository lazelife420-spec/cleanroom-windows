import pytest
from PySide6.QtWidgets import QApplication, QLabel

from foundry_monitor.visuals import brush, color, percent_tone, set_tone


@pytest.mark.parametrize('value,tone', [(None, 'unavailable'), (float('nan'), 'unavailable'),
    (float('inf'), 'unavailable'), (-1, 'unavailable'), (0, 'active'), (69.9, 'active'),
    (70, 'warning'), (89.9, 'warning'), (90, 'danger'), (100, 'danger')])
def test_percent_colors_distinguish_missing_from_real_zero(value, tone):
    assert percent_tone(value) == tone


def test_semantic_brushes_are_cached_and_badge_only_restyles_on_transition(monkeypatch):
    app = QApplication.instance() or QApplication([])
    widget = QLabel('Live')
    styles = []
    original = widget.setStyleSheet
    monkeypatch.setattr(widget, 'setStyleSheet', lambda value: (styles.append(value), original(value)))
    try:
        for _ in range(100):
            set_tone(widget, 'active', badge=True)
        assert len(styles) == 1
        set_tone(widget, 'paused', badge=True)
        assert len(styles) == 2 and widget.property('monitorTone') == 'paused:1'
        assert brush('active') is brush('active')
        assert color('active') is color('active')
        assert brush('active').color() != brush('active', background=True).color()
    finally:
        widget.deleteLater()
        app.sendPostedEvents()
