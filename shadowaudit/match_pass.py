"""Cross-reference one processed pass with AIS.

    python -m shadowaudit.match_pass --scene <SCENE_ID>                    # recorded AIS (data/ais/<area>)
    python -m shadowaudit.match_pass --scene <SCENE_ID> --synthetic        # synthetic AIS for that scene

Needs detect_pass to have run for the scene. Writes runs/<area>/<scene>/xref.json and xref.png.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image, ImageDraw, ImageFont
from pyproj import Transformer

from .ais.store import load_tracks
from .aoi import AREAS
from .coast import distance_to_land_m, sea_mask
from .fixed import find_fixed
from .render import to_db_gray
from .xref import cross_reference

ROOT = Path(__file__).resolve().parent


def _render(img, sea, area, targets, result, tracks, path: Path, crop_pad=60):
    transform, _, _ = area.grid()
    fwd = Transformer.from_crs(4326, area.epsg, always_xy=True).transform

    def rc(lon, lat):
        x, y = fwd(lon, lat)
        r, c = rasterio.transform.rowcol(transform, x, y, op=float)
        return float(c), float(r)

    gray = to_db_gray(img, sea)
    rgb = np.dstack([gray] * 3).astype(np.float32)
    rgb[~sea] = rgb[~sea] * 0.35 + np.array([90, 70, 40]) * 0.65
    pic = Image.fromarray(rgb.astype(np.uint8))
    scale = min(1.0, 2400 / max(pic.size))
    pic = pic.resize((int(pic.width * scale), int(pic.height * scale)), Image.LANCZOS)
    d = ImageDraw.Draw(pic)
    d.font = ImageFont.load_default(size=18)
    S = lambda p: (p[0] * scale, p[1] * scale)

    tpos = {t["id"]: S(rc(t["lon"], t["lat"])) for t in targets}
    expected = {a["mmsi"]: S(rc(*a["expected_on_radar"])) for a in result["ais_positions"]}
    true_pos = {a["mmsi"]: S(rc(*a["true"])) for a in result["ais_positions"]}
    dark = set(result["dark_targets"])
    suspects = {s["target"]: s for s in result["silent_suspects"]}
    no_ret = {n["mmsi"] for n in result["no_radar_return"]}

    # AIS tracks (thin) for context
    for m, tr in tracks.items():
        # break the line wherever reports stop for a while, so gaps are not drawn as straight runs
        breaks = np.nonzero(np.diff(tr.t) > np.timedelta64(10, "m"))[0] + 1
        for seg in np.split(np.arange(len(tr.t)), breaks):
            pts = [S(rc(tr.lon[i], tr.lat[i])) for i in seg[::6]]
            if len(pts) > 1:
                d.line(pts, fill=(70, 160, 200), width=1)
    for m in true_pos:
        x, y = true_pos[m]
        d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(80, 200, 255))
        ex, ey = expected[m]
        d.line([x, y, ex, ey], fill=(80, 200, 255), width=1)
    for mt in result["matched"]:
        x, y = tpos[mt["target"]]
        d.ellipse([x - 9, y - 9, x + 9, y + 9], outline=(60, 230, 90), width=2)
    for tid in dark:
        x, y = tpos[tid]
        col = (255, 150, 0) if tid in suspects else (255, 40, 40)
        d.ellipse([x - 12, y - 12, x + 12, y + 12], outline=col, width=3)
        d.text((x + 14, y - 8), tid + (" suspect" if tid in suspects else " DARK"), fill=col)
    for tid, s in suspects.items():
        tr = tracks[s["mmsi"]]
        lx, ly = S(rc(tr.lon[-1], tr.lat[-1]))
        x, y = tpos[tid]
        d.line([lx, ly, x, y], fill=(255, 150, 0), width=2)
        d.rectangle([lx - 4, ly - 4, lx + 4, ly + 4], outline=(255, 150, 0), width=2)
        d.text((lx + 6, ly + 4), f"AIS off {s['silent_min']} min", fill=(255, 150, 0))
    for m in no_ret:
        x, y = true_pos[m]
        d.rectangle([x - 10, y - 10, x + 10, y + 10], outline=(255, 60, 255), width=2)
        d.text((x + 12, y - 8), "no radar return", fill=(255, 60, 255))
    legend = [((60, 230, 90), "radar target matched to AIS"), ((255, 40, 40), "dark target (no AIS)"),
              ((255, 150, 0), "dark target + vessel whose AIS went silent"),
              ((255, 60, 255), "AIS position, no radar return"), ((80, 200, 255), "AIS position -> expected on radar")]
    for k, (col, txt) in enumerate(legend):
        d.rectangle([12, pic.height - 20 - 18 * (len(legend) - k), 24, pic.height - 8 - 18 * (len(legend) - k)], fill=col)
        d.text((30, pic.height - 20 - 18 * (len(legend) - k)), txt, fill=(255, 255, 255))
    pic.save(path)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", default="varna", choices=sorted(AREAS))
    p.add_argument("--scene", required=True)
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--ais", type=Path, help="AIS folder (overrides the default)")
    a = p.parse_args(argv)
    area = AREAS[a.area]
    root = ROOT.parent
    run = root / "runs" / area.key / a.scene
    fc = json.loads((run / "targets.geojson").read_text())
    meta = fc["properties"]
    targets = [f["properties"] for f in fc["features"]]
    scene_time = datetime.fromisoformat(meta["acquired"])
    ais = a.ais or (root / "data" / ("synthetic_ais" if a.synthetic else "ais") / area.key /
                    (a.scene if a.synthetic else ""))
    tracks = load_tracks(ais, scene_time - timedelta(hours=6), scene_time + timedelta(hours=1))
    if not tracks:
        raise SystemExit(f"no AIS found in {ais}")

    img = np.load(root / "cache" / area.key / f"{a.scene}_vv.npy")
    sea = sea_mask(area, root / "cache" / area.key)
    shore = distance_to_land_m(sea, area.pixel_m)
    transform, w, h = area.grid()

    def in_imaged_sea(x, y, min_shore_m):
        r, c = rasterio.transform.rowcol(transform, x, y)
        return 0 <= r < h and 0 <= c < w and np.isfinite(img[r, c]) and shore[r, c] >= min_shore_m

    fixed = find_fixed(targets, area.key, a.scene, root)
    vessels_only = [t for t in targets if t["id"] not in fixed]
    result = cross_reference(vessels_only, tracks, scene_time, meta["orbit"], area, in_imaged_sea)
    result["targets"] = len(targets)
    result["fixed_structures"] = [{"target": k, "why": v} for k, v in fixed.items()]
    result["ais_source"] = "synthetic" if a.synthetic else "recorded"
    names = {m: {"name": t.vessel.name, "imo": t.vessel.imo} for m, t in tracks.items()}
    for key in ("matched", "silent_suspects", "no_radar_return"):
        for row in result[key]:
            row.update(names.get(row["mmsi"], {}))
    (run / "xref.json").write_text(json.dumps(result, indent=1))
    _render(img, sea, area, targets, result, tracks, run / "xref.png")
    summary = {k: (len(v) if isinstance(v, list) else v) for k, v in result.items() if k != "ais_positions"}
    print(json.dumps(summary, indent=1))
    for s in result["silent_suspects"]:
        print(f"suspect: {s['name']} (IMO {s['imo']}) silent {s['silent_min']} min -> radar target {s['target']}")


if __name__ == "__main__":
    main()
