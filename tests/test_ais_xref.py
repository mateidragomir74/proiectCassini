from datetime import datetime, timedelta

import numpy as np
from pyproj import Transformer

from shadowaudit.ais.imo import is_valid, synthetic
from shadowaudit.ais.store import Track, Vessel
from shadowaudit.aoi import AREAS
from shadowaudit.xref import KN, azimuth_shift, cross_reference

AREA = AREAS["varna"]
T0 = datetime(2026, 11, 24, 16, 0, 0)
FWD = Transformer.from_crs(4326, AREA.epsg, always_xy=True).transform
INV = Transformer.from_crs(AREA.epsg, 4326, always_xy=True).transform


def test_imo_check_digit():
    assert is_valid("9074729")                  # textbook example from the IMO scheme
    assert not is_valid("9074728")
    assert all(not is_valid(synthetic(n)) for n in range(1, 500))


def test_shift_is_along_track_and_zero_when_still():
    assert azimuth_shift(0, 90, "ascending") == (0.0, 0.0)
    dx, dy = azimuth_shift(10, 77, "ascending")   # moving along the look direction
    flight = np.radians(347)
    along = dx * np.sin(flight) + dy * np.cos(flight)
    across = dx * np.cos(flight) - dy * np.sin(flight)
    assert abs(across) < 1 and abs(along) > 400


def _track(mmsi, x, y, sog, cog, t_from, t_to, length=150.0, every_s=30):
    ts, lons, lats = [], [], []
    v = np.array([np.sin(np.radians(cog)), np.cos(np.radians(cog))]) * sog * KN
    t = t_from
    while t <= t_to:
        dt = (t - T0).total_seconds()
        lo, la = INV(x + v[0] * dt, y + v[1] * dt)
        ts.append(np.datetime64(t, "s")); lons.append(lo); lats.append(la)
        t += timedelta(seconds=every_s)
    n = len(ts)
    return Track(Vessel(mmsi, length_m=length), np.array(ts), np.array(lats), np.array(lons),
                 np.full(n, sog), np.full(n, cog))


def _target(tid, x, y):
    lo, la = INV(x, y)
    return {"id": tid, "lon": lo, "lat": la}


def test_match_dark_silent_and_no_return():
    cx, cy = FWD(28.5, 43.1)
    sx, sy = azimuth_shift(12, 77, "ascending")
    tracks = {
        1: _track(1, cx, cy, 12, 77, T0 - timedelta(hours=1), T0 + timedelta(minutes=30)),  # seen, shifted
        2: _track(2, cx + 20e3, cy, 10, 0, T0 - timedelta(hours=3), T0 - timedelta(minutes=60)),  # went silent
        3: _track(3, cx, cy - 15e3, 11, 90, T0 - timedelta(hours=1), T0 + timedelta(minutes=30)),  # nothing on radar
    }
    dr_y = cy                     # tracks are anchored at T0: vessel 2 would be here had it kept going
    targets = [_target("A", cx + sx, cy + sy), _target("B", cx + 20e3, dr_y), _target("C", cx - 25e3, cy + 5e3)]
    res = cross_reference(targets, tracks, T0, "ascending", AREA, lambda x, y, m: True)
    assert [(m["target"], m["mmsi"]) for m in res["matched"]] == [("A", 1)]
    assert res["matched"][0]["distance_m"] < 50 < res["matched"][0]["distance_without_shift_m"]
    assert sorted(res["dark_targets"]) == ["B", "C"]
    assert [(s["target"], s["mmsi"]) for s in res["silent_suspects"]] == [("B", 2)]
    assert [n["mmsi"] for n in res["no_radar_return"]] == [3]


def _sized(tid, x, y, length):
    t = _target(tid, x, y)
    t["length_m"] = length
    return t


def test_no_return_contradicted_by_a_same_size_dark_target_nearby():
    cx, cy = FWD(28.5, 43.1)
    tracks = {3: _track(3, cx, cy, 11, 200, T0 - timedelta(hours=1), T0 + timedelta(minutes=30), length=228.0),
              4: _track(4, cx + 40e3, cy, 11, 90, T0 - timedelta(hours=1), T0 + timedelta(minutes=30), length=190.0)}
    targets = [_sized("NEAR", cx + 9e3, cy + 10e3, 230),     # 13.5 km, same size: the likely real ship
               _sized("SMALL", cx - 5e3, cy, 60),             # close but far too small
               _sized("FAR", cx + 40e3, cy + 22e3, 190)]      # same size as vessel 4 but 22 km away
    res = cross_reference(targets, tracks, T0, "ascending", AREA, lambda x, y, m: True)
    nr = {n["mmsi"]: n for n in res["no_radar_return"]}
    c = nr[3]["contradicted_by"]
    assert c["target"] == "NEAR" and c["radar_length_m"] == 230 and 13.0 <= c["distance_km"] <= 14.0
    assert "contradicted_by" not in nr[4]                     # nothing within 20 km
    assert res["position_contradictions"] == [{"mmsi": 3, **c}]


def test_contradiction_never_claims_a_target_of_a_silent_suspect_or_twice():
    cx, cy = FWD(28.5, 43.1)
    tracks = {3: _track(3, cx, cy, 11, 90, T0 - timedelta(hours=1), T0 + timedelta(minutes=30), length=200.0),
              5: _track(5, cx, cy - 2e3, 11, 90, T0 - timedelta(hours=1), T0 + timedelta(minutes=30), length=200.0),
              2: _track(2, cx + 8e3, cy - 3e3, 10, 0, T0 - timedelta(hours=3), T0 - timedelta(minutes=60))}
    targets = [_sized("B", cx + 8e3, cy, 200)]               # 8 km away: the silent vessel 2 explains it
    res = cross_reference(targets, tracks, T0, "ascending", AREA, lambda x, y, m: True)
    assert [s["target"] for s in res["silent_suspects"]] == ["B"]
    assert res["position_contradictions"] == []
    targets = [_sized("B", cx + 30e3, cy + 30e3, 60), _sized("C", cx + 6e3, cy - 1e3, 205)]
    res = cross_reference(targets, {k: tracks[k] for k in (3, 5)}, T0, "ascending", AREA, lambda x, y, m: True)
    assert len(res["position_contradictions"]) == 1          # one target, one vessel
