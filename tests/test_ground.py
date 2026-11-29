import json
import math
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from shadowaudit.ground import tile_bounds, tile_range, water_mask

GROUND = Path("public/demo/ground")
PASSES = Path("public/demo/passes")
needs_assets = pytest.mark.skipif(not (GROUND / "ground.json").exists(),
                                  reason="public/demo/ground/ground.json not baked yet (run python -m shadowaudit.ground)")


def test_tile_range():
    assert tile_range(27.45, 42.65, 29.35, 43.70, 11) == (1180, 747, 1190, 755)


def test_tile_bounds():
    w, s, e, n = tile_bounds(1180, 747, 1190, 755, 11)
    assert (round(w, 5), round(s, 5), round(e, 5), round(n, 5)) == (27.42188, 42.55308, 29.35547, 43.70759)


def test_water_mask_ignores_label_strokes():
    rgb = np.full((64, 64, 3), (170, 211, 223), np.uint8)
    rgb[30:33, :] = (90, 110, 160)  # text or a ferry line
    assert water_mask(rgb).all()


def test_water_mask_keeps_land():
    rgb = np.full((64, 64, 3), (170, 211, 223), np.uint8)
    rgb[10:40, 10:40] = (242, 239, 233)
    m = water_mask(rgb)
    assert not m[20:30, 20:30].any() and m[50:, 50:].all()


def _load():
    meta = json.loads((GROUND / "ground.json").read_text(encoding="utf-8"))
    mask = np.asarray(Image.open(GROUND / meta["mask"]))
    return meta, mask


def _my(lat):
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def _pix(meta, lon, lat):
    b = meta["bounds"]
    w, h = meta["size"]
    x = (lon - b["west"]) / (b["east"] - b["west"]) * w
    y = (_my(b["north"]) - _my(lat)) / (_my(b["north"]) - _my(b["south"])) * h
    return int(x), int(y)


@needs_assets
def test_ground_covers_radar():
    meta, mask = _load()
    b = meta["bounds"]
    assert b["south"] <= 42.88777 and b["north"] >= 43.46224
    assert b["west"] <= 27.89196 and b["east"] >= 28.91714
    w, h = meta["size"]
    assert Image.open(GROUND / meta["image"]).size == (w, h)
    assert Image.open(GROUND / meta["mask"]).size == (w, h)
    assert mask.shape == (h, w)


@needs_assets
def test_ships_are_on_water():
    meta, mask = _load()
    total = wet = 0
    for f in sorted(PASSES.glob("*/layers.json")):
        ly = json.loads(f.read_text(encoding="utf-8"))
        for p in ly["targets"] + ly["ais"]:
            if p["lon"] <= 28.0:
                continue
            x, y = _pix(meta, p["lon"], p["lat"])
            total += 1
            wet += mask[y, x] == 0
    assert total > 0
    assert wet / total >= 0.95, f"{wet}/{total} on water"


@needs_assets
def test_places():
    meta, _ = _load()
    places = meta["places"]
    b = meta["bounds"]
    assert 4 <= len(places) <= 12
    for p in places:
        assert p["name"].isascii()
        assert b["west"] <= p["lon"] <= b["east"] and b["south"] <= p["lat"] <= b["north"]
    varna = [p for p in places if p["name"] == "Varna"]
    assert len(varna) == 1
    dx = (varna[0]["lon"] - 27.915) * 111.32 * math.cos(math.radians(43.214))
    dy = (varna[0]["lat"] - 43.214) * 110.57
    assert math.hypot(dx, dy) <= 3


@needs_assets
def test_cape_kaliakra_is_land():
    meta, mask = _load()
    x, y = _pix(meta, 28.4655, 43.3640)
    assert mask[y, x] == 255
