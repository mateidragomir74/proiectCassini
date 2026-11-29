"""Cross-reference radar targets with AIS at the moment the satellite passed.

1. Each AIS vessel's position at image time: interpolated between two fixes that bracket it,
   or dead-reckoned from the nearest fix for a short while.
2. Where the radar should see it: a ship moving towards or away from the radar is displaced
   along the flight direction in the SAR image (by slant range / platform speed times its
   line-of-sight speed). We predict that shift instead of just widening the search radius.
3. Targets and predicted positions are paired one-to-one (Hungarian assignment) inside a gate
   that grows with how old the AIS position is.

What is left over:
  dark target      a ship-sized radar return with no AIS vessel
  silent suspect   a vessel whose AIS stopped before the pass and that could have reached a
                   dark target since; paired one-to-one with the nearest such target
  no return        a large vessel whose near-certain AIS position is in imaged open sea, where
                   the radar sees nothing (a possible false position report)
  contradicted     a no-return vessel with a dark target of consistent size within reach: the
                   likely real ship, so the broadcast position is likely false (spoofed). Paired one
                   to one; a target a silent suspect already explains is never claimed
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from pyproj import Transformer
from scipy.optimize import linear_sum_assignment

KN = 0.514444          # m/s per knot
R_OVER_V_S = 115.0     # Sentinel-1 IW: slant range (~800-950 km) / platform speed (~7.6 km/s)
FLIGHT_BEARING = {"ascending": 347.0, "descending": 193.0}  # mid-latitude ground-track headings


@dataclass
class MatchSettings:
    max_interp_gap_min: float = 30.0
    max_extrap_min: float = 15.0
    gate_m: float = 800.0
    gate_m_per_min: float = 60.0        # extra gate per minute of dead reckoning
    max_shift_m: float = 2500.0         # cap on predicted azimuth shift (fast boats smear instead)
    silent_min_age_min: float = 30.0    # a vessel must have been silent this long to be a suspect
    silent_max_age_min: float = 360.0
    silent_min_speed_kn: float = 5.0
    silent_speed_margin: float = 1.3
    no_return_min_length_m: float = 80.0
    no_return_max_age_min: float = 5.0
    no_return_min_shore_m: float = 1000.0
    spoof_max_km: float = 20.0          # a dark target this close to a no-return position can contradict it
    spoof_len_tol_m: float = 40.0       # sizes are consistent within max(this, spoof_len_tol_frac * declared)
    spoof_len_tol_frac: float = 0.25


@dataclass
class AisAt:
    mmsi: int
    x: float
    y: float
    method: str        # "interp" or "dr"
    age_min: float     # 0 for interpolation, minutes of dead reckoning otherwise
    sog: float
    cog: float


def azimuth_shift(sog_kn: float, cog_deg: float, orbit: str, cap_m: float = 2500.0) -> tuple[float, float]:
    """(dx, dy) in metres east/north by which the radar return is displaced from the true position."""
    if not np.isfinite(sog_kn) or not np.isfinite(cog_deg) or sog_kn < 0.5:
        return 0.0, 0.0
    flight = np.radians(FLIGHT_BEARING.get(orbit, 347.0))
    look = flight + np.pi / 2                       # Sentinel-1 looks to the right
    c = np.radians(cog_deg)
    v = np.array([np.sin(c), np.cos(c)]) * sog_kn * KN
    v_look = float(v @ np.array([np.sin(look), np.cos(look)]))
    shift = float(np.clip(-R_OVER_V_S * v_look, -cap_m, cap_m))
    return shift * np.sin(flight), shift * np.cos(flight)


def _project(epsg: int):
    return Transformer.from_crs(4326, epsg, always_xy=True).transform


def position_at(track, t: np.datetime64, to_xy, s: MatchSettings) -> AisAt | None:
    if len(track.t) == 0:
        return None
    x, y = to_xy(track.lon, track.lat)
    x, y = np.asarray(x), np.asarray(y)
    k = int(np.searchsorted(track.t, t))
    if 0 < k < len(track.t):
        t0, t1 = track.t[k - 1], track.t[k]
        span = (t1 - t0) / np.timedelta64(1, "m")
        if span <= s.max_interp_gap_min:
            f = 0.0 if span == 0 else float((t - t0) / (t1 - t0))
            return AisAt(track.vessel.mmsi, x[k - 1] + f * (x[k] - x[k - 1]), y[k - 1] + f * (y[k] - y[k - 1]),
                         "interp", 0.0, float(np.nanmean(track.sog[k - 1:k + 1])), float(track.cog[k]))
    cands = [i for i in (k - 1, k) if 0 <= i < len(track.t)]
    i = min(cands, key=lambda j: abs(track.t[j] - t))
    age = float(abs(track.t[i] - t) / np.timedelta64(1, "m"))
    if age > s.max_extrap_min:
        return None
    sog, cog = float(track.sog[i]), float(track.cog[i])
    dt_s = float((t - track.t[i]) / np.timedelta64(1, "s"))
    dx = dy = 0.0
    if np.isfinite(sog) and np.isfinite(cog):
        dx, dy = np.sin(np.radians(cog)) * sog * KN * dt_s, np.cos(np.radians(cog)) * sog * KN * dt_s
    return AisAt(track.vessel.mmsi, x[i] + dx, y[i] + dy, "dr", age, sog, cog)


def _last_before(track, t, to_xy):
    k = int(np.searchsorted(track.t, t)) - 1
    if k < 0:
        return None
    x, y = to_xy(track.lon[k], track.lat[k])
    return k, float(x), float(y)


def cross_reference(targets: list[dict], tracks: dict, scene_time, orbit: str, area,
                    in_imaged_sea=None, s: MatchSettings | None = None) -> dict:
    """targets: dicts with id, lon, lat (+ anything else). Returns a JSON-ready result."""
    s = s or MatchSettings()
    to_xy = _project(area.epsg)
    t = np.datetime64(scene_time.replace(tzinfo=None), "s")
    tx, ty = to_xy(np.array([g["lon"] for g in targets]), np.array([g["lat"] for g in targets]))
    tx, ty = np.atleast_1d(tx), np.atleast_1d(ty)

    seen: list[AisAt] = []
    for tr in tracks.values():
        p = position_at(tr, t, to_xy, s)
        if p is not None:
            seen.append(p)

    # Predicted radar positions and gates
    px = np.array([p.x + azimuth_shift(p.sog, p.cog, orbit, s.max_shift_m)[0] for p in seen])
    py = np.array([p.y + azimuth_shift(p.sog, p.cog, orbit, s.max_shift_m)[1] for p in seen])
    gates = np.array([s.gate_m + s.gate_m_per_min * p.age_min for p in seen])

    matches, used_t, used_v = [], set(), set()
    if len(seen) and len(targets):
        d = np.hypot(px[:, None] - tx[None, :], py[:, None] - ty[None, :])
        big = 1e9
        cost = np.where(d <= gates[:, None], d, big)
        rows, cols = linear_sum_assignment(cost)
        for r, c in zip(rows, cols):
            if cost[r, c] < big:
                p = seen[r]
                raw = float(np.hypot(p.x - tx[c], p.y - ty[c]))
                matches.append({"target": targets[c]["id"], "mmsi": p.mmsi, "distance_m": round(float(d[r, c])),
                                "distance_without_shift_m": round(raw), "ais_method": p.method,
                                "ais_age_min": round(p.age_min, 1)})
                used_t.add(c)
                used_v.add(r)

    dark_idx = [i for i in range(len(targets)) if i not in used_t]

    # Silent suspects: vessels with no position at image time whose last fix is recent enough
    silent = []
    seen_ids = {p.mmsi for p in seen}
    for m, tr in tracks.items():
        if m in seen_ids:
            continue
        last = _last_before(tr, t, to_xy)
        if last is None:
            continue
        k, lx, ly = last
        age = float((t - tr.t[k]) / np.timedelta64(1, "m"))
        if not (s.silent_min_age_min <= age <= s.silent_max_age_min):
            continue
        sog = float(tr.sog[k]) if np.isfinite(tr.sog[k]) else 0.0
        cog = float(tr.cog[k]) if np.isfinite(tr.cog[k]) else np.nan
        radius = max(sog, s.silent_min_speed_kn) * KN * s.silent_speed_margin * age * 60 + s.gate_m
        # Where it would be now had it kept its last course and speed (stays put if unknown)
        run = sog * KN * age * 60 if np.isfinite(cog) else 0.0
        drx = lx + np.sin(np.radians(cog if np.isfinite(cog) else 0)) * run
        dry = ly + np.cos(np.radians(cog if np.isfinite(cog) else 0)) * run
        silent.append((m, lx, ly, drx, dry, age, radius))
    suspects = []
    if silent and dark_idx:
        reach_d = np.array([[np.hypot(sv[1] - tx[i], sv[2] - ty[i]) for i in dark_idx] for sv in silent])
        dr_d = np.array([[np.hypot(sv[3] - tx[i], sv[4] - ty[i]) for i in dark_idx] for sv in silent])
        reach = np.array([sv[6] for sv in silent])
        inside = reach_d <= reach[:, None]
        big = 1e12
        cost = np.where(inside, dr_d, big)
        rows, cols = linear_sum_assignment(cost)
        for r, c in zip(rows, cols):
            if cost[r, c] < big:
                m, lx, ly, _, _, age, radius = silent[r]
                suspects.append({"target": targets[dark_idx[c]]["id"], "mmsi": m, "silent_min": round(age),
                                 "distance_from_last_fix_km": round(reach_d[r, c] / 1000, 1),
                                 "distance_from_projected_km": round(dr_d[r, c] / 1000, 1),
                                 "reachable_km": round(radius / 1000, 1),
                                 "other_dark_targets_in_reach": int(inside[r].sum()) - 1})

    # No radar return where a large vessel says it is
    no_return = []
    for r, p in enumerate(seen):
        if r in used_v:
            continue
        v = tracks[p.mmsi].vessel
        if v.length_m < s.no_return_min_length_m or p.age_min > s.no_return_max_age_min:
            continue
        if in_imaged_sea is not None and not in_imaged_sea(p.x, p.y, s.no_return_min_shore_m):
            continue
        no_return.append({"mmsi": p.mmsi, "length_m": v.length_m, "ais_method": p.method, "_xy": (p.x, p.y)})

    # Contradicted: a dark target of consistent size near a no-return position (likely the real ship)
    contradictions = []
    claimable = [i for i in dark_idx if targets[i]["id"] not in {sp["target"] for sp in suspects}
                 and targets[i].get("length_m") is not None]
    if no_return and claimable:
        big = 1e12
        cost = np.full((len(no_return), len(claimable)), big)
        for r, n in enumerate(no_return):
            tol = max(s.spoof_len_tol_m, s.spoof_len_tol_frac * n["length_m"])
            for c, i in enumerate(claimable):
                d = float(np.hypot(n["_xy"][0] - tx[i], n["_xy"][1] - ty[i]))
                if d <= s.spoof_max_km * 1000 and abs(float(targets[i]["length_m"]) - n["length_m"]) <= tol:
                    cost[r, c] = d
        rows, cols = linear_sum_assignment(cost)
        for r, c in zip(rows, cols):
            if cost[r, c] < big:
                i = claimable[c]
                hit = {"target": targets[i]["id"], "distance_km": round(cost[r, c] / 1000, 1),
                       "radar_length_m": targets[i]["length_m"], "declared_length_m": no_return[r]["length_m"]}
                no_return[r]["contradicted_by"] = hit
                contradictions.append({"mmsi": no_return[r]["mmsi"], **hit})
    for n in no_return:
        del n["_xy"]

    inv = Transformer.from_crs(area.epsg, 4326, always_xy=True).transform

    def lonlat(x, y):
        lo, la = inv(x, y)
        return [round(float(lo), 5), round(float(la), 5)]

    return {
        "scene_time": scene_time.isoformat(),
        "orbit": orbit,
        "targets": len(targets),
        "ais_vessels_at_image_time": len(seen),
        "matched": matches,
        "dark_targets": [targets[i]["id"] for i in dark_idx],
        "silent_suspects": suspects,
        "no_radar_return": no_return,
        "position_contradictions": contradictions,
        "ais_positions": [{"mmsi": p.mmsi, "true": lonlat(p.x, p.y), "expected_on_radar": lonlat(px[i], py[i]),
                           "method": p.method} for i, p in enumerate(seen)],
    }
