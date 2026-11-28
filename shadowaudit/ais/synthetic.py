"""SYNTHETIC AIS for a processed pass, for demos and tests when no real AIS was recorded.

Every vessel is invented and flagged synthetic=1; its MMSI starts with 900 (no such country code)
and its IMO number fails the check digit. The traffic is built around the real radar targets:

  - most targets get a vessel whose AIS track puts it there at image time (anchored near the
    port, under way elsewhere), offset by the azimuth shift the radar would show
  - some targets get no AIS at all (dark targets)
  - one PERSISTENT vessel (MMSI 900000999, "SYNTH TANKER 99", same identity in every pass) whose role
    per pass is chosen with --persistent-role: "dark" = it switches its AIS off before the pass, heading
    for one of the dark targets; "normal" = it is matched normally to one open-sea radar target;
    "none" = absent from this pass
  - a few small fishing boats report positions where the radar sees nothing (too small to show)
  - one large vessel reports a position in open sea where the radar sees nothing

With --jamming (off by default) a GNSS interference episode is planted as well: for 20 minutes, 40-70
minutes before the pass, the reported positions of the vessels under way inside a 10 km disc on open sea are
displaced by 2-6 km in a common direction (spoofing-like), then return to normal. The disc is picked
around the persistent vessel when it is under way at that time (it is not on a pass where it has already
switched its AIS off).

What was planted is written to ground_truth.json next to the AIS files.

    python -m shadowaudit.ais.synthetic --scene <SCENE_ID>
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from pyproj import Transformer
from shapely import contains_xy
from shapely import transform as _shp_transform

from ..aoi import AREAS
from ..coast import sea_polygon
from ..xref import KN, azimuth_shift
from .imo import synthetic as synthetic_imo
from .store import Vessel, append_fixes, write_vessels

ROOT = Path(__file__).resolve().parents[2]
PORT = {"varna": (27.98, 43.19)}
PERSISTENT_MMSI = 900_000_999
PERSISTENT_NAME = "SYNTH TANKER 99"
PERSISTENT_LENGTH_M = 183.0
ROLES = ("dark", "normal", "none")


def persistent_vessel() -> Vessel:
    return Vessel(PERSISTENT_MMSI, synthetic_imo(999), PERSISTENT_NAME, "tanker", PERSISTENT_LENGTH_M, True)


def _iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def generate(targets_geojson: Path, area, out: Path, seed: int = 7, n_dark: int = 3, sea=None,
             persistent_role: str = "dark", jamming: bool = False) -> dict:
    """sea: optional lon/lat sea polygon; vessels then never report positions on land."""
    fc = json.loads(targets_geojson.read_text())
    meta = fc["properties"]
    t0 = datetime.fromisoformat(meta["acquired"]).replace(tzinfo=None, microsecond=0)
    orbit = meta["orbit"]
    rng = np.random.default_rng(seed)
    fwd = Transformer.from_crs(4326, area.epsg, always_xy=True).transform
    inv = Transformer.from_crs(area.epsg, 4326, always_xy=True).transform
    port = np.array(fwd(*PORT.get(area.key, area.sea_point)))
    sea_xy_poly = _shp_transform(sea, lambda c: np.column_stack(fwd(c[:, 0], c[:, 1]))) if sea is not None else None

    def on_sea(x, y):
        return True if sea_xy_poly is None else bool(contains_xy(sea_xy_poly, x, y))

    def sea_share(x, y, sog, cog):
        v = np.array([np.sin(np.radians(cog)), np.cos(np.radians(cog))]) * sog * KN
        dts = np.linspace(-3 * 3600, 3600, 25)
        return np.mean([on_sea(x + v[0] * dt, y + v[1] * dt) for dt in dts])

    feats = fc["features"]
    xy = np.array([fwd(*f["geometry"]["coordinates"]) for f in feats])
    near_port = np.hypot(*(xy - port).T) < 15_000
    offshore = [i for i, f in enumerate(feats) if not near_port[i] and f["properties"]["shore_km"] >= 8]
    dark = list(rng.choice(offshore, size=min(n_dark, len(offshore)), replace=False)) if offshore else []
    went_dark_target = dark[0] if dark and persistent_role == "dark" else None
    if persistent_role not in ROLES:
        raise ValueError(f"persistent_role must be one of {ROLES}")
    normal_target = None
    if persistent_role == "normal":
        pool = [i for i in range(len(feats)) if i not in dark and not near_port[i]]
        normal_target = int(rng.choice(pool)) if pool else None

    vessels: dict[int, Vessel] = {}
    fixes: list[dict] = []
    truth = {"scene": meta["scene"], "dark_targets": [feats[i]["properties"]["id"] for i in dark],
             "went_dark": None, "small_boats": [], "no_return": None, "matched": {},
             "persistent": {"mmsi": PERSISTENT_MMSI, "imo": persistent_vessel().imo, "role": persistent_role}}
    start, end = t0 - timedelta(hours=3), t0 + timedelta(hours=1)
    n = 0

    def new_vessel(name, kind, length):
        nonlocal n
        n += 1
        # numbers are unique per pass (day of year and half-day), so invented ships from different
        # passes never share an identity; only the persistent demo vessel recurs on purpose
        uid = (int(t0.strftime("%j")) * 2 + (t0.hour >= 12)) * 50 + n
        m = 900_000_000 + uid
        vessels[m] = Vessel(m, synthetic_imo(uid), f"SYNTH {name} {t0:%m%d}-{n:02d}", kind, float(length), True)
        return m

    def emit(m, x_at_t0, y_at_t0, sog, cog, every_s, t_from=start, t_to=end):
        t = t_from + timedelta(seconds=float(rng.uniform(0, every_s)))
        v = np.array([np.sin(np.radians(cog)), np.cos(np.radians(cog))]) * sog * KN
        while t <= t_to:
            if rng.random() > 0.05:                                   # some messages get lost
                dt = (t - t0).total_seconds()
                jitter = rng.normal(0, 8, 2) if sog > 0.5 else rng.normal(0, 15, 2)  # GPS noise / swinging
                x, y = x_at_t0 + v[0] * dt + jitter[0], y_at_t0 + v[1] * dt + jitter[1]
                if not on_sea(x, y):
                    t += timedelta(seconds=every_s)
                    continue
                lon, lat = inv(x, y)
                fixes.append({"t": _iso(t), "mmsi": m, "lat": round(lat, 6), "lon": round(lon, 6),
                              "sog_kn": round(sog + rng.normal(0, 0.2), 1) if sog > 0.5 else round(abs(rng.normal(0, 0.1)), 1),
                              "cog_deg": round((cog + rng.normal(0, 2)) % 360, 1)})
            t += timedelta(seconds=float(every_s * rng.uniform(0.8, 1.2)))

    for i, f in enumerate(feats):
        if i in dark:
            continue
        p = f["properties"]
        kind = str(rng.choice(["cargo", "cargo", "tanker"]))
        length = float(np.clip(p["length_m"] * rng.uniform(0.75, 0.95), 60, 300))
        if i == normal_target:
            m = PERSISTENT_MMSI
            vessels[m] = persistent_vessel()
        else:
            m = new_vessel("CARGO" if kind == "cargo" else "TANKER", kind, length)
        if near_port[i]:
            sog, cog, every = 0.0, float(rng.uniform(0, 360)), 180
        else:
            sog = float(rng.uniform(8, 13))
            both = [float(p["heading_deg"] % 360), float((p["heading_deg"] + 180) % 360)]
            rng.shuffle(both)
            cog = max(both, key=lambda c: sea_share(xy[i][0], xy[i][1], sog, c))
            every = 20
        dx, dy = azimuth_shift(sog, cog, orbit)
        x, y = xy[i][0] - dx + rng.normal(0, 40), xy[i][1] - dy + rng.normal(0, 40)
        emit(m, x, y, sog, cog, every)
        truth["matched"][p["id"]] = m

    if went_dark_target is not None:
        p = feats[went_dark_target]["properties"]
        m = PERSISTENT_MMSI
        vessels[m] = persistent_vessel()
        off_at = t0 - timedelta(minutes=95)
        w_, s_, e_, n_ = area.lonlat_box
        sog = 10.0
        for _try in range(500):          # heading whose last AIS fix lies on open sea inside the area
            cog = float(rng.uniform(0, 360))
            dx, dy = azimuth_shift(sog, cog, orbit)
            x, y = xy[went_dark_target][0] - dx, xy[went_dark_target][1] - dy
            back = 95 * 60 * sog * KN
            lx, ly = x - np.sin(np.radians(cog)) * back, y - np.cos(np.radians(cog)) * back
            llon, llat = inv(lx, ly)
            if w_ < llon < e_ and s_ < llat < n_ and on_sea(lx, ly) and sea_share(x, y, sog, cog) > 0.6:
                break
        emit(m, x, y, sog, cog, 20, t_to=off_at)
        truth["went_dark"] = {"mmsi": m, "imo": vessels[m].imo, "target": p["id"], "ais_off": _iso(off_at)}

    sea_xy = fwd(*area.sea_point)
    all_xy = xy if len(xy) else np.empty((0, 2))
    def far_from_targets(px, py, km):
        return len(all_xy) == 0 or np.min(np.hypot(all_xy[:, 0] - px, all_xy[:, 1] - py)) > km * 1000

    for _ in range(3):
        for _try in range(100):
            px, py = sea_xy[0] + rng.uniform(-20e3, 20e3), sea_xy[1] + rng.uniform(-15e3, 15e3)
            if far_from_targets(px, py, 5):
                break
        m = new_vessel("FISHER", "fishing", float(rng.uniform(15, 24)))
        emit(m, px, py, float(rng.uniform(2, 4)), float(rng.uniform(0, 360)), 30)
        truth["small_boats"].append(m)

    for _try in range(100):
        px, py = sea_xy[0] + rng.uniform(-15e3, 15e3), sea_xy[1] + rng.uniform(-10e3, 10e3)
        if far_from_targets(px, py, 8):
            break
    m = new_vessel("CARGO", "cargo", 190.0)
    emit(m, px, py, 11.0, float(rng.uniform(0, 360)), 20)
    truth["no_return"] = m

    if jamming:
        truth["jamming"] = _plant_jamming(fixes, t0, rng_seed=seed + 1000, fwd=fwd, inv=inv, on_sea=on_sea)

    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("fixes-*.csv"):
        old.unlink()
    fixes.sort(key=lambda r: r["t"])
    append_fixes(out, fixes)
    write_vessels(out, vessels)
    (out / "ground_truth.json").write_text(json.dumps(truth, indent=1))
    return truth


JAM_RADIUS_KM = 10.0
JAM_MIN_VESSELS = 4


def _plant_jamming(fixes: list[dict], t0: datetime, rng_seed: int, fwd, inv, on_sea) -> dict:
    """Displace the reported positions of vessels under way inside a disc for 20 min (in place).
    Returns the ground-truth record; "mmsi" is empty and "planted" False when no suitable disc exists."""
    rng = np.random.default_rng(rng_seed)
    start = t0 - timedelta(minutes=70) + timedelta(minutes=float(rng.uniform(0, 10)))
    end = start + timedelta(minutes=20)
    mid = start + timedelta(minutes=10)
    s_iso, e_iso, m_iso = _iso(start), _iso(end), _iso(mid)
    by_vessel: dict[int, list[dict]] = {}
    for f in fixes:
        if s_iso <= f["t"] <= e_iso:
            by_vessel.setdefault(f["mmsi"], []).append(f)
    pos = {}                                       # vessel under way in the window -> (x, y) at mid time
    for m, fs in by_vessel.items():
        if min(f["sog_kn"] for f in fs) < 5.0:
            continue
        near = min(fs, key=lambda f: abs((datetime.fromisoformat(f["t"].rstrip("Z")) - mid).total_seconds()))
        pos[m] = np.array(fwd(near["lon"], near["lat"]))
    record = {"planted": False, "centre": None, "radius_km": JAM_RADIUS_KM, "start": s_iso, "end": e_iso, "mmsi": []}
    if not pos:
        record["note"] = "no vessel under way in the window"
        return record
    candidates = [m for m in pos if PERSISTENT_MMSI not in pos or np.hypot(*(pos[m] - pos[PERSISTENT_MMSI])) <= JAM_RADIUS_KM * 1000]
    def members(c):
        return [m for m in pos if np.hypot(*(pos[m] - c)) <= JAM_RADIUS_KM * 1000]
    centre = max((pos[m] for m in candidates), key=lambda c: len(members(c)))
    chosen = members(centre)
    if PERSISTENT_MMSI not in pos:
        record["note"] = f"persistent vessel {PERSISTENT_MMSI} not under way in the window; not included"
    if len(chosen) < JAM_MIN_VESSELS:
        record["note"] = (record.get("note", "") + f" only {len(chosen)} vessels under way inside the disc "
                          f"(need {JAM_MIN_VESSELS}); nothing planted").strip()
        return record
    sizes = {m: float(rng.uniform(2.0, 6.0)) for m in chosen}
    base = float(rng.uniform(0, 360))
    for turn in range(36):                          # common bearing; first one that keeps every fix on sea
        bearing = (base + 10 * turn) % 360
        shifted = []
        for m in chosen:
            b = np.radians(bearing + rng.normal(0, 4))
            d = np.array([np.sin(b), np.cos(b)]) * sizes[m] * 1000
            for f in by_vessel[m]:
                x, y = fwd(f["lon"], f["lat"])
                shifted.append((f, x + d[0], y + d[1]))
        if all(on_sea(x, y) for _, x, y in shifted):
            for f, x, y in shifted:
                f["lon"], f["lat"] = (round(v, 6) for v in inv(x, y))
            record.update({"planted": True, "centre": [round(v, 5) for v in inv(*centre)],
                           "mmsi": sorted(chosen), "bearing_deg": round(bearing),
                           "displacement_km": {str(m): round(sizes[m], 1) for m in sorted(chosen)}})
            return record
    record["note"] = "no displacement direction keeps every vessel on sea; nothing planted"
    return record


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", default="varna", choices=sorted(AREAS))
    p.add_argument("--scene", required=True)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--persistent-role", choices=ROLES, default="dark",
                   help="role of the persistent demo vessel MMSI 900000999 in this pass")
    p.add_argument("--jamming", action="store_true",
                   help="plant a GNSS interference episode (displaced AIS positions) shortly before the pass")
    a = p.parse_args(argv)
    area = AREAS[a.area]
    targets = ROOT / "runs" / area.key / a.scene / "targets.geojson"
    out = ROOT / "data" / "synthetic_ais" / area.key / a.scene
    truth = generate(targets, area, out, a.seed, sea=sea_polygon(area, ROOT / "cache" / area.key),
                     persistent_role=a.persistent_role, jamming=a.jamming)
    print(json.dumps(truth, indent=1))


if __name__ == "__main__":
    main()
