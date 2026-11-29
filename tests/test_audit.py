import json
from datetime import datetime, timezone

import pytest

from shadowaudit import events as ev
from shadowaudit.audit import build_report, list_vessels
from shadowaudit.ais.imo import synthetic
from shadowaudit.history import load_history, mmsi_for_imo, vessel_presence
from shadowaudit.report_html import render_report_html

NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)
MMSI = 900000999
IMO = synthetic(999)
SCENES = [("S_A", "2026-11-10T04:00:00+00:00"), ("S_B", "2026-11-17T04:00:00+00:00"),
          ("S_C", "2026-11-24T16:00:00+00:00"), ("S_OLD", "2026-05-01T04:00:00+00:00")]


def _w(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj))


def _tree(tmp_path, n_scenes=3, with_events=True):
    for scene, acq in SCENES[:n_scenes] + [SCENES[3]]:
        d = tmp_path / "runs" / "varna" / scene
        _w(d / "targets.geojson", {"type": "FeatureCollection", "properties": {"scene": scene, "acquired": acq,
            "orbit": "ascending", "targets": 2}, "features": [
            {"type": "Feature", "geometry": {"type": "Point", "coordinates": [28.1, 43.2]},
             "properties": {"id": "T001", "lon": 28.1, "lat": 43.2}}]})
    # S_A: seen on radar, S_B: silent, S_C: silent; old scene is outside the window
    x = lambda **k: {"scene_time": "", "ais_source": "synthetic", "matched": [], "silent_suspects": [],
                     "ais_positions": [], **k}
    base = tmp_path / "runs" / "varna"
    _w(base / "S_A" / "xref.json", x(matched=[{"target": "T001", "mmsi": MMSI}], ais_positions=[{"mmsi": MMSI}]))
    if n_scenes > 1:
        _w(base / "S_B" / "xref.json", x(silent_suspects=[{"target": "T001", "mmsi": MMSI}]))
    if n_scenes > 2:
        _w(base / "S_C" / "xref.json", x(silent_suspects=[{"target": "T001", "mmsi": MMSI}]))
    _w(base / "S_OLD" / "xref.json", x(matched=[{"target": "T001", "mmsi": MMSI}], ais_positions=[{"mmsi": MMSI}]))
    ais = tmp_path / "data" / "synthetic_ais" / "varna" / "S_A"
    ais.mkdir(parents=True, exist_ok=True)
    (ais / "vessels.csv").write_text(
        "mmsi,imo,name,ship_type,length_m,synthetic\n"
        f"{MMSI},{IMO},SYNTH TANKER 99,tanker,183,1\n900000001,{synthetic(1)},SYNTH CARGO 01,cargo,150,1\n")
    if with_events:
        e1 = ev.make_event(id="S_B:sar_gap_confirmation:T001", type="sar_gap_confirmation", time="2026-11-17T04:00:00Z",
                           lon=28.1, lat=43.2, mmsi=MMSI, imo=IMO, name="SYNTH TANKER 99", scene="S_B", target="T001",
                           injected=True, data_mode="SYNTHETIC_AIS")
        e2 = ev.make_event(id="S_C:ais_gap:1", type="ais_gap", time="2026-11-24T14:20:00Z", lon=28.3, lat=43.3,
                           mmsi=MMSI, imo=IMO, name="SYNTH TANKER 99", data_mode="SYNTHETIC_AIS")
        e3 = ev.make_event(id="S_OLD:ais_gap:1", type="ais_gap", time="2026-05-01T03:00:00Z", lon=28.3, lat=43.3,
                           mmsi=MMSI, imo=IMO)
        _w(base / "S_B" / "events.json", [e1, e3])
        _w(base / "S_C" / "events.json", [e2, e1])          # e1 repeated: must be deduplicated
        alert = lambda i, sc, last: {"id": i, "subject": f"mmsi:{MMSI}", "layer": "vessel", "mmsi": MMSI, "imo": IMO,
                                     "name": "SYNTH TANKER 99", "first_time": last, "last_time": last, "score": sc,
                                     "level": ev.level_for(sc), "factors": [
                                         {"type": "sar_gap_confirmation", "points": 40, "why": "Went dark and reappeared."}],
                                     "events": [], "data_mode": "SYNTHETIC_AIS"}
        _w(base / "S_B" / "alerts.json", [alert("a1", 40, "2026-11-17T04:00:00Z"), alert("a-old", 95, "2026-05-01T03:00:00Z")])
        _w(base / "S_C" / "alerts.json", [alert("a2", 65, "2026-11-24T16:00:00Z")])
    return tmp_path


