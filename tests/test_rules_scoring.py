from datetime import datetime, timedelta

import numpy as np

from shadowaudit.ais.store import Track, Vessel
from shadowaudit.aoi import AREAS
from shadowaudit.coverage import anchorage_cells, cell_of, coverage_cells, in_anchorage, is_covered
from shadowaudit.events import ALERT_MIN, POINTS, level_for, make_event
from shadowaudit.rules import RuleContext, RuleSettings, loitering, position_jump, ais_gap, speed_inconsistency
from shadowaudit.scoring import build_alerts, radar_events, split_alerts

AREA = AREAS["varna"]
T0 = datetime(2026, 11, 24, 12, 0, 0)
S = RuleSettings(coverage_reach_cells=0)       # exact cells, so "outside" is easy to build


def track(mmsi, lons, lats, every_s=300, sog=10.0, start=T0, name=""):
    n = len(lons)
    ts = np.array([np.datetime64(start + timedelta(seconds=every_s * k), "s") for k in range(n)])
    return Track(Vessel(mmsi, name=name or f"V{mmsi}", imo="9000016"), ts, np.array(lats, float),
                 np.array(lons, float), np.full(n, float(sog)), np.full(n, 90.0))


def busy_cell_tracks(lon=28.42, lat=43.22):
    """Two vessels reporting every 30 s for an hour inside one 0.05-degree cell: it becomes covered."""
    return {m: track(m, np.full(120, lon + 0.002 * k), np.full(120, lat + 0.002 * k), every_s=30)
            for k, m in enumerate((1, 2))}


def ctx_for(tracks, shore_m=lambda lon, lat: 30_000.0, end=None):
    return RuleContext(AREA.lonlat_box, coverage_cells(tracks), anchorage_cells(tracks), shore_m,
                       end if end is not None else np.datetime64(T0 + timedelta(hours=4), "s"))


def regular_then_silent(lon, lat, n=12):
    # 12 fixes 5 min apart (an hour of reporting), then nothing
    return track(9, np.full(n, lon), np.full(n, lat), every_s=300)


def test_coverage_and_anchorage_cells():
    tracks = busy_cell_tracks()
    cov = coverage_cells(tracks)
    assert is_covered(28.421, 43.221, cov) and not is_covered(28.7, 43.4, cov)
    assert is_covered(28.7, 43.4, cov, reach=100)           # reach carries coverage outwards
    # a single vessel is not coverage
    assert coverage_cells({1: tracks[1]}) == set()
    # three vessels stopped in one 0.02-degree cell make an anchorage
    still = {m: track(m, np.full(10, 28.5), np.full(10, 43.3), sog=0.1) for m in (5, 6, 7)}
    assert in_anchorage(28.5, 43.3, anchorage_cells(still)) and not in_anchorage(28.6, 43.3, anchorage_cells(still))


def test_gap_fires_inside_coverage_not_outside_or_near_land():
    base = busy_cell_tracks()
    lon, lat = 28.421, 43.221                                    # in the covered cell, > 15 km from the box edge
    ghost = regular_then_silent(lon, lat)
    ev = ais_gap(ghost, ctx_for(base | {9: ghost}), S)
    assert len(ev) == 1 and ev[0]["type"] == "ais_gap" and ev[0]["points"] == POINTS["ais_gap"]
    assert ev[0]["id"] == f"9:ais_gap:{ev[0]['time']}" and ev[0]["detail"]["silent_min"] >= 180
    assert ev[0]["detail"]["last_sog_kn"] == 10.0

    # same behaviour where no other vessel was ever heard: not covered, no event
    far = regular_then_silent(28.70, 43.35)
    assert ais_gap(far, ctx_for(base | {9: far}), S) == []
    # inside coverage but 1 km from land
    assert ais_gap(ghost, ctx_for(base | {9: ghost}, shore_m=lambda lo, la: 1000.0), S) == []
    # inside coverage but within 15 km of the box edge (it just sailed out of the area)
    edge_lon = AREA.west + 0.05
    edge = regular_then_silent(edge_lon, 43.2)
    c = ctx_for({1: track(1, np.full(30, edge_lon), np.full(30, 43.2), every_s=30),
                 2: track(2, np.full(30, edge_lon), np.full(30, 43.2), every_s=30), 9: edge})
    assert is_covered(edge_lon, 43.2, c.coverage) and ais_gap(edge, c, S) == []
    # not a regular reporter: only 3 fixes in the hour before
    sparse = track(9, np.full(3, lon), np.full(3, lat), every_s=1200)
    assert ais_gap(sparse, ctx_for(base | {9: sparse}), S) == []
    # a short pause (20 min) is not a gap
    short = track(9, np.full(12, lon), np.full(12, lat), every_s=300)
    assert ais_gap(short, ctx_for(base | {9: short}, end=np.datetime64(T0 + timedelta(minutes=75), "s")), S) == []


