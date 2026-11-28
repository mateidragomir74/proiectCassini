"""Find Sentinel-1 IW GRD scenes over an area (Microsoft Planetary Computer STAC, no account needed)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import planetary_computer
import pystac_client
from shapely.geometry import box, shape

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "sentinel-1-grd"


@dataclass
class Scene:
    id: str
    acquired: datetime
    orbit: str
    area_share: float  # fraction of the area inside the scene footprint
    item: object       # the signed pystac Item


def _client():
    return pystac_client.Client.open(STAC_URL, modifier=planetary_computer.sign_inplace)


def find_scenes(area, start: str, end: str, min_share: float = 0.5) -> list[Scene]:
    """Scenes acquired between start and end (ISO dates) covering at least min_share of the area."""
    aoi = box(*area.lonlat_box)
    found = []
    for it in _client().search(collections=[COLLECTION], intersects=aoi, datetime=f"{start}/{end}").items():
        share = shape(it.geometry).intersection(aoi).area / aoi.area
        if share >= min_share:
            found.append(Scene(it.id, it.datetime, it.properties.get("sat:orbit_state", "?"), share, it))
    return sorted(found, key=lambda s: s.acquired, reverse=True)


def get_scene(scene_id: str) -> Scene:
    it = _client().get_collection(COLLECTION).get_item(scene_id)
    if it is None:
        raise LookupError(f"scene not found: {scene_id}")
    return Scene(it.id, it.datetime, it.properties.get("sat:orbit_state", "?"), float("nan"), it)
