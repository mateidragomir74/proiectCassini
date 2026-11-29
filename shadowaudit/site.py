"""Static data export for the ShadowAudit web page (public/).

    python -m shadowaudit.site [--area varna] [--out public/demo]

Writes, per processed pass, a Web-Mercator radar image that a Leaflet imageOverlay can place with
lat/lon bounds, plus a compact layers.json (targets, AIS positions, suspect links, alerts).
Also copies the infrastructure layer and, when the audit modules are available, the vessel reports.
The site itself has no server code: it is served as plain files.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from pyproj import Transformer
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject

from .aoi import AREAS
from .coast import sea_mask
from .render import to_db_gray

ROOT = Path(__file__).resolve().parent.parent
MAX_SIDE = 1800
JPEG_QUALITY = 80
LAND_RGB = np.array([48.0, 42.0, 34.0])

MODE_REAL = "REAL DATA"
MODE_SIM = "REAL RADAR · SIMULATED AIS"
MODE_RADAR_ONLY = "REAL RADAR · NO AIS CHECK"


def _web_mercator_image(img: np.ndarray, sea: np.ndarray, area, out_jpg: Path) -> list[list[float]]:
    """Reproject the radar image to EPSG:3857, shade land, save a JPEG; return [[s, w], [n, e]]."""
    src_tf, w, h = area.grid()
    src_crs = rasterio.crs.CRS.from_epsg(area.epsg)
    dst_crs = rasterio.crs.CRS.from_epsg(3857)

    # destination extent: Web Mercator bounding box of the (rotated) metric grid
    to_merc = Transformer.from_crs(area.epsg, 3857, always_xy=True).transform
    xs, ys = [], []
    for c, r in ((0, 0), (w, 0), (0, h), (w, h)):
        x, y = src_tf * (c, r)
        mx, my = to_merc(x, y)
        xs.append(mx)
        ys.append(my)
    left, right, bottom, top = min(xs), max(xs), min(ys), max(ys)
    scale = MAX_SIDE / max(right - left, top - bottom)
    dw, dh = max(1, int((right - left) * scale)), max(1, int((top - bottom) * scale))
    dst_tf = from_bounds(left, bottom, right, top, dw, dh)

    dst_img = np.full((dh, dw), np.nan, dtype=np.float32)
    reproject(img.astype(np.float32), dst_img, src_transform=src_tf, src_crs=src_crs, dst_transform=dst_tf,
              dst_crs=dst_crs, src_nodata=np.nan, dst_nodata=np.nan, resampling=Resampling.average)
    dst_sea = np.zeros((dh, dw), dtype=np.float32)
    reproject(sea.astype(np.float32), dst_sea, src_transform=src_tf, src_crs=src_crs, dst_transform=dst_tf,
              dst_crs=dst_crs, resampling=Resampling.average)
    sea_b = dst_sea > 0.5

    gray = to_db_gray(dst_img, sea_b).astype(np.float32)
    rgb = np.dstack([gray, gray, gray])
    land = ~sea_b
    rgb[land] = rgb[land] * 0.25 + LAND_RGB * 0.75
    rgb[~np.isfinite(dst_img) & sea_b] = (12, 16, 24)       # inside the box but outside the swath
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(out_jpg, quality=JPEG_QUALITY, optimize=True)

    inv = Transformer.from_crs(3857, 4326, always_xy=True).transform
    west, south = inv(left, bottom)
    east, north = inv(right, top)
    return [[round(south, 5), round(west, 5)], [round(north, 5), round(east, 5)]]


def _load_tracks(root: Path, area, scene: str, scene_time: datetime, source: str):
    from .ais.store import load_tracks
    folder = root / "data" / ("synthetic_ais" if source == "synthetic" else "ais") / area.key
    if source == "synthetic":
        folder = folder / scene
    try:
        return load_tracks(folder, scene_time - timedelta(hours=6), scene_time + timedelta(hours=1))
    except Exception:
        return {}


def _read_alerts(run: Path) -> list[dict]:
    f = run / "alerts.json"
    if not f.exists():
        return []
    data = json.loads(f.read_text())
    if isinstance(data, dict):
        data = data.get("alerts", [])
    return sorted(data, key=lambda a: -a.get("score", 0))


def _layers(run: Path, meta: dict, targets: list[dict], xref: dict | None, tracks: dict) -> dict:
    scene_time = datetime.fromisoformat(meta["acquired"])
    matched = {m["target"]: m for m in (xref or {}).get("matched", [])}
    suspects = {s["target"]: s for s in (xref or {}).get("silent_suspects", [])}
    dark = set((xref or {}).get("dark_targets", []))
    fixed = {f["target"]: f["why"] for f in (xref or {}).get("fixed_structures", [])}
    out_targets = []
    for t in targets:
        if xref is None:
            cls = "unchecked"
        elif t["id"] in suspects:
            cls = "suspect"
        elif t["id"] in matched:
            cls = "matched"
        elif t["id"] in fixed:
            cls = "fixed"
        else:
            cls = "dark"
        row = {"id": t["id"], "lon": t["lon"], "lat": t["lat"], "length_m": t.get("length_m"), "class": cls}
        if cls == "fixed":
            row["why"] = fixed[t["id"]]
        if t["id"] in matched:
            row["mmsi"] = matched[t["id"]]["mmsi"]
            row["name"] = matched[t["id"]].get("name")
        if t["id"] in suspects:
            s = suspects[t["id"]]
            row.update({"mmsi": s["mmsi"], "name": s.get("name"), "imo": s.get("imo"),
                        "silent_min": s["silent_min"]})
        out_targets.append(row)

    names = {}
    for key in ("matched", "silent_suspects", "no_radar_return"):
        for r in (xref or {}).get(key, []):
            names[r["mmsi"]] = r.get("name")
    no_ret = {n["mmsi"] for n in (xref or {}).get("no_radar_return", [])}
    matched_mmsi = {m["mmsi"] for m in matched.values()}
    ais = []
    for a in (xref or {}).get("ais_positions", []):
        mm = a["mmsi"]
        name = names.get(mm) or (tracks[mm].vessel.name if mm in tracks else None)
        status = "no_return" if mm in no_ret else "matched" if mm in matched_mmsi else "unmatched"
        ais.append({"mmsi": mm, "name": name, "lon": a["true"][0], "lat": a["true"][1],
                    "expected": a["expected_on_radar"], "status": status})

    links = []
    tpos = {t["id"]: t for t in targets}
    t_np = np.datetime64(scene_time.replace(tzinfo=None), "s")
    for tid, s in suspects.items():
        tr = tracks.get(s["mmsi"])
        if tr is None or len(tr.t) == 0:
            continue
        k = int(np.searchsorted(tr.t, t_np)) - 1
        if k < 0:
            continue
        links.append({"mmsi": s["mmsi"], "name": s.get("name"), "target": tid, "silent_min": s["silent_min"],
                      "from": [round(float(tr.lon[k]), 5), round(float(tr.lat[k]), 5)],
                      "to": [tpos[tid]["lon"], tpos[tid]["lat"]]})
    zones = []
    try:
        zones = json.loads((run / "interference.json").read_text()).get("zones", [])
    except (OSError, ValueError):
        pass
    return {"targets": out_targets, "ais": ais, "links": links, "alerts": _read_alerts(run), "zones": zones}


def _mode(xref: dict | None) -> tuple[str, str]:
    if xref is None:
        return "none", MODE_RADAR_ONLY
    src = xref.get("ais_source", "recorded")
    return src, (MODE_SIM if src == "synthetic" else MODE_REAL)


def export(area_key: str = "varna", out_dir: Path | None = None, root: Path | None = None) -> dict:
    root = Path(root) if root else ROOT
    out = Path(out_dir) if out_dir else root / "public" / "demo"
    area = AREAS[area_key]
    if not any((root / "runs" / area_key).glob("*/targets.geojson")):
        # A fresh clone has no processed passes: exporting would replace the committed demo
        # (which the live site serves) with an empty one. Build the demo first.
        raise SystemExit(f"no processed passes in runs/{area_key}/: run `python -m shadowaudit.build_demo` "
                         "first (the committed public/demo was left unchanged)")
    out.mkdir(parents=True, exist_ok=True)
    sea = sea_mask(area, root / "cache" / area_key)

    passes = []
    for run in sorted((root / "runs" / area_key).glob("*")):
        tg = run / "targets.geojson"
        if not tg.exists():
            continue
        fc = json.loads(tg.read_text())
        meta = fc["properties"]
        scene = meta["scene"]
        targets = [f["properties"] for f in fc["features"]]
        npy = root / "cache" / area_key / f"{scene}_vv.npy"
        if not npy.exists():
            continue
        xref = json.loads((run / "xref.json").read_text()) if (run / "xref.json").exists() else None
        source, label = _mode(xref)
        tracks = _load_tracks(root, area, scene, datetime.fromisoformat(meta["acquired"]), source) \
            if xref else {}

        pdir = out / "passes" / scene
        bounds = _web_mercator_image(np.load(npy), sea, area, pdir / "radar.jpg")
        layers = _layers(run, meta, targets, xref, tracks)
        (pdir / "layers.json").write_text(json.dumps(layers, separators=(",", ":")))
        counts = {"targets": len(layers["targets"]), "alerts": len(layers["alerts"])}
        for cls in ("matched", "dark", "suspect", "fixed"):
            counts[cls] = sum(1 for t in layers["targets"] if t["class"] == cls)
        passes.append({"scene": scene, "acquired": meta["acquired"], "orbit": meta.get("orbit"),
                       "ais_source": source, "mode_label": label, "overlay": f"passes/{scene}/radar.jpg",
                       "bounds": bounds, "counts": counts})
    passes.sort(key=lambda p: p["acquired"], reverse=True)
    (out / "passes.json").write_text(json.dumps(passes, indent=1))

    infra = root / "assets" / "infrastructure.geojson"
    if infra.exists():
        shutil.copyfile(infra, out / "infrastructure.geojson")

    n_vessels = _export_vessels(area_key, out, root)
    return {"passes": len(passes), "vessels": n_vessels, "out": str(out)}


def _export_vessels(area_key: str, out: Path, root: Path) -> int:
    """Vessel list, reports (JSON + printable HTML). Skipped quietly if the audit modules are absent."""
    (out / "vessels").mkdir(parents=True, exist_ok=True)
    try:
        from . import audit, report_html
        vessels = audit.list_vessels(area_key, root=root)
    except Exception as e:  # modules not written yet, or no data
        print(f"vessel reports skipped: {type(e).__name__}: {e}")
        (out / "vessels.json").write_text("[]")
        return 0
    done = []
    for v in vessels:
        imo = str(v["imo"] if isinstance(v, dict) else v)
        try:
            rep = audit.build_report(area_key, imo, days=90, root=root)
            (out / "vessels" / f"{imo}.json").write_text(json.dumps(rep, separators=(",", ":"), default=str))
            (out / "vessels" / f"{imo}.html").write_text(report_html.render_report_html(rep, root=root),
                                                         encoding="utf-8")
            done.append(v if isinstance(v, dict) else {"imo": imo})
        except Exception as e:
            print(f"vessel {imo} skipped: {type(e).__name__}: {e}")
    (out / "vessels.json").write_text(json.dumps(done, separators=(",", ":"), default=str))
    remove_stale_reports(out / "vessels", {str(v["imo"]) for v in done})
    return len(done)


REPORT_FILE = re.compile(r"^\d{7}\.(html|json)$")


def remove_stale_reports(folder: Path, keep: set[str]) -> list[str]:
    """Delete <imo>.html / <imo>.json report files in `folder` whose IMO is not in `keep`, so the site
    does not keep serving reports of vessels that are no longer listed. Touches nothing else."""
    removed = []
    if not folder.is_dir():
        return removed
    for f in sorted(folder.iterdir()):
        if f.is_file() and REPORT_FILE.match(f.name) and f.stem not in keep:
            f.unlink()
            removed.append(f.name)
    return removed


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", default="varna", choices=sorted(AREAS))
    p.add_argument("--out", type=Path, help="output folder (default public/demo)")
    a = p.parse_args(argv)
    print(json.dumps(export(a.area, a.out), indent=1))


if __name__ == "__main__":
    main()
