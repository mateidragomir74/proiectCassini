"""The synthetic AIS-spoofing case in the PocketBase `vessels` collection, scored by the real rules.

SYNTH TANKER 77 (MMSI 900000777, IMO 9007777, which fails the check digit) is invented: a smooth
AIS track, one fix every 3 min at 11.2 kn on 200 deg, that puts it in open sea at the 2026-11-11
Sentinel-1 pass where the radar sees nothing. The radar targets are the real ones of that pass
(public/demo/passes/<scene>/layers.json). Only the targets the pipeline left dark are offered to the
cross-reference (the AIS of the other vessels is not stored in layers.json), so the result is what the
pipeline would add to that pass for this one vessel.

    python -m shadowaudit.pb_spoof_case            # print the record
    python -m shadowaudit.pb_spoof_case --upload   # create the collection if missing and upsert (needs .env.local)
"""
from __future__ import annotations

import argparse
import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from .ais.imo import is_valid
from .ais.store import Track, Vessel
from .coverage import cell_of
from .aoi import AREAS
from .infra import load_infrastructure
from .scoring import build_alerts, radar_events
from .xref import cross_reference

ROOT = Path(__file__).resolve().parent.parent
SCENE = "S1C_IW_GRDH_1SDV_20261111T041309_20261111T041334_010284_014898"
T0 = datetime(2026, 11, 11, 4, 13, 22, tzinfo=timezone.utc)
MMSI, IMO, NAME, LENGTH_M = 900_000_777, "9007777", "SYNTH TANKER 77", 228.0
AIS_AT_PASS = (28.240, 43.090)        # open sea; nearest radar return 6.3 km (the gas platform)
KN, COG = 11.2, 200.0


def _at(minutes: float) -> tuple[float, float]:
    d = KN * 1.852 * minutes / 60
    lon0, lat0 = AIS_AT_PASS
    return (lon0 + d * math.sin(math.radians(COG)) / (111.32 * math.cos(math.radians(lat0))),
            lat0 + d * math.cos(math.radians(COG)) / 110.57)


def track() -> list[dict]:
    out = []
    for m in range(-120, 31, 3):
        lon, lat = _at(m)
        out.append({"t": (T0 + timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "lon": round(lon, 5), "lat": round(lat, 5), "sog_kn": KN, "cog": COG})
    return out


def build() -> dict:
    assert not is_valid(IMO), "synthetic vessels must carry an IMO that fails the check digit"
    fixes = track()
    tr = Track(Vessel(MMSI, IMO, NAME, "tanker", LENGTH_M, True),
               np.array([np.datetime64(f["t"].rstrip("Z"), "s") for f in fixes]),
               np.array([f["lat"] for f in fixes]), np.array([f["lon"] for f in fixes]),
               np.full(len(fixes), KN), np.full(len(fixes), COG))
    layers = json.loads((ROOT / "public/demo/passes" / SCENE / "layers.json").read_text())
    dark = [t for t in layers["targets"] if t["class"] == "dark"]
    orbit = next(p["orbit"] for p in json.loads((ROOT / "public/demo/passes.json").read_text()) if p["scene"] == SCENE)
    xref = cross_reference(dark, {MMSI: tr}, T0, orbit, AREAS["varna"], lambda x, y, m: True)
    for n in xref["no_radar_return"]:
        n.update(name=NAME, imo=IMO)
    xref["ais_source"] = "synthetic"
    targets = {t["id"]: t for t in dark}
    cells = {cell_of(t["lon"], t["lat"], 0.05) for t in dark}     # the pass area has AIS reception
    events = [e for e in radar_events(xref, targets, SCENE, cells, "SYNTHETIC_AIS", True) if e["mmsi"] == MMSI]
    alert = next(a for a in build_alerts(events, load_infrastructure()) if a["mmsi"] == MMSI)
    c = (xref["no_radar_return"] or [{}])[0].get("contradicted_by") or {}
    real = next((t for t in dark if t["id"] == c.get("target")), None)
    return {
        "imo": IMO, "mmsi": MMSI, "name": NAME, "vessel_type": "tanker", "declared_length_m": LENGTH_M,
        "synthetic": True, "data_mode": "SYNTHETIC_AIS",
        "risk_score": alert["score"], "risk_tier": alert["level"],
        "finding": "ais_position_contradicted" if c else "ais_no_radar_return",
        "scene": SCENE, "acquired": T0.strftime("%Y-%m-%d %H:%M:%S.000Z"),
        "ais_position": {"lon": AIS_AT_PASS[0], "lat": AIS_AT_PASS[1]},
        "radar_position": {"lon": real["lon"], "lat": real["lat"]} if real else None,
        "explanation": (f"AIS is clean: a fix every 3 min for 2.5 h at a steady {KN} kn, no gaps, no jumps. "
                        + alert["explanation"]),
        "signals": [{"type": f["type"], "weight": f["points"], "timestamp_utc": alert["first_time"],
                     "sentinel1_scene_id": SCENE, "injected": True, "explanation": f["why"]} for f in alert["factors"]],
        "sar_evidence": {"contradicted_by": c or None, "alert": {k: alert[k] for k in ("id", "score", "level")},
                         "note": "The radar targets and image are real (Sentinel-1); SYNTH TANKER 77 and its AIS are invented."},
        "ais_track": fixes,
    }


def upload(rec: dict) -> str:
    import requests
    env = dict(l.strip().split("=", 1) for l in (ROOT / ".env.local").read_text().splitlines()
               if "=" in l and not l.startswith("#"))
    pb = os.environ.get("PB_URL") or env.get("PB_URL", "https://cassini-db.andreidobrin.com")
    s = requests.Session()
    r = s.post(f"{pb}/api/collections/_superusers/auth-with-password",
               json={"identity": env["PB_ADMIN_EMAIL"], "password": env["PB_ADMIN_PASSWORD"]})
    r.raise_for_status()
    s.headers["Authorization"] = r.json()["token"]
    if s.get(f"{pb}/api/collections/vessels").status_code == 404:
        s.post(f"{pb}/api/collections", json=json.loads((ROOT / "schema/vessels.json").read_text())).raise_for_status()
    old = s.get(f"{pb}/api/collections/vessels/records", params={"filter": f'imo = "{IMO}"'}).json()["items"]
    r = (s.patch(f"{pb}/api/collections/vessels/records/{old[0]['id']}", json=rec) if old
         else s.post(f"{pb}/api/collections/vessels/records", json=rec))
    r.raise_for_status()
    return r.json()["id"]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--upload", action="store_true")
    a = p.parse_args(argv)
    rec = build()
    print(json.dumps({k: v for k, v in rec.items() if k != "ais_track"}, indent=1))
    if a.upload:
        print("uploaded", upload(rec))


if __name__ == "__main__":
    main()
