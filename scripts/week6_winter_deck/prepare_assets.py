"""One-off preparation of the Week 6 winter deck images (run only when the source images change).

The approved originals live outside the repository (week6_kis_gorseller/). This script copies the four
images the deck uses into scripts/week6_winter_deck/assets/, downscaled and re-encoded so the single-file
deck stays small. The two mascot images have a plain white background: the background connected to
the image border is made transparent (the mascot's own white hat fur and cream face are enclosed by
the outline and stay opaque), so no white box shows on cards or on the snow pattern.

Usage:
  .venv/bin/python scripts/week6_winter_deck/prepare_assets.py /path/to/week6_kis_gorseller
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ASSETS = Path(__file__).resolve().parent / 'assets'
BACKGROUNDS = {  # source name -> (target name, width)
    'yesilvadi-kis-beyaz.jpg': ('cover-square.jpg', 1344),
    'kar-deseni.jpg': ('snow-pattern.jpg', 1344),
}
MASCOTS = {
    'maskot-yilbasi.jpg': ('mascot-wave.webp', 620),
    'maskot-kalkan.jpg': ('mascot-shield.webp', 620),
}


def cut_out(im: Image.Image) -> Image.Image:
    rgb = np.asarray(im.convert('RGB')).astype(np.int16)
    lo, hi = rgb.min(axis=2), rgb.max(axis=2)
    whiteish = (lo >= 228) & (hi - lo <= 22)
    labels, _ = ndimage.label(whiteish)
    border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    bg = np.isin(labels, border[border > 0])
    # soft edge: pixels next to the background fade by how white they are
    ring = ndimage.binary_dilation(bg, iterations=2) & ~bg
    alpha = np.full(lo.shape, 255, np.uint8)
    alpha[bg] = 0
    soft = np.clip((255 - lo[ring]) * 255 // 60, 0, 255).astype(np.uint8)
    alpha[ring] = np.maximum(soft, 0)
    out = Image.fromarray(np.dstack([rgb.astype(np.uint8), alpha]), 'RGBA')
    box = out.getbbox()
    return out.crop(box) if box else out


def main(src: Path) -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    for name, (target, width) in BACKGROUNDS.items():
        im = Image.open(src / name).convert('RGB')
        if im.width > width:
            im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
        im.save(ASSETS / target, 'JPEG', quality=84, optimize=True, progressive=True)
    for name, (target, height) in MASCOTS.items():
        im = cut_out(Image.open(src / name))
        if im.height > height:
            im = im.resize((round(im.width * height / im.height), height), Image.LANCZOS)
        im.save(ASSETS / target, 'WEBP', quality=86, method=6)
    for p in sorted(ASSETS.iterdir()):
        print(f'{p.name}: {p.stat().st_size:,} bytes')


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
