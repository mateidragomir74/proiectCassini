from shadowaudit.audit import _interference_context, _signals
from shadowaudit.events import make_event
from shadowaudit.interference import find_zones, in_zone
from shadowaudit.scoring import apply_interference, build_alerts


def jump(mmsi, minute=10, lon=28.2, lat=43.2, typ="position_jump"):
    detail = {"implied_kn": 400, "distance_km": 4.0, "between_min": 0.3} if typ == "position_jump" else \
        {"implied_kn": 30.0, "reported_kn": 10.0, "between_min": 20, "distance_km": 5.0}
    return make_event(id=f"{mmsi}:{typ}:{minute}", type=typ, time=f"2026-11-23T03:{minute:02d}:00Z",
                      lon=lon + 0.01 * (mmsi % 5), lat=lat, mmsi=mmsi, name=f"V{mmsi}", detail=detail)


def test_zone_needs_three_distinct_vessels():
    three = [jump(1), jump(2, 12), jump(3, 14)]
    zones = find_zones(three)
    assert len(zones) == 1 and zones[0]["vessels"] == [1, 2, 3] and zones[0]["n_events"] == 3
    assert find_zones(three[:2]) == []
    assert find_zones([jump(1), jump(1, 12), jump(2, 14)]) == []      # two events, two vessels
    far = [jump(1), jump(2, 12), jump(3, 14, lat=44.5)]               # third vessel ~140 km away
    assert find_zones(far) == []
    late = [jump(1), jump(2, 12), jump(3, 14).copy() | {"time": "2026-11-23T05:30:00Z"}]
    assert find_zones(late) == []


def test_in_zone():
    evs = [jump(1), jump(2, 12), jump(3, 14)]
    zones = find_zones(evs)
    assert in_zone(evs[0], zones) is zones[0]
    assert in_zone(jump(9, 11, lat=44.5), zones) is None
    assert in_zone(jump(9, 11).copy() | {"type": "ais_gap"}, zones) is None


def test_waived_event_scores_zero_and_audit_counts():
    evs = [jump(1), jump(2, 12), jump(3, 14, typ="speed_inconsistency"), jump(4, 50, lat=44.9)]
    zones = apply_interference(evs)
    assert len(zones) == 1
    assert [bool(e["detail"].get("waived_by_zone")) for e in evs] == [True, True, True, False]
    assert evs[0]["detail"]["waived_by_zone"] == zones[0]["id"]
    alerts = {a["mmsi"]: a for a in build_alerts(evs)}
    a1, a4 = alerts[1], alerts[4]
    assert a1["score"] == 0 and a1["factors"][0]["points"] == 0 and a1["factors"][0]["waived"]
    assert "waived: 3 vessels showed the same anomaly within" in a1["factors"][0]["why"]
    assert a1["gnss_interference_context"] == {"transited_jamming_zone": True, "false_positive_penalties_waived": 1}
    assert a4["score"] == 20 and a4["gnss_interference_context"]["transited_jamming_zone"] is False
    # audit side: signals carry weight 0 and waived, the report context counts them
    sig = _signals([evs[0], evs[3]], [])
    assert (sig[0]["weight"], sig[0]["waived"]) == (0, True) and sig[1]["weight"] == 20 and "waived" not in sig[1]
    assert _interference_context([evs[0], evs[2], evs[3]]) == {"transited_jamming_zone": True,
                                                              "false_positive_penalties_waived": 2}
    assert _interference_context([evs[3]]) == {"transited_jamming_zone": False, "false_positive_penalties_waived": 0}
