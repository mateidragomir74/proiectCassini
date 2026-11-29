"""GNSS interference zones: many vessels showing the same position anomaly in one place and time.

Jamming or spoofing makes the positions of every ship in an area jump together. One vessel with a
position_jump is suspicious; several vessels with one inside the same neighbourhood and hour point to
the signal environment, not to the vessels. find_zones() clusters those events, in_zone() tells
whether an event falls inside a zone (scoring then waives its penalty and says so).

A zone is {id, centre [lon, lat], radius_km, start, end, vessels [mmsi], n_events}; times are ISO UTC.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np

from .rules import _km

SEED_TYPES = ("position_jump", "speed_inconsistency")                    # these form zones
ZONE_TYPES = SEED_TYPES + ("ais_position_contradicted",)                 # these are waived inside one
PAD_KM = 0.5            # a zone circle is the cluster's extent plus this margin


def _parse(t: str) -> datetime:
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_zones(events: list[dict], radius_km: float = 15, window_min: float = 60, min_vessels: int = 3) -> list[dict]:
    """Cluster position_jump / speed_inconsistency events (single linkage: within radius_km and
    window_min of another event of the cluster). A cluster with events from >= min_vessels distinct
    vessels becomes a zone."""
    cand = [e for e in events if e["type"] in SEED_TYPES and e.get("mmsi") is not None]
    n = len(cand)
    if n < min_vessels:
        return []
    t = np.array([_parse(e["time"]).timestamp() for e in cand])
    lon = np.array([e["lon"] for e in cand])
    lat = np.array([e["lat"] for e in cand])
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(n):
        near = np.nonzero((np.abs(t - t[i]) <= window_min * 60) & (_km(lon, lat, lon[i], lat[i]) <= radius_km))[0]
        for j in near:
            parent[find(int(j))] = find(i)
    clusters: dict[int, list[int]] = {}
    for i in range(n):
        clusters.setdefault(find(i), []).append(i)

    zones = []
    for idx in clusters.values():
        mmsis = sorted({cand[i]["mmsi"] for i in idx})
        if len(mmsis) < min_vessels:
            continue
        clon, clat = float(lon[idx].mean()), float(lat[idx].mean())
        extent = float(_km(lon[idx], lat[idx], clon, clat).max())
        start, end = _iso(datetime.fromtimestamp(t[idx].min(), timezone.utc)), \
            _iso(datetime.fromtimestamp(t[idx].max(), timezone.utc))
        zones.append({"id": f"gnss:{start.replace('-', '').replace(':', '')[:13]}", "centre": [round(clon, 5), round(clat, 5)],
                      "radius_km": round(max(extent + PAD_KM, PAD_KM), 1), "start": start, "end": end,
                      "vessels": mmsis, "n_events": len(idx)})
    zones.sort(key=lambda z: z["start"])
    for k, z in enumerate(zones):                       # ids stay unique if two zones start in the same hour
        if sum(1 for o in zones if o["id"] == z["id"]) > 1:
            z["id"] += f"-{k}"
    return zones


def in_zone(event: dict, zones: list[dict]) -> dict | None:
    """The zone an event of a zone type lies in (inside the circle, between its first and last event)."""
    if event["type"] not in ZONE_TYPES:
        return None
    t = _parse(event["time"])
    for z in zones:
        if _parse(z["start"]) <= t <= _parse(z["end"]) and \
                float(_km(event["lon"], event["lat"], z["centre"][0], z["centre"][1])) <= z["radius_km"] + 1e-6:
            return z
    return None
