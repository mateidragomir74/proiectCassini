"""AIS on disk: one folder per source, daily CSV files.

    fixes-YYYYMMDD.csv    t (ISO UTC), mmsi, lat, lon, sog_kn, cog_deg
    vessels.csv           mmsi, imo, name, ship_type, length_m, synthetic (0/1)

Loading gives one Track per MMSI, with times as numpy datetime64 and positions in lon/lat.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

FIX_COLS = ["t", "mmsi", "lat", "lon", "sog_kn", "cog_deg"]
VESSEL_COLS = ["mmsi", "imo", "name", "ship_type", "length_m", "synthetic"]


@dataclass
class Vessel:
    mmsi: int
    imo: str = ""
    name: str = ""
    ship_type: str = ""
    length_m: float = 0.0
    synthetic: bool = False


@dataclass
class Track:
    vessel: Vessel
    t: np.ndarray = field(default_factory=lambda: np.array([], dtype="datetime64[s]"))
    lat: np.ndarray = field(default_factory=lambda: np.array([]))
    lon: np.ndarray = field(default_factory=lambda: np.array([]))
    sog: np.ndarray = field(default_factory=lambda: np.array([]))
    cog: np.ndarray = field(default_factory=lambda: np.array([]))


def _day_files(folder: Path, start: datetime, end: datetime):
    day = start.date()
    while day <= end.date():
        f = folder / f"fixes-{day:%Y%m%d}.csv"
        if f.exists():
            yield f
        day += timedelta(days=1)


def append_fixes(folder: Path, rows: list[dict]) -> None:
    """Append fixes, each to the file of its own UTC day."""
    folder.mkdir(parents=True, exist_ok=True)
    by_day: dict[str, list[dict]] = {}
    for r in rows:
        by_day.setdefault(r["t"][:10].replace("-", ""), []).append(r)
    for day, rs in by_day.items():
        f = folder / f"fixes-{day}.csv"
        new = not f.exists()
        with f.open("a", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=FIX_COLS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerows(rs)


def write_vessels(folder: Path, vessels: dict[int, Vessel]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "vessels.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(VESSEL_COLS)
        for v in sorted(vessels.values(), key=lambda v: v.mmsi):
            w.writerow([v.mmsi, v.imo, v.name, v.ship_type, round(v.length_m), int(v.synthetic)])


def read_vessels(folder: Path) -> dict[int, Vessel]:
    f = folder / "vessels.csv"
    if not f.exists():
        return {}
    out = {}
    with f.open(newline="") as fh:
        for r in csv.DictReader(fh):
            m = int(r["mmsi"])
            out[m] = Vessel(m, r["imo"], r["name"], r["ship_type"], float(r["length_m"] or 0),
                            r.get("synthetic", "0") == "1")
    return out


def load_tracks(folder: Path, start: datetime, end: datetime) -> dict[int, Track]:
    """All fixes with start <= t <= end, grouped per vessel and sorted by time."""
    vessels = read_vessels(folder)
    raw: dict[int, list[tuple]] = {}
    lo, hi = np.datetime64(start.replace(tzinfo=None), "s"), np.datetime64(end.replace(tzinfo=None), "s")
    for f in _day_files(folder, start, end):
        with f.open(newline="") as fh:
            for r in csv.DictReader(fh):
                t = np.datetime64(r["t"].rstrip("Z"), "s")
                if lo <= t <= hi:
                    raw.setdefault(int(r["mmsi"]), []).append(
                        (t, float(r["lat"]), float(r["lon"]),
                         float(r["sog_kn"] or "nan"), float(r["cog_deg"] or "nan")))
    tracks = {}
    for m, rows in raw.items():
        rows.sort(key=lambda x: x[0])
        cols = list(zip(*rows))
        tracks[m] = Track(vessels.get(m, Vessel(m)), np.array(cols[0], dtype="datetime64[s]"),
                          np.array(cols[1]), np.array(cols[2]), np.array(cols[3]), np.array(cols[4]))
    return tracks
