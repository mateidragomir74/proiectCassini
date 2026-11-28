"""Fixed structures: radar returns that are not vessels.

Offshore platforms, wind masts, buoys and wrecks reflect strongly on every pass. A radar target is
treated as a fixed structure when it is
  - within PLATFORM_KM of a known platform (assets/infrastructure.geojson), or
  - seen at the same spot (within RECUR_KM) on at least RECUR_MIN_PASSES other processed passes.
Fixed structures are taken out before AIS matching, so they never become dark targets.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

PLATFORM_KM = 0.5
RECUR_KM = 0.2
RECUR_MIN_PASSES = 2


def _km(lon1, lat1, lon2, lat2):
    lat0 = np.radians((lat1 + lat2) / 2)
    return float(np.hypot((lon2 - lon1) * 111.32 * np.cos(lat0), (lat2 - lat1) * 110.57))


def _platforms(root: Path) -> list[tuple[float, float, str]]:
    f = root / "assets" / "infrastructure.geojson"
    if not f.exists():
        return []
    out = []
    for feat in json.loads(f.read_text()).get("features", []):
        g, p = feat.get("geometry") or {}, feat.get("properties") or {}
        if p.get("kind") == "platform" and g.get("type") == "Point":
            out.append((g["coordinates"][0], g["coordinates"][1], p.get("name") or "platform"))
    return out


def _other_passes(root: Path, area_key: str, scene: str) -> list[list[tuple[float, float]]]:
    passes = []
    for f in sorted((root / "runs" / area_key).glob("*/targets.geojson")):
        if f.parent.name == scene:
            continue
        feats = json.loads(f.read_text()).get("features", [])
        passes.append([tuple(ft["geometry"]["coordinates"]) for ft in feats])
    return passes


def find_fixed(targets: list[dict], area_key: str, scene: str, root: Path) -> dict[str, str]:
    """Map target id -> reason, for targets judged to be fixed structures."""
    platforms = _platforms(root)
    others = _other_passes(root, area_key, scene)
    fixed = {}
    for t in targets:
        for lon, lat, name in platforms:
            d = _km(t["lon"], t["lat"], lon, lat)
            if d <= PLATFORM_KM:
                fixed[t["id"]] = f"{d * 1000:.0f} m from {name}"
                break
        if t["id"] in fixed:
            continue
        hits = sum(any(_km(t["lon"], t["lat"], lo, la) <= RECUR_KM for lo, la in pts) for pts in others)
        if hits >= RECUR_MIN_PASSES:
            fixed[t["id"]] = f"same spot on {hits} other passes"
    return fixed
