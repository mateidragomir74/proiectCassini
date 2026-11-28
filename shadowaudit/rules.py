"""AIS behaviour rules: each looks at one vessel track and returns events (see events.py).

    ais_gap              a regularly reporting vessel goes quiet for > 30 min in a place where
                         AIS is normally received, far from the box edge, land and anchorages
    speed_inconsistency  the distance between two fixes does not fit the speed the vessel reported
    position_jump        two fixes minutes apart that imply an impossible speed
    loitering            slow drifting in a small circle at sea (not moored, not at an anchorage)

All thresholds live in RuleSettings.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from .coverage import anchorage_cells, coverage_cells, in_anchorage, is_covered
from .events import make_event

KN_MS = 0.514444
KM_PER_DEG_LAT = 110.57


@dataclass
class RuleSettings:
    # coverage: a covered cell vouches for reception this many cells around it (4 cells = 0.2 deg,
    # about 15-22 km; roughly a shore station's reliable range, and what a sparse feed needs)
    coverage_reach_cells: int = 4
    # ais_gap
    gap_min: float = 30.0
    gap_regular_fixes: int = 6          # fixes in the hour before the gap
    gap_regular_window_min: float = 60.0
    gap_edge_km: float = 15.0
    gap_land_km: float = 2.0
    # speed_inconsistency
    speed_min_dt_min: float = 15.0
    speed_reported_min_kn: float = 3.0
    speed_ratio_lo: float = 0.5
    speed_ratio_hi: float = 1.5
    speed_stationary_kn: float = 0.5
    speed_stationary_implied_kn: float = 4.0
    # position_jump
    jump_max_dt_min: float = 10.0
    jump_kn: float = 50.0
    jump_min_m: float = 500.0           # ignore GPS-noise sized hops
    # loitering
    loiter_window_min: float = 45.0
    loiter_min_fixes: int = 20
    loiter_max_sog_kn: float = 3.0
    loiter_moored_sog_kn: float = 0.3
    loiter_radius_km: float = 3.0
    loiter_land_km: float = 2.0


@dataclass
class RuleContext:
    """What the rules need to know about the place and the data they are looking at."""
    box: tuple[float, float, float, float]            # west, south, east, north
    coverage: set = field(default_factory=set)
    anchorages: set = field(default_factory=set)
    shore_m: Callable[[float, float], float] = lambda lon, lat: float("inf")   # metres to land
    data_end: np.datetime64 | None = None             # end of the data window (a vessel silent at the end is in a gap)
    injected: bool = False
    data_mode: str = "REAL"


def build_context(area, tracks: dict, cache_dir: Path, data_end=None, injected=False,
                  data_mode="REAL") -> RuleContext:
    """Coverage and anchorages learned from `tracks`; land distance from the area's sea mask."""
    import rasterio
    from pyproj import Transformer
    from .coast import distance_to_land_m, sea_mask

    shore = distance_to_land_m(sea_mask(area, cache_dir), area.pixel_m)
    transform, w, h = area.grid()
    fwd = Transformer.from_crs(4326, area.epsg, always_xy=True).transform

    def shore_m(lon, lat):
        r, c = rasterio.transform.rowcol(transform, *fwd(lon, lat))
        return float(shore[r, c]) if 0 <= r < h and 0 <= c < w else float("inf")

    return RuleContext(area.lonlat_box, coverage_cells(tracks), anchorage_cells(tracks), shore_m,
                       data_end, injected, data_mode)


# ---- helpers ---------------------------------------------------------------------------------

def _iso(t) -> str:
    return str(np.datetime64(t, "s")) + "Z"


def _km(lon0, lat0, lon1, lat1):
    """Distance in km (equirectangular; fine for the tens of km we deal with)."""
    lat_m = np.radians((np.asarray(lat0) + np.asarray(lat1)) / 2)
    dx = (np.asarray(lon1) - np.asarray(lon0)) * np.cos(lat_m) * 111.32
    dy = (np.asarray(lat1) - np.asarray(lat0)) * KM_PER_DEG_LAT
    return np.hypot(dx, dy)


def _edge_km(lon, lat, box) -> float:
    w, s, e, n = box
    return float(min(_km(lon, lat, w, lat), _km(lon, lat, e, lat), _km(lon, lat, lon, s), _km(lon, lat, lon, n)))


def _fin(x):
    return float(x) if np.isfinite(x) else None


def _event(tr, ctx, type, i, detail):
    t = _iso(tr.t[i])
    v = tr.vessel
    return make_event(id=f"{v.mmsi}:{type}:{t}", type=type, time=t, lon=tr.lon[i], lat=tr.lat[i],
                      mmsi=v.mmsi, imo=v.imo or None, name=v.name or None,
                      injected=ctx.injected, data_mode=ctx.data_mode, detail=detail)


# ---- rules -----------------------------------------------------------------------------------

