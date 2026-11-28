"""Sea mask from OpenStreetMap coastlines (© OpenStreetMap contributors, ODbL).

The coastline ways inside the area, together with the area's border, cut the box into faces.
The face that holds the area's known sea point is the sea; everything else (land, islands,
lakes cut off by the coastline) is masked out.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import requests
from pyproj import Transformer
from rasterio.features import rasterize
from scipy.ndimage import distance_transform_edt
from shapely.geometry import LineString, Point, box, mapping, shape
from shapely.ops import polygonize, transform as shp_transform, unary_union

OVERPASS = "https://overpass-api.de/api/interpreter"


def _fetch_coastline(area) -> list[list[tuple[float, float]]]:
    w, s, e, n = area.lonlat_box
    bbox = f"{s - 0.05},{w - 0.05},{n + 0.05},{e + 0.05}"
    query = f'[out:json][timeout:120];way["natural"="coastline"]({bbox});out geom;'
    r = requests.post(OVERPASS, data={"data": query}, timeout=180,
                      headers={"User-Agent": "shadowaudit-hackathon/0.1"})
    r.raise_for_status()
    return [[(p["lon"], p["lat"]) for p in el["geometry"]]
            for el in r.json()["elements"] if el.get("geometry")]


def sea_polygon(area, cache_dir: Path):
    """Sea area as a shapely polygon in lon/lat, cached as GeoJSON."""
    cache = cache_dir / f"sea_{area.key}.geojson"
    if cache.exists():
        return shape(json.loads(cache.read_text())["geometry"])
    frame = box(*area.lonlat_box)
    lines = [LineString(c) for c in _fetch_coastline(area) if len(c) > 1]
    cut = unary_union([frame.boundary] + [ln.intersection(frame) for ln in lines])
    seed = Point(area.sea_point)
    sea = [f for f in polygonize(cut) if f.contains(seed)]
    if not sea:
        raise RuntimeError("could not find the sea face; check sea_point and the coastline download")
    poly = sea[0]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({
        "type": "Feature",
        "properties": {"source": "OpenStreetMap natural=coastline, ODbL"},
        "geometry": mapping(poly),
    }))
    return poly


def sea_mask(area, cache_dir: Path) -> np.ndarray:
    """Boolean grid, True on sea pixels."""
    transform, width, height = area.grid()
    to_grid = Transformer.from_crs(4326, area.epsg, always_xy=True).transform
    poly = shp_transform(to_grid, sea_polygon(area, cache_dir))
    grid = rasterize([(poly, 1)], out_shape=(height, width), transform=transform, fill=0, dtype="uint8")
    return grid.astype(bool)


def distance_to_land_m(mask: np.ndarray, pixel_m: float) -> np.ndarray:
    """Distance of each sea pixel to the nearest land pixel, in metres."""
    return distance_transform_edt(mask) * pixel_m