def test_position_jump_and_speed_inconsistency():
    lons = [28.40, 28.41, 28.80, 28.81]                    # 0.39 deg (~31 km) in 5 min
    t = track(3, lons, np.full(4, 43.2), every_s=300, sog=10)
    ev = position_jump(t, ctx_for({}), S)
    assert [e["type"] for e in ev] == ["position_jump"] and ev[0]["detail"]["implied_kn"] > 50
    # ordinary 10 kn steps do not jump
    ok = track(3, 28.40 + 0.0016 * np.arange(10), np.full(10, 43.2), every_s=300, sog=10)
    assert position_jump(ok, ctx_for({}), S) == []
    # 20 min apart, reported 10 kn but moved ~31 km => implied ~50 kn
    slow = track(4, [28.40, 28.79], [43.2, 43.2], every_s=1200, sog=10)
    ev = speed_inconsistency(slow, ctx_for({}), S)
    assert len(ev) == 1 and ev[0]["detail"]["ratio"] > 1.5


def test_loitering_only_at_sea_and_not_moored():
    n = 30
    lon = 28.40 + 0.002 * np.sin(np.arange(n))
    drift = track(5, lon, np.full(n, 43.2), every_s=120, sog=1.5)          # 58 min, 30 fixes, 1.5 kn
    assert [e["type"] for e in loitering(drift, ctx_for({}), S)] == ["loitering"]
    moored = track(5, lon, np.full(n, 43.2), every_s=120, sog=0.1)
    assert loitering(moored, ctx_for({}), S) == []
    assert loitering(drift, ctx_for({}, shore_m=lambda lo, la: 1500.0), S) == []


def _ev(type, mmsi=None, lon=28.4, lat=43.2, minutes=0, **kw):
    t = (T0 + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
    detail = kw.pop("detail", {})
    return make_event(id=f"{mmsi or 'x'}:{type}:{t}:{kw.get('target', '')}", type=type, time=t, lon=lon, lat=lat,
                      mmsi=mmsi, name=f"V{mmsi}" if mmsi else None, detail=detail, **kw)


GAP = {"silent_min": 95, "last_sog_kn": 10.0}
CONF = {"silent_min": 95, "distance_from_last_fix_km": 29.2, "reachable_km": 38.6}


def test_scoring_cap_levels_and_context():
    evs = [_ev("ais_gap", 7, minutes=0, detail=GAP),
           _ev("sar_gap_confirmation", 7, minutes=60, detail=CONF, scene="s", target="T1"),
           _ev("speed_inconsistency", 7, minutes=70, detail={"implied_kn": 30, "reported_kn": 8, "between_min": 20}),
           _ev("position_jump", 7, minutes=80, detail={"implied_kn": 90, "distance_km": 20, "between_min": 5}),
           _ev("loitering", 7, minutes=90, detail={"max_radius_km": 1, "mean_sog_kn": 1, "window_min": 45})]
    (a,) = build_alerts(evs, [])
    assert sum(POINTS[e["type"]] for e in evs) > 100 and a["score"] == 100 and a["level"] == "critical"
    assert a["explanation"].startswith("AIS silent for 95 min from 12:00 UTC") or "12:00 UTC" in a["explanation"]

    assert [level_for(x) for x in (0, 29, 30, 49, 50, 74, 75, 100)] == \
        ["low", "low", "medium", "medium", "high", "high", "critical", "critical"]

    gap_only = [_ev("ais_gap", 8, detail=GAP)]
    assert build_alerts(gap_only, [])[0]["score"] == 25
    platform = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [28.42, 43.2]},
                 "properties": {"kind": "platform", "name": "GAS PLATFORM"}}]
    (near,) = build_alerts(gap_only, platform)
    assert near["score"] == 25 + POINTS["near_infrastructure"] and "GAS PLATFORM" in near["explanation"]
    assert build_alerts(gap_only, platform[:0])[0]["score"] == 25

    # repeated event types count once
    rep = [_ev("ais_gap", 8, minutes=0, detail=GAP), _ev("ais_gap", 8, minutes=100, detail=GAP)]
    assert build_alerts(rep, [])[0]["score"] == 25
    # a vessel's events far apart in time are separate alerts
    apart = [_ev("ais_gap", 8, minutes=0, detail=GAP), _ev("ais_gap", 8, minutes=24 * 60, detail=GAP)]
    assert len(build_alerts(apart, [])) == 2


def test_correlated_vessel_and_alert_threshold():
    a = _ev("sar_dark_target", None, 28.40, 43.20, scene="s", target="T1", detail={})
    b = _ev("ais_gap", 8, 28.42, 43.20, detail=GAP)
    alerts = build_alerts([a, b], [])
    assert {x["score"] for x in alerts} == {35, 25}            # a dark target never correlates with a vessel
    c = _ev("ais_gap", 10, 28.43, 43.21, detail=GAP)
    assert {x["score"] for x in build_alerts([a, b, c], [])} == {35, 25 + 10}   # two vessels do
    far = _ev("ais_gap", 9, 28.80, 43.40, detail=GAP)
    assert {x["score"] for x in build_alerts([a, far], [])} == {35, 25}
    shown, below = split_alerts(build_alerts([a, far], []))
    assert [x["score"] for x in shown] == [35] and [x["score"] for x in below] == [25] and ALERT_MIN == 30