def test_history_dedup_and_passes(tmp_path):
    _tree(tmp_path)
    h = load_history("varna", tmp_path)
    ids = [e["id"] for e in h["events"]]
    assert len(ids) == len(set(ids)) == 3
    assert [p["scene"] for p in h["passes"]] == ["S_OLD", "S_A", "S_B", "S_C"]
    assert h["passes"][1]["ais_source"] == "synthetic" and h["passes"][1]["n_targets"] == 2
    assert len(h["alerts"]) == 3


def test_missing_events_files_are_no_events(tmp_path):
    _tree(tmp_path, with_events=False)
    h = load_history("varna", tmp_path)
    assert h["events"] == [] and h["alerts"] == []
    r = build_report("varna", IMO, now=NOW, root=tmp_path)
    assert r["risk_score"] == 0 and r["risk_tier"] == "low" and r["signals"] == []


def test_imo_lookup_and_presence(tmp_path):
    _tree(tmp_path)
    assert mmsi_for_imo("varna", IMO, tmp_path) == MMSI
    assert mmsi_for_imo("varna", "IMO" + IMO, tmp_path) == MMSI
    assert mmsi_for_imo("varna", "1234567", tmp_path) is None
    rows = {r["scene"]: r for r in vessel_presence("varna", MMSI, tmp_path)}
    assert rows["S_A"] == {"scene": "S_A", "acquired": SCENES[0][1], "seen_by_ais": True, "on_radar": True, "silent": False}
    assert rows["S_B"]["silent"] and not rows["S_B"]["seen_by_ais"]
    with pytest.raises(KeyError):
        build_report("varna", "1234567", now=NOW, root=tmp_path)


def test_report_shape_score_and_sorting(tmp_path):
    _tree(tmp_path)
    r = build_report("varna", IMO, days=90, now=NOW, root=tmp_path)
    assert set(r) == {"imo", "name", "mmsi", "audit_window_days", "window", "data_mode", "risk_score", "risk_tier",
                      "coverage", "gnss_interference_context", "signals", "alerts", "passes", "radar_chips",
                     "disclaimer"}
    assert r["name"] == "SYNTH TANKER 99" and r["mmsi"] == MMSI and r["data_mode"] == "DEMO_SCENARIO"
    assert r["risk_score"] == 65 and r["risk_tier"] == "high"             # max alert in window, old 95 excluded
    assert [a["id"] for a in r["alerts"]] == ["a1", "a2"]
    times = [s["timestamp_utc"] for s in r["signals"]]
    assert times == sorted(times) and len(times) == 2                      # old event outside the window
    radar = r["signals"][0]
    assert radar["type"] == "sar_gap_confirmation" and radar["sentinel1_scene_id"] == "S_B"
    assert radar["location"] == [43.2, 28.1] and radar["injected"] and radar["weight"] == 40
    assert radar["explanation"] == "Went dark and reappeared."
    assert "last_position" in r["signals"][1] and "sentinel1_scene_id" not in r["signals"][1]
    assert r["disclaimer"] == ev.DISCLAIMER and r["radar_chips"] == []     # no cache/ in the fixture


