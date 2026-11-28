"""Offshore infrastructure near the area: platforms, pipelines, telecom cables.

Source: EMODnet Human Activities WFS (https://ows.emodnet-humanactivities.eu/wfs), CC BY 4.0.
`python -m shadowaudit.infra --fetch` downloads the layers, clips them to the area box and writes
assets/infrastructure.geojson. Nothing is invented: a layer with no feature in the box adds none.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import requests
import shapely
from shapely.geometry import Point, box, mapping, shape

from .aoi import AREAS

WFS = "https://ows.emodnet-humanactivities.eu/wfs"
SOURCE = "EMODnet Human Activities, CC BY 4.0"
ASSET = Path(__file__).resolve().parent.parent / "assets" / "infrastructure.geojson"

# WFS layer -> kind. EMODnet publishes cables per national/regional source, so several layers.
LAYERS = {
    "platforms": "platform",
    "pipelines": "pipeline",
    "pcablesbshcontis": "cable", "pcablesshom": "cable", "pcablesnve": "cable",
    "bshcontiscables": "cable", "cicacables": "cable", "shomcables": "cable",
    "sigcables": "cable", "maltacables": "cable", "ukfibrecables": "cable",
}


def _layer(name: str) -> list[dict]:
    r = requests.get(WFS, params={"service": "WFS", "version": "2.0.0", "request": "GetFeature",
                                  "typeNames": f"emodnet:{name}", "outputFormat": "application/json",
                                  "count": "50000"},
                     timeout=300, headers={"User-Agent": "shadowaudit-hackathon/0.1"})
    r.raise_for_status()
    return r.json()["features"]


def fetch(area_key: str = "varna") -> dict:
    """Download every layer, keep what touches the area box, clipped to it."""
    frame = box(*AREAS[area_key].lonlat_box)
    out = []
    for layer, kind in LAYERS.items():
        for f in _layer(layer):
            if not f.get("geometry"):
                continue
            geom = shape(f["geometry"])
            if not geom.intersects(frame):
                continue
            props = f.get("properties") or {}
            name = props.get("name") or props.get("platformid") or props.get("inspireid") or f"{kind} ({layer})"
            out.append({"type": "Feature", "geometry": mapping(geom.intersection(frame)),
                        "properties": {"kind": kind, "name": str(name).strip(), "source": SOURCE,
                                       "layer": f"emodnet:{layer}"}})
    return {"type": "FeatureCollection", "features": out}


def load_infrastructure(path: Path = ASSET) -> list[dict]:
    """GeoJSON features, or [] when the file has not been fetched yet."""
    path = Path(path)
    return json.loads(path.read_text())["features"] if path.exists() else []


def nearest_infrastructure(lon: float, lat: float, features: list[dict] | None = None):
    """(distance_km, feature_name, kind) of the closest feature; (inf, None, None) when there is none."""
    import math
    features = load_infrastructure() if features is None else features
    kx, ky = 111.32 * math.cos(math.radians(lat)), 110.57

    def to_km(xy):
        return (xy - (lon, lat)) * (kx, ky)

    best = (float("inf"), None, None)
    for f in features:
        d = shapely.transform(shape(f["geometry"]), to_km).distance(Point(0, 0))
        if d < best[0]:
            best = (float(d), f["properties"]["name"], f["properties"]["kind"])
    return best


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--fetch", action="store_true", help="download from EMODnet and write the asset")
    p.add_argument("--area", default="varna", choices=sorted(AREAS))
    a = p.parse_args(argv)
    if not a.fetch:
        feats = load_infrastructure()
        print(dict(Counter(f["properties"]["kind"] for f in feats)) or "no infrastructure file; use --fetch")
        return
    fc = fetch(a.area)
    ASSET.parent.mkdir(parents=True, exist_ok=True)
    ASSET.write_text(json.dumps(fc))
    counts = Counter(f["properties"]["kind"] for f in fc["features"])
    print(f"wrote {ASSET}")
    for kind in ("platform", "pipeline", "cable"):
        print(f"  {kind}: {counts.get(kind, 0)}")


if __name__ == "__main__":
    main()
