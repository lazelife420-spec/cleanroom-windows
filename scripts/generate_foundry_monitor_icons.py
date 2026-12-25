"""Package Blender-rendered Monitor artwork; never alter Final Zero or PF assets."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from generate_icons import ICO_SIZES, verify_ico, write_ico

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / 'assets' / 'brand'


def main():
    app = Image.open(BRAND / 'foundry-monitor-render.png').convert('RGBA')
    tray = Image.open(BRAND / 'foundry-monitor-tray-render.png').convert('RGBA')
    assert app.getchannel('A').getextrema() == (0, 255)
    assert tray.getchannel('A').getextrema() == (0, 255)
    app.save(BRAND / 'foundry-monitor-logo.png', optimize=True)
    app.resize((256, 256), Image.Resampling.LANCZOS).save(BRAND / 'foundry-monitor-icon.png', optimize=True)
    frames = [app.resize((size, size), Image.Resampling.LANCZOS) for size in ICO_SIZES]
    write_ico(BRAND / 'foundry-monitor-icon.ico', frames)
    tray_frames = [tray.resize((size, size), Image.Resampling.LANCZOS) for size in ICO_SIZES]
    write_ico(BRAND / 'foundry-monitor-tray.ico', tray_frames)
    tray_frames[ICO_SIZES.index(32)].save(BRAND / 'foundry-monitor-icon-tray.png', optimize=True)
    for size in (16, 20, 24, 32, 48, 64):
        tray_frames[ICO_SIZES.index(size)].save(BRAND / f'foundry-monitor-tray-{size}.png', optimize=True)
    expected = [(size, size) for size in ICO_SIZES]
    assert verify_ico(BRAND / 'foundry-monitor-icon.ico') == expected
    assert verify_ico(BRAND / 'foundry-monitor-tray.ico') == expected
    # The sheet retains actual-size icons beside nearest-neighbor enlargement,
    # exposing legibility and alpha-edge failures at the real tray resolutions.
    sheet = Image.new('RGB', (1000, 620), '#16212b')
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf', 20)
    small = ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf', 15)
    draw.text((24, 17), 'FOUNDRY MONITOR / Blender instrument identity', fill='#e8f0f3', font=font)
    sheet.paste(app.resize((250, 250), Image.Resampling.LANCZOS), (24, 60), app.resize((250, 250), Image.Resampling.LANCZOS))
    draw.text((24, 320), 'Machined app icon · transparent outside', fill='#d4dfe6', font=small)
    for row, background in enumerate(('#17232e', '#eeeeee')):
        y = 65 + row * 260
        draw.rounded_rectangle((310, y, 978, y + 235), radius=12, fill=background)
        foreground = '#d5e3eb' if row == 0 else '#283847'
        for column, size in enumerate((16, 20, 24, 32, 48, 64)):
            frame = tray_frames[ICO_SIZES.index(size)]
            x = 332 + column * 106
            draw.text((x, y + 10), f'{size} px', fill=foreground, font=small)
            sheet.paste(frame, (x + (80 - size) // 2, y + 47 + (64 - size) // 2), frame)
            enlarged = frame.resize((80, 80), Image.Resampling.NEAREST)
            sheet.paste(enlarged, (x, y + 130), enlarged)
    draw.text((24, 580), 'Actual tray sizes above · pixel enlargement below · no runtime 3D rendering', fill='#b9cbd6', font=small)
    sheet.save(BRAND / 'foundry-monitor-preview.png', optimize=True)
    manifest_path = BRAND / 'foundry-monitor-provenance.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    paths = [Path(__file__)] + [path for path in BRAND.glob('foundry-monitor*') if path != manifest_path]
    manifest['icon_sizes'] = list(ICO_SIZES)
    manifest['files'].update({str(path.relative_to(ROOT)).replace('\\', '/'): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths})
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print('Monitor icon containers verified: 16,20,24,32,40,48,64,96,128,256 px; alpha retained.')


if __name__ == '__main__':
    main()