def ais_gap(tr, ctx: RuleContext, s: RuleSettings) -> list[dict]:
    out = []
    n = len(tr.t)
    if n == 0:
        return out
    end = ctx.data_end if ctx.data_end is not None else tr.t[-1]
    window = np.timedelta64(int(s.gap_regular_window_min * 60), "s")
    for i in range(n):
        nxt = tr.t[i + 1] if i + 1 < n else end
        silent = float((nxt - tr.t[i]) / np.timedelta64(1, "m"))
        if silent <= s.gap_min:
            continue
        lon, lat = float(tr.lon[i]), float(tr.lat[i])
        recent = i + 1 - int(np.searchsorted(tr.t, tr.t[i] - window))
        if recent < s.gap_regular_fixes:
            continue
        if not is_covered(lon, lat, ctx.coverage, s.coverage_reach_cells):
            continue
        if _edge_km(lon, lat, ctx.box) <= s.gap_edge_km:
            continue
        if ctx.shore_m(lon, lat) <= s.gap_land_km * 1000 or in_anchorage(lon, lat, ctx.anchorages):
            continue
        out.append(_event(tr, ctx, "ais_gap", i, {
            "silent_min": round(silent), "fixes_before": recent, "last_sog_kn": _fin(tr.sog[i]),
            "last_cog_deg": _fin(tr.cog[i]), "resumed": bool(i + 1 < n),
        }))
    return out


def speed_inconsistency(tr, ctx: RuleContext, s: RuleSettings) -> list[dict]:
    out = []
    for i in range(len(tr.t) - 1):
        dt = float((tr.t[i + 1] - tr.t[i]) / np.timedelta64(1, "m"))
        if dt < s.speed_min_dt_min:
            continue
        sogs = [x for x in (tr.sog[i], tr.sog[i + 1]) if np.isfinite(x)]
        if not sogs:
            continue
        reported = float(np.mean(sogs))
        dist = float(_km(tr.lon[i], tr.lat[i], tr.lon[i + 1], tr.lat[i + 1]))
        implied = dist * 1000 / (dt * 60) / KN_MS
        if reported >= s.speed_reported_min_kn:
            ratio = implied / reported
            bad = ratio < s.speed_ratio_lo or ratio > s.speed_ratio_hi
        else:
            ratio = None
            bad = max(sogs) <= s.speed_stationary_kn and implied > s.speed_stationary_implied_kn
        if bad:
            out.append(_event(tr, ctx, "speed_inconsistency", i + 1, {
                "implied_kn": round(implied, 1), "reported_kn": round(reported, 1),
                "ratio": None if ratio is None else round(ratio, 2),
                "between_min": round(dt), "distance_km": round(dist, 1)}))
    return out


def position_jump(tr, ctx: RuleContext, s: RuleSettings) -> list[dict]:
    out = []
    for i in range(len(tr.t) - 1):
        dt = float((tr.t[i + 1] - tr.t[i]) / np.timedelta64(1, "s"))
        if dt <= 0 or dt > s.jump_max_dt_min * 60:
            continue
        dist_m = float(_km(tr.lon[i], tr.lat[i], tr.lon[i + 1], tr.lat[i + 1])) * 1000
        implied = dist_m / dt / KN_MS
        if dist_m >= s.jump_min_m and implied > s.jump_kn:
            out.append(_event(tr, ctx, "position_jump", i + 1, {
                "implied_kn": round(implied), "distance_km": round(dist_m / 1000, 1),
                "between_min": round(dt / 60, 1)}))
    return out


def loitering(tr, ctx: RuleContext, s: RuleSettings) -> list[dict]:
    out = []
    n = len(tr.t)
    win = np.timedelta64(int(s.loiter_window_min * 60), "s")
    i = 0
    while i < n:
        j = int(np.searchsorted(tr.t, tr.t[i] + win, side="right"))   # window = fixes i..j-1
        if j - i >= s.loiter_min_fixes:
            sog = tr.sog[i:j]
            lon, lat = tr.lon[i:j], tr.lat[i:j]
            clon, clat = float(lon.mean()), float(lat.mean())
            radius = float(_km(lon, lat, clon, clat).max())
            if (np.isfinite(sog).all() and s.loiter_moored_sog_kn < sog.mean() <= s.loiter_max_sog_kn
                    and radius <= s.loiter_radius_km
                    and ctx.shore_m(clon, clat) > s.loiter_land_km * 1000
                    and not in_anchorage(clon, clat, ctx.anchorages)):
                out.append(_event(tr, ctx, "loitering", i, {
                    "window_min": round(float((tr.t[j - 1] - tr.t[i]) / np.timedelta64(1, "m"))),
                    "fixes": j - i, "mean_sog_kn": round(float(sog.mean()), 1),
                    "max_radius_km": round(radius, 1)}))
                i = j          # one event per episode
                continue
        i += 1
    return out


RULES = (ais_gap, speed_inconsistency, position_jump, loitering)


def run_rules(tracks: dict, ctx: RuleContext, s: RuleSettings | None = None) -> list[dict]:
    s = s or RuleSettings()
    events = []
    for tr in tracks.values():
        for rule in RULES:
            events.extend(rule(tr, ctx, s))
    return sorted(events, key=lambda e: (e["time"], e["id"]))
