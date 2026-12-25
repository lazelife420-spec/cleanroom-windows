"""Package the Shadow Core product artwork into native Windows icon files.

Generates multi-resolution icon containers and preview contact sheets.
Preserves existing Final Zero and Proof Foundry publisher assets unaltered.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
BRAND = ROOT / 'assets' / 'brand'

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from scripts.generate_icons import ICO_SIZES, verify_ico, write_ico  # noqa: E402


def main():
    src_path = BRAND / 'shadow_state' / 'extracted_0_512x512.png'
    app = Image.open(src_path).convert('RGBA')
    assert app.getchannel('A').getextrema() == (0, 255)

    app.save(BRAND / 'shadow-state-render.png', optimize=True)
    app.save(BRAND / 'shadow-state-logo.png', optimize=True)
    app.resize((256, 256), Image.Resampling.LANCZOS).save(BRAND / 'shadow-state-icon.png', optimize=True)
    app.resize((32, 32), Image.Resampling.LANCZOS).save(BRAND / 'shadow-state-emblem-32.png', optimize=True)
    app.resize((40, 40), Image.Resampling.LANCZOS).save(BRAND / 'shadow-state-emblem-40.png', optimize=True)

    frames = [app.resize((size, size), Image.Resampling.LANCZOS) for size in ICO_SIZES]
    write_ico(BRAND / 'shadow-state-icon.ico', frames)
    write_ico(BRAND / 'shadow-state-tray.ico', frames)

    frames[ICO_SIZES.index(32)].save(BRAND / 'shadow-state-icon-tray.png', optimize=True)
    for size in (16, 20, 24, 32, 48, 64):
        frames[ICO_SIZES.index(size)].save(BRAND / f'shadow-state-tray-{size}.png', optimize=True)

    expected = [(size, size) for size in ICO_SIZES]
    assert verify_ico(BRAND / 'shadow-state-icon.ico') == expected
    assert verify_ico(BRAND / 'shadow-state-tray.ico') == expected

    sheet = Image.new('RGB', (1000, 620), '#10161C')
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf', 20)
        small = ImageFont.truetype('C:/Windows/Fonts/segoeui.ttf', 15)
    except Exception:
        font = ImageFont.load_default()
        small = ImageFont.load_default()

    draw.text((24, 17), 'SHADOW STATE / The Shadow Core Identity', fill='#40D9C7', font=font)
    sheet.paste(app.resize((250, 250), Image.Resampling.LANCZOS), (24, 60), app.resize((250, 250), Image.Resampling.LANCZOS))
    draw.text((24, 320), 'Titanium S mark · transparent chassis', fill='#A5B4BD', font=small)

    for row, background in enumerate(('#10161C', '#eeeeee')):
        y = 65 + row * 260
        draw.rounded_rectangle((310, y, 978, y + 235), radius=12, fill=background)
        foreground = '#40D9C7' if row == 0 else '#283847'
        for column, size in enumerate((16, 20, 24, 32, 48, 64)):
            frame = frames[ICO_SIZES.index(size)]
            x = 332 + column * 106
            draw.text((x, y + 10), f'{size} px', fill=foreground, font=small)
            sheet.paste(frame, (x + (80 - size) // 2, y + 47 + (64 - size) // 2), frame)
            enlarged = frame.resize((80, 80), Image.Resampling.NEAREST)
            sheet.paste(enlarged, (x, y + 130), enlarged)

    draw.text((24, 580), 'Nothing runs unseen · The Proof Foundry', fill='#A5B4BD', font=small)
    sheet.save(BRAND / 'shadow-state-preview.png', optimize=True)

    manifest_path = BRAND / 'shadow-state-provenance.json'
    paths = [path for path in BRAND.glob('shadow-state*')]
    manifest = {
        'product': 'Shadow State',
        'publisher': 'The Proof Foundry',
        'tagline': 'Nothing runs unseen.',
        'icon_sizes': list(ICO_SIZES),
        'palette': {
            'obsidian': '#10161C',
            'gunmetal': '#38454F',
            'titanium': '#A5B4BD',
            'signal_teal': '#40D9C7',
            'fault_ember': '#FF694C',
        },
        'files': {str(p.relative_to(ROOT)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)},
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print('Shadow State icon suite verified across all sizes.')


if __name__ == '__main__':
    main()
