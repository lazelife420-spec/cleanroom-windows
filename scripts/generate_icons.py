#!/usr/bin/env python3
"""Package the Blender-rendered product artwork into native Windows icon files.

Model/render first with scripts/blender_final_zero_brand.py. This step only
resamples those renders and writes ICO containers; it does not redraw the logo.
"""
from __future__ import annotations
import argparse
from io import BytesIO
from pathlib import Path
import struct

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / 'assets' / 'brand'
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)


def write_ico(path, frames):
    chunks = []
    for frame in frames:
        stream = BytesIO()
        frame.save(stream, format='PNG', optimize=True)
        chunks.append(stream.getvalue())
    entries, payload = bytearray(), bytearray()
    offset = 6 + 16 * len(frames)
    for frame, data in zip(frames, chunks):
        w, h = frame.size
        entries.extend(struct.pack('<BBBBHHII', 0 if w == 256 else w,
            0 if h == 256 else h, 0, 0, 1, 32, len(data), offset))
        payload.extend(data)
        offset += len(data)
    Path(path).write_bytes(struct.pack('<HHH', 0, 1, len(frames)) + entries + payload)


def verify_ico(path):
    data = Path(path).read_bytes()
    if data[:4] != b'\x00\x00\x01\x00':
        return []
    count = struct.unpack_from('<H', data, 4)[0]
    return [(data[6+i*16] or 256, data[7+i*16] or 256) for i in range(count)]


def tray_frame(source, size):
    # A subpixel graphite keyline keeps the rendered white titanium C visible
    # against both light and dark Windows taskbars. The mark stays transparent.
    frame = source.resize((size*4, size*4), Image.Resampling.LANCZOS)
    mask = frame.getchannel('A').filter(ImageFilter.MaxFilter(5))
    rim = Image.new('RGBA', frame.size, (10, 20, 28, 0))
    rim.putalpha(mask)
    return Image.alpha_composite(rim, frame).resize((size,size), Image.Resampling.LANCZOS)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=BRAND,
                        help='Destination for generated icons; render sources stay in assets/brand.')
    output = parser.parse_args(argv).output
    output.mkdir(parents=True, exist_ok=True)
    app_source = BRAND / 'final-zero-render.png'
    tray_source = BRAND / 'final-zero-tray-render.png'
    if not app_source.is_file() or not tray_source.is_file():
        raise SystemExit('Render the Blender scene first: scripts/blender_final_zero_brand.py')
    app = Image.open(app_source).convert('RGBA')
    tray = Image.open(tray_source).convert('RGBA')
    app.save(output / 'final-zero-logo.png', optimize=True)
    app.resize((256,256),Image.Resampling.LANCZOS).save(output/'final-zero-icon.png',optimize=True)
    frames = [app.resize((s,s),Image.Resampling.LANCZOS) for s in ICO_SIZES]
    write_ico(output/'final-zero-icon.ico',frames)
    tray_frames = [tray_frame(tray,s) for s in ICO_SIZES]
    tray_frames[ICO_SIZES.index(32)].save(output/'final-zero-icon-tray.png',optimize=True)
    write_ico(output/'final-zero-tray.ico',tray_frames)
    print('Packaged Blender artwork: app ICO and dedicated tray ICO, 16–256px.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
