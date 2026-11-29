"""Bake a dark, stylised ground image of the Varna coast from OpenStreetMap tiles.

Outputs (under --out): ground.jpg, land_mask.png (255 = land, 0 = water), ground.json.
Water is found by colour in the standard OSM tiles (zoom 11). Any failed tile or
Overpass request exits non-zero; there is no typed-in fallback.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageFilter
from scipy import ndimage as ndi

ZOOM = 11
TILE = 256
WATER_RGB = (170, 211, 223)
WATER_TOL = 14
CLOSE_SIZE = 5
MIN_LAND_PX = 150
MIN_WATER_PX = 400
MIN_LAND_RADIUS = 5  # px; an isolated land piece must have an inscribed circle this big
HEADERS = {"User-Agent": "ShadowAudit-ground-bake/1.0"}
TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
CREDIT = "© OpenStreetMap contributors (ODbL)"
# Bake footprint: slightly larger than the radar footprint.
BAKE_BOUNDS = (27.45, 42.65, 29.35, 43.70)
CACHE = Path("cache/osm_tiles")


def _tx(lon: float, z: int) -> float:
    return (lon + 180.0) / 360.0 * (2 ** z)


def _ty(lat: float, z: int) -> float:
    r = math.radians(lat)
    return (1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * (2 ** z)


def _lon(x: float, z: int) -> float:
    return x / (2 ** z) * 360.0 - 180.0


def _lat(y: float, z: int) -> float:
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / (2 ** z)))))


def tile_range(west, south, east, north, z):
    """Inclusive tile range (x0, y0, x1, y1) covering the box."""
    return (int(_tx(west, z)), int(_ty(north, z)), int(_tx(east, z)), int(_ty(south, z)))


def tile_bounds(x0, y0, x1, y1, z):
    """Geographic (west, south, east, north) of the inclusive tile range."""
    return (_lon(x0, z), _lat(y1 + 1, z), _lon(x1 + 1, z), _lat(y0, z))


def _drop_small(mask: np.ndarray, min_px: int, keep_border: bool = False) -> np.ndarray:
    """Remove connected components of `mask` smaller than min_px."""
    lab, n = ndi.label(mask)
    if not n:
        return mask
    sizes = ndi.sum(mask, lab, index=np.arange(1, n + 1))
    drop = np.zeros(n + 1, bool)
    drop[1:] = sizes < min_px
    if keep_border:
        edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
        drop[edge] = False
    return mask & ~drop[lab]


def water_mask(rgb: np.ndarray) -> np.ndarray:
    """True = water. Colour match, closing over text strokes, then clean-up.

    The closing bridges label strokes and ferry lines drawn over water. Land that is
    only a thin line (sea borders, pipelines, platform outlines) is opened away, but
    land within 3 px of a solid core is restored so the cape tips survive. Small
    ponds and thin rivers inland become land; big lakes and the sea stay water.
    """
    diff = np.abs(rgb.astype(np.int16) - np.array(WATER_RGB, np.int16)).max(axis=2)
    water = diff <= WATER_TOL
    pad = 8  # replicate the border so morphology does not eat the image edge
    water = np.pad(water, pad, mode="edge")
    water = ndi.binary_closing(water, structure=np.ones((CLOSE_SIZE, CLOSE_SIZE), bool),
                               border_value=1)
    land = ~water
    box = np.ones((3, 3), bool)
    core = ndi.binary_opening(land, structure=box)
    land &= ndi.binary_dilation(core, structure=box, iterations=3)
    land = _drop_small(land, MIN_LAND_PX)
    # sea borders, pipelines and platform outlines: separate land pieces that are never thick
    lab, n = ndi.label(land)
    if n:
        thick = ndi.maximum(ndi.distance_transform_edt(land), lab, index=np.arange(1, n + 1))
        keep = np.zeros(n + 1, bool)
        keep[1:] = thick >= MIN_LAND_RADIUS
        land &= keep[lab]
    water = ~land
    water = ndi.binary_opening(water, structure=box, border_value=1)
    water = _drop_small(water, MIN_WATER_PX, keep_border=True)
    return water[pad:-pad, pad:-pad]


def style(water: np.ndarray) -> Image.Image:
    """Dark sea, dark-teal land, thin bright coastline with a soft glow."""
    h, w = water.shape
    sea = np.array((3, 14, 22), np.float32)
    land = np.array((9, 38, 52), np.float32)
    img = np.where(water[..., None], sea, land).astype(np.float32)
    # gentle shading on land: lighter away from the coast
    dist = ndi.distance_transform_edt(~water)
    img += (np.clip(dist / 40.0, 0, 1)[..., None] * np.array((2, 7, 8), np.float32)) * (~water)[..., None]
    # coastline: land pixels bordering water
    edge = ~water & ~ndi.binary_erosion(~water, iterations=1, border_value=1)
    edge_img = Image.fromarray((edge * 255).astype(np.uint8))
    line = np.asarray(edge_img.filter(ImageFilter.GaussianBlur(0.7)), np.float32) / 255.0
    glow = np.asarray(edge_img.filter(ImageFilter.GaussianBlur(5)), np.float32) / 255.0
    col = np.array((124, 198, 232), np.float32)
    img += glow[..., None] * col * 0.55
    img = img * (1 - np.clip(line, 0, 1)[..., None] * 0.9) + col * np.clip(line * 1.4, 0, 1)[..., None] * 0.9
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")


def _get(url, *, params=None, data=None, tries=3, timeout=60):
    last = None
    for i in range(tries):
        try:
            r = (requests.post if data is not None else requests.get)(
                url, params=params, data=data, headers=HEADERS, timeout=timeout)
            r.raise_for_status()
            return r
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"request failed after {tries} tries: {url}: {last}")


def fetch_tiles(x0, y0, x1, y1, z=ZOOM, cache=CACHE, pause=0.2) -> Image.Image:
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    mosaic = Image.new("RGB", ((x1 - x0 + 1) * TILE, (y1 - y0 + 1) * TILE))
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            f = cache / f"{z}_{x}_{y}.png"
            if not f.exists():
                data = _get(TILE_URL.format(z=z, x=x, y=y)).content
                f.write_bytes(data)
                time.sleep(pause)
            tile = Image.open(f).convert("RGB")
            mosaic.paste(tile, ((x - x0) * TILE, (y - y0) * TILE))
    return mosaic


def fetch_places(bounds) -> list[dict]:
    w, s, e, n = bounds["west"], bounds["south"], bounds["east"], bounds["north"]
    bb = f"{s},{w},{n},{e}"
    q = (f'[out:json][timeout:60];('
         f'node["place"~"^(city|town)$"]({bb});'
         f'node["natural"="cape"]["name"~"Kaliakra|Калиакра"]({bb});'
         f');out body;')
    els = _get(OVERPASS_URL, data={"data": q}).json()["elements"]
    towns, capes = [], []
    for el in els:
        tags = el.get("tags", {})
        name = tags.get("name:en") or tags.get("int_name")
        if not name:
            continue
        item = {"name": name, "lon": round(el["lon"], 5), "lat": round(el["lat"], 5)}
        if tags.get("natural") == "cape":
            capes.append({**item, "kind": "cape"})
        elif tags.get("place") in ("city", "town"):
            try:
                pop = int(str(tags.get("population", "0")).replace(" ", "").replace(",", ""))
            except ValueError:
                pop = 0
            towns.append((pop, {**item, "kind": tags["place"]}))
    towns.sort(key=lambda t: (t[1]["name"] != "Varna", -t[0]))
    return [t[1] for t in towns[:10]] + capes[:1]


def bake(out: Path, cache=CACHE) -> dict:
    x0, y0, x1, y1 = tile_range(*BAKE_BOUNDS, ZOOM)
    w, s, e, n = tile_bounds(x0, y0, x1, y1, ZOOM)
    bounds = {"west": round(w, 5), "south": round(s, 5), "east": round(e, 5), "north": round(n, 5)}
    places = fetch_places(bounds)  # fail early, before the 99 tiles
    mosaic = fetch_tiles(x0, y0, x1, y1, ZOOM, cache)
    water = water_mask(np.asarray(mosaic))
    out.mkdir(parents=True, exist_ok=True)
    style(water).save(out / "ground.jpg", quality=88, optimize=True)
    Image.fromarray(np.where(water, 0, 255).astype(np.uint8), "L").save(out / "land_mask.png", optimize=True)
    meta = {"bounds": bounds, "size": [mosaic.width, mosaic.height], "image": "ground.jpg",
            "mask": "land_mask.png", "places": places, "credit": CREDIT}
    (out / "ground.json").write_text(json.dumps(meta, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    return meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m shadowaudit.ground")
    ap.add_argument("--out", default="public/demo/ground")
    a = ap.parse_args(argv)
    try:
        meta = bake(Path(a.out))
    except Exception as exc:  # noqa: BLE001
        print(f"ground bake failed: {exc}", file=sys.stderr)
        return 1
    print(f"wrote {a.out}: {meta['size']} px, places: {[p['name'] for p in meta['places']]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
