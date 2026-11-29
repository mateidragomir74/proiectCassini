"""From a cross-referenced pass to events, and from events to scored alerts.

events_for_pass   radar indicators out of xref.json, plus the AIS behaviour rules over the pass window
build_alerts      group events per subject, add context factors, score, explain

Each event type counts once per alert (its points are not multiplied when it repeats); repeats are
mentioned in the explanation. Context factors: near_infrastructure, correlated_vessel.

GNSS interference: position_jump / speed_inconsistency / ais_position_contradicted events that fall inside an interference zone
(several vessels with the same anomaly in one place and time, see interference.py) are kept but marked
detail["waived_by_zone"]; their factor stays in the alert with 0 points and says why.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from .ais.store import load_tracks
from .events import POINTS, SCORE_MAX, ALERT_MIN, level_for, make_event
from .infra import nearest_infrastructure
from .interference import ZONE_TYPES, find_zones, in_zone
from .rules import RuleSettings, build_context, run_rules, _km

ROOT = Path(__file__).resolve().parent.parent
GROUP_WINDOW_H = 6
INFRA_KM = 8.0
CORRELATED_KM = 10.0
CORRELATED_PAD_MIN = 30


def _parse(t: str) -> datetime:
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---- events ----------------------------------------------------------------------------------

def radar_events(xref: dict, targets: dict[str, dict], scene: str, coverage: set, data_mode: str,
                 injected: bool, reach: int = 0) -> list[dict]:
    from .coverage import is_covered

    when = _iso(_parse(xref["scene_time"]))
    common = dict(scene=scene, injected=injected, data_mode=data_mode)
    out = []
    explained = {s["target"] for s in xref["silent_suspects"]}
    explained |= {n["contradicted_by"]["target"] for n in xref["no_radar_return"] if n.get("contradicted_by")}

    for tid in xref["dark_targets"]:
        if tid in explained:
            continue            # the silent vessel explains this target
        g = targets[tid]
        covered = is_covered(g["lon"], g["lat"], coverage, reach)
        typ = "sar_dark_target" if covered else "sar_dark_target_uncovered"
        out.append(make_event(id=f"{scene}:{typ}:{tid}", type=typ, time=when, lon=g["lon"], lat=g["lat"],
                              target=tid, detail={"inside_ais_coverage": covered,
                                                  "length_m": g.get("length_m")}, **common))

    for s in xref["silent_suspects"]:
        g = targets[s["target"]]
        out.append(make_event(
            id=f"{scene}:sar_gap_confirmation:{s['target']}", type="sar_gap_confirmation", time=when,
            lon=g["lon"], lat=g["lat"], mmsi=s["mmsi"], imo=s.get("imo"), name=s.get("name"),
            target=s["target"], detail={k: s[k] for k in (
                "silent_min", "distance_from_last_fix_km", "distance_from_projected_km", "reachable_km",
                "other_dark_targets_in_reach") if k in s}, **common))

    true_pos = {a["mmsi"]: a["true"] for a in xref["ais_positions"]}
    for n in xref["no_radar_return"]:
        lon, lat = true_pos[n["mmsi"]]
        out.append(make_event(
            id=f"{scene}:ais_no_radar_return:{n['mmsi']}", type="ais_no_radar_return", time=when,
            lon=lon, lat=lat, mmsi=n["mmsi"], imo=n.get("imo"), name=n.get("name"),
            detail={"length_m": n.get("length_m"), "ais_method": n.get("ais_method")}, **common))
        c = n.get("contradicted_by")
        if c:
            g = targets[c["target"]]
            out.append(make_event(
                id=f"{scene}:ais_position_contradicted:{n['mmsi']}", type="ais_position_contradicted", time=when,
                lon=g["lon"], lat=g["lat"], mmsi=n["mmsi"], imo=n.get("imo"), name=n.get("name"),
                target=c["target"], detail={k: c[k] for k in ("distance_km", "radar_length_m", "declared_length_m")}
                | {"ais_lon": lon, "ais_lat": lat}, **common))
    return out


def events_for_pass(run_dir: Path, ais_folder: Path, area, settings: RuleSettings | None = None,
                    cache_dir: Path | None = None) -> list[dict]:
    run_dir = Path(run_dir)
    scene = run_dir.name
    xref = json.loads((run_dir / "xref.json").read_text())
    fc = json.loads((run_dir / "targets.geojson").read_text())
    targets = {f["properties"]["id"]: f["properties"] for f in fc["features"]}
    synthetic = xref.get("ais_source") == "synthetic"
    mode = "SYNTHETIC_AIS" if synthetic else "REAL"

    scene_time = _parse(xref["scene_time"]).replace(tzinfo=None)
    start, end = scene_time - timedelta(hours=6), scene_time + timedelta(hours=1)
    tracks = load_tracks(Path(ais_folder), start, end)
    latest = max((tr.t[-1] for tr in tracks.values() if len(tr.t)), default=np.datetime64(end, "s"))
    ctx = build_context(area, tracks, cache_dir or ROOT / "cache" / area.key,
                        data_end=min(latest, np.datetime64(end, "s")), injected=synthetic, data_mode=mode)

    settings = settings or RuleSettings()
    events = radar_events(xref, targets, scene, ctx.coverage, mode, synthetic, settings.coverage_reach_cells)
    events += run_rules(tracks, ctx, settings)
    events = sorted(events, key=lambda e: (e["time"], e["id"]))
    apply_interference(events)
    return events


def apply_interference(events: list[dict]) -> list[dict]:
    """Find GNSS interference zones in `events` and mark the zone-type events inside one as waived
    (detail["waived_by_zone"] = zone id). Returns the zones. Safe to call twice."""
    zones = find_zones(events)
    for e in events:
        z = in_zone(e, zones) if e["type"] in ZONE_TYPES else None
        if z:
            e["detail"].update({"waived_by_zone": z["id"], "zone_vessels": len(z["vessels"]),
                                "zone_radius_km": z["radius_km"]})
    return zones


# ---- alerts ----------------------------------------------------------------------------------

def _hhmm(t: str) -> str:
    return _parse(t).strftime("%H:%M")


def _why(typ: str, evs: list[dict]) -> str:
    text = _why_plain(typ, evs)
    d = evs[0]["detail"]
    if d.get("waived_by_zone"):
        text += (f"; waived: {d.get('zone_vessels', '?')} vessels showed the same anomaly within "
                 f"{d.get('zone_radius_km', '?')} km (GNSS interference zone)")
    return text


def _why_plain(typ: str, evs: list[dict]) -> str:
    e, d = evs[0], evs[0]["detail"]
    more = f" (first of {len(evs)} occurrences)" if len(evs) > 1 else ""
    if typ == "ais_gap":
        text = (f"AIS went silent at {_hhmm(e['time'])} UTC inside AIS coverage and stayed off for at least "
                f"{d['silent_min']} min (to the end of the AIS data)")
    elif typ == "sar_gap_confirmation":
        text = (f"radar target {e['target']} lies {d['distance_from_last_fix_km']} km from where AIS stopped, "
                f"within the {d['reachable_km']} km the vessel could have covered in {d['silent_min']} min")
    elif typ == "ais_no_radar_return":
        text = (f"AIS places a {round(d.get('length_m') or 0)} m vessel in open water at image time "
                f"but the radar shows nothing there")
    elif typ == "ais_position_contradicted":
        text = (f"radar target {e['target']}, {round(d['radar_length_m'])} m long and without AIS, lies "
                f"{d['distance_km']} km from where AIS puts the vessel: consistent with the declared "
                f"{round(d['declared_length_m'])} m, so it is likely the real ship and the broadcast position false")
    elif typ == "speed_inconsistency":
        text = (f"moved at {d['implied_kn']} kn between two fixes {d['between_min']} min apart "
                f"while reporting {d['reported_kn']} kn at {_hhmm(e['time'])}")
    elif typ == "position_jump":
        text = (f"position jumped {d['distance_km']} km in {d['between_min']} min "
                f"(an implied {d['implied_kn']} kn) at {_hhmm(e['time'])}")
    elif typ == "loitering":
        text = (f"drifted within {d['max_radius_km']} km at {d['mean_sog_kn']} kn for {d['window_min']} min "
                f"from {_hhmm(e['time'])}, away from land and anchorages")
    elif typ == "sar_dark_target":
        text = (f"radar ship-sized target {e['target']} has no AIS vessel at image time, "
                f"in an area where AIS is normally received")
    elif typ == "sar_dark_target_uncovered":
        text = (f"radar ship-sized target {e['target']} has no AIS vessel, but AIS is poorly received there, "
                f"so the absence is weak evidence")
    else:
        text = typ
    return text[0].upper() + text[1:] + more


def _alert(subject: str, evs: list[dict]) -> dict:
    evs = sorted(evs, key=lambda e: e["time"])
    live = [e for e in evs if not e["detail"].get("waived_by_zone")]
    strongest = max(live or evs, key=lambda e: e["points"])
    ident = next((e for e in evs if e["mmsi"] is not None), evs[0])
    by_type: dict[str, list[dict]] = {}
    for e in evs:
        by_type.setdefault(e["type"], []).append(e)
    factors = []
    for t, es in by_type.items():
        scoring = [e for e in es if not e["detail"].get("waived_by_zone")]
        if scoring:
            factors.append({"type": t, "points": POINTS[t], "why": _why(t, scoring)})
        else:
            factors.append({"type": t, "points": 0, "why": _why(t, es), "waived": True,
                            "zone": es[0]["detail"]["waived_by_zone"]})
    factors.sort(key=lambda f: -f["points"])
    n_waived = sum(1 for f in factors if f.get("waived"))
    a = {
        "id": f"alert:{subject}:{evs[0]['time']}", "subject": subject, "layer": evs[0]["layer"],
        "mmsi": ident["mmsi"], "imo": ident["imo"], "name": ident["name"],
        "first_time": evs[0]["time"], "last_time": evs[-1]["time"],
        "lon": strongest["lon"], "lat": strongest["lat"], "events": [e["id"] for e in evs],
        "factors": factors, "injected": any(e["injected"] for e in evs), "data_mode": evs[0]["data_mode"],
        "_events": evs, "_scoring": bool(live),
    }
    if evs[0]["layer"] == "vessel":
        a["gnss_interference_context"] = {"transited_jamming_zone": n_waived > 0,
                                          "false_positive_penalties_waived": n_waived}
    return a


def _finish(a: dict) -> dict:
    a["score"] = min(SCORE_MAX, sum(f["points"] for f in a["factors"]))
    a["level"] = level_for(a["score"])
    a["explanation"] = " ".join(f"{f['why']} (+{f['points']})." for f in a["factors"])
    return a


def build_alerts(events: list[dict], infra: list[dict] | None = None) -> list[dict]:
    """All alerts, strongest first. Use split_alerts() to separate those under ALERT_MIN."""
    groups: dict[str, list[list[dict]]] = {}
    alerts_raw = []
    for e in sorted(events, key=lambda e: e["time"]):
        if e["layer"] == "area":
            alerts_raw.append((f"target:{e['scene']}:{e['target']}", [e]))
            continue
        runs = groups.setdefault(f"mmsi:{e['mmsi']}", [])
        if runs and _parse(e["time"]) - _parse(runs[-1][0]["time"]) <= timedelta(hours=GROUP_WINDOW_H):
            runs[-1].append(e)
        else:
            runs.append([e])
    for subject, runs in groups.items():
        alerts_raw += [(subject, r) for r in runs]
    alerts = [_alert(s, r) for s, r in alerts_raw]

    # context: infrastructure (any event of the alert near a feature), then correlated vessels
    for a in alerts:
        if not a["_scoring"]:
            a["_near"] = None
            continue                       # everything in it was waived: no context points either
        near = min((nearest_infrastructure(e["lon"], e["lat"], infra or []) for e in a["_events"]),
                   key=lambda r: r[0])
        a["_near"] = near
        if near[0] <= INFRA_KM:
            a["factors"].append({"type": "near_infrastructure", "points": POINTS["near_infrastructure"],
                                 "why": f"Within {near[0]:.1f} km of the {near[2]} {near[1]}"})
    pad = timedelta(minutes=CORRELATED_PAD_MIN)
    for a in alerts:
        if a["layer"] != "vessel" or not a["_scoring"]:
            continue                       # correlation is between identified vessels only
        others = [b for b in alerts if b is not a and b["subject"] != a["subject"] and b["layer"] == "vessel" and b["_scoring"]
                  and float(_km(a["lon"], a["lat"], b["lon"], b["lat"])) <= CORRELATED_KM
                  and _parse(a["first_time"]) - pad <= _parse(b["last_time"]) + pad
                  and _parse(b["first_time"]) - pad <= _parse(a["last_time"]) + pad]
        if others:
            b = min(others, key=lambda b: float(_km(a["lon"], a["lat"], b["lon"], b["lat"])))
            d = float(_km(a["lon"], a["lat"], b["lon"], b["lat"]))
            who = b["name"] or b["subject"]
            a["factors"].append({"type": "correlated_vessel", "points": POINTS["correlated_vessel"],
                                 "why": f"{who} raised its own alert {d:.1f} km away at an overlapping time"})
    for a in alerts:
        _finish(a)
        del a["_events"], a["_near"], a["_scoring"]
    return sorted(alerts, key=lambda a: (-a["score"], a["subject"]))


def split_alerts(alerts: list[dict]) -> tuple[list[dict], list[dict]]:
    """(alerts with score >= ALERT_MIN, the rest)."""
    return ([a for a in alerts if a["score"] >= ALERT_MIN], [a for a in alerts if a["score"] < ALERT_MIN])