def test_dark_target_explained_by_suspect_is_suppressed():
    targets = {"T1": {"lon": 28.40, "lat": 43.20}, "T2": {"lon": 28.45, "lat": 43.25}}
    xref = {"scene_time": "2026-11-24T15:59:44+00:00", "ais_source": "synthetic", "dark_targets": ["T1", "T2"],
            "silent_suspects": [{"target": "T1", "mmsi": 7, "name": "N", "imo": "I", "silent_min": 95,
                                 "distance_from_last_fix_km": 29.2, "distance_from_projected_km": 0.1,
                                 "reachable_km": 38.6}],
            "no_radar_return": [{"mmsi": 8, "length_m": 190.0, "name": "M", "imo": "J", "ais_method": "interp"}],
            "ais_positions": [{"mmsi": 8, "true": [28.5, 43.3]}]}
    cov = {cell_of(28.60, 43.30, 0.05)}                                # a cell that covers neither target
    ev = radar_events(xref, targets, "s", {cell_of(28.45, 43.25, 0.05)}, "SYNTHETIC_AIS", True)
    kinds = {(e["type"], e["target"]) for e in ev}
    assert ("sar_dark_target", "T1") not in kinds and ("sar_dark_target_uncovered", "T1") not in kinds
    assert ("sar_dark_target", "T2") in kinds and ("sar_gap_confirmation", "T1") in kinds
    assert any(e["type"] == "ais_no_radar_return" and e["mmsi"] == 8 for e in ev)
    assert all(e["injected"] and e["data_mode"] == "SYNTHETIC_AIS" for e in ev)
    # outside coverage the same target is the weak variant
    ev2 = radar_events(xref, targets, "s", cov, "REAL", False)
    assert ("sar_dark_target_uncovered", "T2") in {(e["type"], e["target"]) for e in ev2}


def test_position_contradicted_moves_the_target_into_the_vessel_alert():
    targets = {"T15": {"lon": 28.309, "lat": 43.202, "length_m": 230}, "T2": {"lon": 28.45, "lat": 43.25}}
    xref = {"scene_time": "2026-11-11T04:13:22+00:00", "ais_source": "synthetic", "dark_targets": ["T15", "T2"],
            "silent_suspects": [],
            "no_radar_return": [{"mmsi": 777, "length_m": 228.0, "name": "SYNTH TANKER 77", "imo": "9007777",
                                 "ais_method": "interp",
                                 "contradicted_by": {"target": "T15", "distance_km": 13.6, "radar_length_m": 230,
                                                     "declared_length_m": 228.0}}],
            "ais_positions": [{"mmsi": 777, "true": [28.24, 43.09]}]}
    cov = {cell_of(28.45, 43.25, 0.05), cell_of(28.309, 43.202, 0.05)}
    ev = radar_events(xref, targets, "s", cov, "SYNTHETIC_AIS", True)
    kinds = {(e["type"], e["target"]) for e in ev}
    assert ("sar_dark_target", "T15") not in kinds and ("sar_dark_target", "T2") in kinds
    pc = next(e for e in ev if e["type"] == "ais_position_contradicted")
    assert pc["mmsi"] == 777 and pc["target"] == "T15" and (pc["lon"], pc["lat"]) == (28.309, 43.202)
    platform = [{"properties": {"kind": "platform", "name": "GAS PLATFORM"}, "geometry": {"type": "Point", "coordinates": [28.19325, 43.04461]}}]
    a = next(x for x in build_alerts(ev, platform) if x["mmsi"] == 777)
    assert {f["type"]: f["points"] for f in a["factors"]} == {
        "ais_position_contradicted": 30, "ais_no_radar_return": 20, "near_infrastructure": 15}
    assert a["score"] == 65 and a["level"] == "high"
    assert "230 m" in a["explanation"] and "13.6 km" in a["explanation"]


def test_position_contradicted_is_waived_inside_a_jamming_zone_but_never_forms_one():
    from shadowaudit.scoring import apply_interference
    jump = {"implied_kn": 400, "distance_km": 4.0, "between_min": 0.3}
    pc = {"distance_km": 13.7, "radar_length_m": 230, "declared_length_m": 228.0}
    jams = [_ev("position_jump", m, 28.30 + 0.01 * k, 43.20, minutes=k, detail=dict(jump)) for k, m in enumerate((1, 2, 3))]
    con = _ev("ais_position_contradicted", 777, 28.31, 43.20, minutes=1, scene="s", target="T15", detail=dict(pc))
    evs = jams + [con]
    apply_interference(evs)
    assert con["detail"].get("waived_by_zone")
    a = next(x for x in build_alerts(evs, []) if x["mmsi"] == 777)
    assert a["score"] == 0 and a["factors"][0]["waived"]
    alone = [_ev("ais_position_contradicted", m, 28.30 + 0.01 * m, 43.20, scene="s", target=f"T{m}", detail=dict(pc))
             for m in (1, 2, 3)]
    assert apply_interference(alone) == []                   # three spoofers do not make a jamming zone