def test_coverage_confidence_thresholds(tmp_path):
    _tree(tmp_path, n_scenes=1)
    c = build_report("varna", IMO, now=NOW, root=tmp_path)["coverage"]
    assert c == {"sentinel1_passes_over_track": 1, "seen_on_radar": 1, "ais_silent_at_pass": 0,
                 "coverage_confidence": "LOW"}
    _tree(tmp_path, n_scenes=3)
    c = build_report("varna", IMO, now=NOW, root=tmp_path)["coverage"]
    assert (c["sentinel1_passes_over_track"], c["seen_on_radar"], c["ais_silent_at_pass"]) == (3, 1, 2)
    assert c["coverage_confidence"] == "MEDIUM"
    # a wider window pulls in the old pass: 4 -> still MEDIUM; add fake passes to reach 6
    for i in range(3):
        _w(tmp_path / "runs" / "varna" / f"S_X{i}" / "targets.geojson",
           {"properties": {"scene": f"S_X{i}", "acquired": f"2026-11-2{i}T04:00:00+00:00"}, "features": []})
        _w(tmp_path / "runs" / "varna" / f"S_X{i}" / "xref.json", {"ais_positions": [{"mmsi": MMSI}]})
    assert build_report("varna", IMO, now=NOW, root=tmp_path)["coverage"]["coverage_confidence"] == "HIGH"
    short = build_report("varna", IMO, days=3, now=NOW, root=tmp_path)
    assert short["coverage"]["coverage_confidence"] == "LOW"


def test_list_vessels_sorted(tmp_path):
    _tree(tmp_path)
    _w(tmp_path / "runs" / "varna" / "S_A" / "xref.json",
       {"matched": [{"target": "T001", "mmsi": MMSI}], "ais_positions": [{"mmsi": MMSI}, {"mmsi": 900000001}]})
    out = list_vessels("varna", tmp_path, now=NOW)
    assert [v["imo"] for v in out] == [IMO, synthetic(1)]
    assert out[0]["risk_score"] == 65 and out[0]["n_signals"] == 2 and out[1]["risk_score"] == 0


def test_html_report(tmp_path):
    _tree(tmp_path)
    r = build_report("varna", IMO, now=NOW, root=tmp_path)
    (tmp_path / "runs" / "varna" / "S_B" / "chips").mkdir()
    from PIL import Image
    Image.new("L", (80, 80), 128).save(tmp_path / "runs/varna/S_B/chips/T001.png")
    r["radar_chips"] = [{"scene": "S_B", "target": "T001", "path": "runs/varna/S_B/chips/T001.png"}]
    page = render_report_html(r, root=tmp_path)
    assert "DEMO SCENARIO" in page and "data:image/png;base64," in page and "@media print" in page
    assert "Present in 3 processed Sentinel-1 passes (by AIS, on radar or silent at the pass); on radar in 1; AIS silent at 2" in page
    assert ev.DISCLAIMER in page and "OpenStreetMap" in page and "Planetary Computer" in page


def _waived_report(tmp_path, n_jumps, penalties):
    _tree(tmp_path)
    r = build_report("varna", IMO, now=NOW, root=tmp_path)
    jump = {"type": "position_jump", "injected": False, "timestamp_utc": "2026-11-23T03:04:00Z", "weight": 0,
            "waived": True, "waived_by_zone": "gnss:1", "last_position": [43.2, 28.1], "target": None,
            "explanation": "Position jumped <b>far</b>"}
    r["signals"] = r["signals"] + [dict(jump) for _ in range(n_jumps)]
    r["gnss_interference_context"] = {"transited_jamming_zone": True, "false_positive_penalties_waived": penalties}
    return render_report_html(r, root=tmp_path)


def test_html_waived_count_matches_struck_rows(tmp_path):
    page = _waived_report(tmp_path, 2, 1)
    assert page.count("<tr class='waived'>") == 2
    assert "1 penalty waived (position jump), covering 2 signals struck through below" in page
    assert "penalty(ies)" not in page
    assert "<b>far</b>" not in page and "&lt;b&gt;far&lt;/b&gt;" in page      # still escaped


def test_html_waived_plurals(tmp_path):
    page = _waived_report(tmp_path, 1, 2)
    assert "2 penalties waived (position jump), covering 1 signal struck through below" in page


def test_html_nav_favicon_and_print(tmp_path):
    _tree(tmp_path)
    page = render_report_html(build_report("varna", IMO, now=NOW, root=tmp_path), root=tmp_path)
    assert '<a href="../../">&larr; ShadowAudit</a>' in page and '<a href="../../app.html">Open the map</a>' in page
    assert page.index('class="nav"') < page.index("<h1>")
    assert '<link rel="icon" href="data:image/svg+xml,' in page and "%232fc79f" in page
    assert ".nav{display:none}" in page.split("@media print", 1)[1]
