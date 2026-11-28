"""Quick-look images of a processed pass: the radar image with land shaded and targets ringed."""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def to_db_gray(img: np.ndarray, sea: np.ndarray) -> np.ndarray:
    with np.errstate(invalid="ignore", divide="ignore"):
        db = 10 * np.log10(img)
    lo, hi = np.nanpercentile(db[sea & np.isfinite(db)], [2, 99.7])
    g = np.clip((db - lo) / (hi - lo), 0, 1)
    return np.nan_to_num(g * 255).astype(np.uint8)


def overview(img, sea, targets, max_side=2400) -> Image.Image:
    gray = to_db_gray(img, sea)
    rgb = np.dstack([gray, gray, gray]).astype(np.float32)
    land = ~sea
    rgb[land] = rgb[land] * 0.35 + np.array([90, 70, 40]) * 0.65
    pic = Image.fromarray(rgb.astype(np.uint8))
    scale = min(1.0, max_side / max(pic.size))
    if scale < 1:
        pic = pic.resize((int(pic.width * scale), int(pic.height * scale)), Image.LANCZOS)
    d = ImageDraw.Draw(pic)
    d.font = ImageFont.load_default(size=18)
    for t in targets:
        x, y = t.col * scale, t.row * scale
        d.ellipse([x - 9, y - 9, x + 9, y + 9], outline=(255, 40, 40), width=2)
        d.text((x + 11, y - 7), t.id, fill=(255, 220, 0))
    return pic


def chips(img, sea, targets, half=40, per_row=8, zoom=3) -> Image.Image:
    """Grid of crops centred on each target (each crop is 2*half px, 1.6 km at 20 m)."""
    gray = to_db_gray(img, sea)
    size = 2 * half * zoom
    rows = max(1, (len(targets) + per_row - 1) // per_row)
    sheet = Image.new("RGB", (per_row * size, rows * (size + 14)), (20, 20, 20))
    d = ImageDraw.Draw(sheet)
    for k, t in enumerate(targets):
        r, c = int(t.row), int(t.col)
        crop = np.zeros((2 * half, 2 * half), dtype=np.uint8)
        r0, c0 = r - half, c - half
        src = gray[max(r0, 0):r + half, max(c0, 0):c + half]
        crop[max(-r0, 0):max(-r0, 0) + src.shape[0], max(-c0, 0):max(-c0, 0) + src.shape[1]] = src
        tile = Image.fromarray(crop).resize((size, size), Image.NEAREST).convert("RGB")
        x, y = (k % per_row) * size, (k // per_row) * (size + 14)
        sheet.paste(tile, (x, y + 14))
        d.text((x + 3, y + 1), f"{t.id} {t.length_m:.0f}m +{t.peak_db:.0f}dB", fill=(255, 220, 0))
    return sheet
