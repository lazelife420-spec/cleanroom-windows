"""Rendered hardware stays valid, tileable and separate from native content."""
import hashlib
import json

from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter

from final_zero.skin import MATERIAL_DIR, nine_slice, part
from tests.test_qt_desktop import native as native_fixture, qt_app as qt_fixture

native = native_fixture
qt_app = qt_fixture


def test_blender_assets_match_provenance_and_material_tiles_have_no_alpha_seams():
    manifest = json.loads((MATERIAL_DIR.parent / 'design/final-zero-materials.json').read_text(encoding='utf-8'))
    assert manifest['render_engine'] == 'Cycles'
    for name, spec in manifest['assets'].items():
        path = MATERIAL_DIR / name
        assert hashlib.sha256(path.read_bytes()).hexdigest() == spec['sha256'], name
        with Image.open(path) as image:
            assert image.size == (spec['width'], spec['height'])
            if spec.get('tileable'):
                assert image.getchannel('A').getextrema() == (255, 255), name
    assert len(manifest['assets']) == 18


def test_machined_frame_keeps_corners_and_transparent_center_when_resized(qt_app):
    rim = part('panel-rim')
    assert not rim.isNull()
    rendered = []
    for width in (160, 640):
        image = QImage(width, 96, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        assert nine_slice(painter, QRectF(0, 0, width, 96), rim, 18, 10)
        painter.end()
        assert image.pixelColor(width//2, 48).alpha() == 0
        rendered.append(image)
    assert rendered[0].copy(0, 0, 10, 10) == rendered[1].copy(0, 0, 10, 10)
    assert rendered[0].copy(150, 86, 10, 10) == rendered[1].copy(630, 86, 10, 10)


def test_nine_slice_cache_hits_and_matches_uncached_pixels(qt_app):
    from final_zero.skin import _NINE_SLICE_CACHE, _draw_nine_slice, clear_nine_slice_cache
    clear_nine_slice_cache()
    rim = part('panel-rim')
    assert not rim.isNull()
    cached_img = QImage(220, 44, QImage.Format.Format_ARGB32_Premultiplied)
    cached_img.fill(Qt.GlobalColor.transparent)
    p1 = QPainter(cached_img)
    assert nine_slice(p1, QRectF(0, 0, 220, 44), rim, 12, 8)
    p1.end()
    assert len(_NINE_SLICE_CACHE) == 1

    hit_img = QImage(220, 44, QImage.Format.Format_ARGB32_Premultiplied)
    hit_img.fill(Qt.GlobalColor.transparent)
    p1_hit = QPainter(hit_img)
    assert nine_slice(p1_hit, QRectF(0, 0, 220, 44), rim, 12, 8)
    p1_hit.end()
    assert len(_NINE_SLICE_CACHE) == 1

    direct_img = QImage(220, 44, QImage.Format.Format_ARGB32_Premultiplied)
    direct_img.fill(Qt.GlobalColor.transparent)
    p2 = QPainter(direct_img)
    _draw_nine_slice(p2, QRectF(0, 0, 220, 44), rim, 12, 8)
    p2.end()
    assert bytes(cached_img.constBits()) == bytes(direct_img.constBits())
    assert bytes(hit_img.constBits()) == bytes(direct_img.constBits())


def test_workspaces_mount_native_table_and_actions_in_one_frame(native):
    window, app, _ = native
    for page in (window.cleaner, window.programs, window.startup, window.archive, window.activity):
        assert page.work_frame.isAncestorOf(page.table)
        assert page.work_frame.isAncestorOf(page.search)
        assert page.work_frame.isAncestorOf(page.summary)
        assert page.display_frame.isAncestorOf(page.table)
    assert window.cleaner.work_frame.isAncestorOf(window.cleaner_workflow)
    window.resize(920, 600)
    window.navigate(1)
    app.processEvents()
    assert window.width() == 920 and window.height() == 600
    assert window.cleaner.display_frame.height() >= 145
    for control in (window.scan_btn, window.preview_btn, window.delete_btn, window.archive_btn):
        assert control.isVisible()
