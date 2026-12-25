"""Product icon pipeline — Blender-derived app and tray assets."""
from __future__ import annotations

import struct
from pathlib import Path

from PIL import Image

import brand

ROOT = Path(__file__).resolve().parents[1]


def _ico_sizes(path: Path) -> list[tuple[int, int]]:
    data = path.read_bytes()
    if len(data) < 6 or data[:4] != b'\x00\x00\x01\x00':
        return []
    count = struct.unpack_from('<H', data, 4)[0]
    out = []
    off = 6
    for _ in range(count):
        w, h = data[off], data[off + 1]
        out.append((256 if w == 0 else w, 256 if h == 0 else h))
        off += 16
    return out


def test_icon_assets_exist_and_sizes():
    assert brand.ICON_SVG_PATH.is_file(), 'SVG source missing'
    assert brand.ICON_PNG_PATH.is_file()
    assert brand.ICON_TRAY_PNG_PATH.is_file()
    assert brand.ICON_TRAY_ICO_PATH.is_file()
    assert brand.ICON_ICO_PATH.is_file()

    png = Image.open(brand.ICON_PNG_PATH)
    assert png.size == (256, 256)
    assert png.mode == 'RGBA'

    tray = Image.open(brand.ICON_TRAY_PNG_PATH)
    assert tray.size == (32, 32)
    assert tray.mode == 'RGBA'

    sizes = _ico_sizes(brand.ICON_ICO_PATH)
    assert (16, 16) in sizes
    assert (32, 32) in sizes
    assert (256, 256) in sizes
    assert len(sizes) >= 5
    tray_sizes = _ico_sizes(brand.ICON_TRAY_ICO_PATH)
    assert (16, 16) in tray_sizes and (32, 32) in tray_sizes
    assert brand.ICON_TRAY_ICO_PATH != brand.ICON_ICO_PATH
    # Inspect the embedded frames themselves, not just ICO directory headers.
    for icon in (brand.ICON_ICO_PATH, brand.ICON_TRAY_ICO_PATH):
        with Image.open(icon) as container:
            for dimensions in container.ico.sizes():
                frame = container.ico.getimage(dimensions).convert('RGBA')
                assert frame.size == dimensions
                assert frame.getchannel('A').getbbox() is not None


def test_generate_icons_script_is_idempotent(tmp_path):
    import hashlib
    import subprocess
    import sys

    r = subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / 'generate_icons.py'), '--output', str(tmp_path)],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    assert r.returncode == 0, r.stderr or r.stdout
    checked_in = (brand.ICON_PNG_PATH, brand.ICON_TRAY_PNG_PATH,
                  brand.ICON_ICO_PATH, brand.ICON_TRAY_ICO_PATH, brand.LOGO_PATH)
    outputs = tuple(tmp_path / path.name for path in checked_in)
    first = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in outputs}
    again = subprocess.run(
        [sys.executable, str(ROOT / 'scripts' / 'generate_icons.py'), '--output', str(tmp_path)],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    assert again.returncode == 0, again.stderr or again.stdout
    assert first == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in outputs}
    assert first == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in checked_in}
