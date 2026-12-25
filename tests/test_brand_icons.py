"""The Qt surfaces use product artwork and the dedicated small-size tray mark."""
from pathlib import Path

from PySide6.QtGui import QIcon

import brand
from final_zero.tray import NativeTray
from receipt_desktop.viewer import ReceiptViewerApp
from tests.test_qt_desktop import native as native_fixture, qt_app  # noqa: F401

native = native_fixture


def test_native_tray_loads_the_dedicated_small_size_icon(native, monkeypatch):
    w, _, _ = native
    loaded = []
    def icon_from_file(path):
        loaded.append(Path(path))
        return QIcon(path)
    monkeypatch.setattr('final_zero.tray.QIcon', icon_from_file)
    tray = NativeTray(w)
    assert loaded == [brand.ICON_TRAY_ICO_PATH]
    assert not tray.icon.icon().isNull()
    assert {s.width() for s in tray.icon.icon().availableSizes()} >= {16, 32}
    tray.stop()


def test_sidebar_and_receipt_viewer_load_product_artwork(native):
    w, app, _ = native
    assert brand.LOGO_PATH.name == 'final-zero-logo.png'
    assert brand.ICON_SVG_PATH.name == 'final-zero-icon.svg'
    assert brand.ICON_TRAY_PNG_PATH.name == 'final-zero-icon-tray.png'
    assert not w.product_mark.pixmap().isNull()
    assert w.product_mark.width() == 36 and w.product_mark.height() == 36
    assert w.maker_plaque.isVisible()
    viewer = ReceiptViewerApp()
    assert not viewer.windowIcon().isNull()
    assert {s.width() for s in viewer.windowIcon().availableSizes()} >= {16, 32, 256}
    viewer.close()
    viewer.deleteLater()
    app.processEvents()
