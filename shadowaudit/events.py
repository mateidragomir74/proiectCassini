"""Shared vocabulary: indicator types, their points, and the event / alert records every stage exchanges.

An EVENT is one indicator observed once (an AIS gap, a dark radar target, ...).
An ALERT groups the events about one subject (a vessel, or an unidentified radar target) and
carries the score. Events and alerts are plain dicts so they serialise straight to JSON.

Event fields
    id          stable string, unique per event (e.g. "<scene>:sar_dark_target:T005")
    type        one of POINTS
    layer       "vessel" (tied to an AIS identity) or "area" (an unidentified radar target)
    time        ISO 8601 UTC, when it happened (radar events: acquisition time)
    lon, lat    where
    mmsi, imo, name   identity for vessel-layer events, else None
    scene       Sentinel-1 scene id when radar is involved, else None
    target      radar target id within that scene, else None
    points      POINTS[type] (scoring may add context factors on top, never here)
    injected    True when the event comes from planted / synthetic data
    data_mode   "REAL" or "SYNTHETIC_AIS"
    detail      free-form dict with the numbers behind the event (minutes silent, distances, ...)

Alert fields
    id, subject ("mmsi:<n>" or "target:<scene>:<id>"), layer, mmsi, imo, name,
    first_time, last_time, lon, lat (of the strongest event),
    events      list of event ids
    factors     list of {"type", "points", "why"} (event types plus context factors)
    score       sum of factor points, capped at SCORE_MAX
    level       LEVELS name for the score
    explanation plain-language sentences, one per factor
    injected    any underlying event injected
    data_mode
"""
from __future__ import annotations

POINTS = {
    # vessel layer
    "ais_gap": 25,
    "sar_gap_confirmation": 40,
    "ais_no_radar_return": 20,
    "ais_position_contradicted": 30,
    "speed_inconsistency": 20,
    "loitering": 20,
    "position_jump": 20,
    # area layer
    "sar_dark_target": 35,
    "sar_dark_target_uncovered": 10,
    # context factors (added by scoring, both layers)
    "near_infrastructure": 15,
    "correlated_vessel": 10,
}

VESSEL_TYPES = {"ais_gap", "sar_gap_confirmation", "ais_no_radar_return", "ais_position_contradicted",
                "speed_inconsistency", "loitering", "position_jump"}
AREA_TYPES = {"sar_dark_target", "sar_dark_target_uncovered"}

SCORE_MAX = 100
ALERT_MIN = 30
LEVELS = [("critical", 75), ("high", 50), ("medium", 30), ("low", 0)]

DISCLAIMER = ("Behavioural and physical risk indicators for compliance prioritisation; "
              "not a legal determination.")


def level_for(score: int) -> str:
    return next(name for name, lo in LEVELS if score >= lo)


def make_event(*, id: str, type: str, time: str, lon: float, lat: float, mmsi=None, imo=None, name=None,
               scene=None, target=None, injected=False, data_mode="REAL", detail=None) -> dict:
    if type not in POINTS:
        raise ValueError(f"unknown event type {type}")
    return {
        "id": id, "type": type, "layer": "vessel" if type in VESSEL_TYPES else "area",
        "time": time, "lon": round(float(lon), 5), "lat": round(float(lat), 5),
        "mmsi": mmsi, "imo": imo or None, "name": name or None, "scene": scene, "target": target,
        "points": POINTS[type], "injected": bool(injected), "data_mode": data_mode, "detail": detail or {},
    }
