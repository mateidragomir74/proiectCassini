"""Detect ships in one Sentinel-1 pass.

    python -m shadowaudit.detect_pass --list                 # recent scenes over the area
    python -m shadowaudit.detect_pass --scene <SCENE_ID>     # process one scene
    python -m shadowaudit.detect_pass --latest               # newest scene covering the area

Writes runs/<area>/<scene>/targets.geojson, overview.png and chips.png.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from .aoi import AREAS
from .coast import distance_to_land_m, sea_mask
from .render import chips, overview
from .s1.catalog import find_scenes, get_scene
from .s1.grd import pixel_to_lonlat, read_vv
from .ships import DetectorSettings, detect

ROOT = Path(__file__).resolve().parent.parent


def run(area, scene, out_root: Path, cache: Path) -> dict:
    out = out_root / area.key / scene.id
    out.mkdir(parents=True, exist_ok=True)
    img_cache = cache / area.key / f"{scene.id}_vv.npy"
    if img_cache.exists():
        img = np.load(img_cache)
    else:
        print(f"reading VV for {scene.id} ...")
        img = read_vv(scene, area)
        img_cache.parent.mkdir(parents=True, exist_ok=True)
        np.save(img_cache, img)
    sea = sea_mask(area, cache / area.key)
    shore = distance_to_land_m(sea, area.pixel_m)
    settings = DetectorSettings()

    def to_lonlat(r, c):
        lon, lat = pixel_to_lonlat(area, [r], [c])
        return lon[0], lat[0]

    targets = detect(img, sea, shore, area.pixel_m, to_lonlat, settings)
    meta = {
        "scene": scene.id,
        "acquired": scene.acquired.isoformat(),
        "orbit": scene.orbit,
        "area": area.key,
        "sea_share_imaged": round(float(np.mean(np.isfinite(img[sea]))), 3),
        "targets": len(targets),
        "settings": settings.__dict__,
        "processed": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    features = [
        {"type": "Feature",
         "geometry": {"type": "Point", "coordinates": [t.lon, t.lat]},
         "properties": {k: v for k, v in t.as_dict().items() if k not in ("row", "col")}}
        for t in targets
    ]
    (out / "targets.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "properties": meta, "features": features}, indent=1))
    overview(img, sea, targets).save(out / "overview.png")
    if targets:
        chips(img, sea, targets).save(out / "chips.png")
    print(json.dumps(meta, indent=1))
    return meta


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", default="varna", choices=sorted(AREAS))
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--list", action="store_true")
    g.add_argument("--latest", action="store_true")
    g.add_argument("--scene")
    p.add_argument("--days", type=int, default=21)
    p.add_argument("--out", type=Path, default=ROOT / "runs")
    p.add_argument("--cache", type=Path, default=ROOT / "cache")
    a = p.parse_args(argv)
    area = AREAS[a.area]
    if a.scene:
        scene = get_scene(a.scene)
    else:
        end = datetime.now(timezone.utc)
        start = (end - timedelta(days=a.days)).date().isoformat()
        scenes = find_scenes(area, start, end.date().isoformat())
        if a.list:
            for s in scenes:
                print(f"{s.id}  {s.acquired:%Y-%m-%d %H:%M}Z  {s.orbit:<10}  area {s.area_share:.0%}")
            return
        if not scenes:
            raise SystemExit("no scene covers the area in that period")
        scene = scenes[0]
    run(area, scene, a.out, a.cache)


if __name__ == "__main__":
    main()
