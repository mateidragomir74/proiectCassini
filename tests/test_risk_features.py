"""No-future rule, region filter, identity history and AIS days (synthetic only)."""
import random
from datetime import date, timedelta

import pytest

from shadowaudit.risk import features as F
from test_risk_synth import IN_SEA, OUTSIDE, dt, ev, ident, random_events, synth_imo

CUT = dt(2025, 6, 1)
IMO = synth_imo(1)


def full_ais():
    return [ident("a", IMO, CUT - timedelta(days=400))]


def test_straddling_event_dropped_whole():
    evs = [ev("in", "gap", CUT - timedelta(days=3), CUT - timedelta(days=2)),
           ev("straddle", "gap", CUT - timedelta(hours=5), CUT + timedelta(hours=5)),
           ev("old_straddle", "gap", CUT - timedelta(days=181), CUT - timedelta(days=179))]
    w = F.window_events(evs, CUT, 180)
    assert [e.id for e in w] == ["in"]
    fr = F.build(w, full_ais(), CUT)
    assert fr.event_ids == ["in"] and fr.raw["n_gaps"] == 1


def test_event_ending_exactly_at_cutoff_is_kept():
    e = ev("edge", "loitering", CUT - timedelta(hours=3), CUT)
    assert [x.id for x in F.window_events([e], CUT)] == ["edge"]


def test_future_event_raises_unless_prefiltered():
    evs = [ev("ok", "gap", CUT - timedelta(days=3), CUT - timedelta(days=2)),
           ev("future", "gap", CUT + timedelta(days=1), CUT + timedelta(days=2))]
    with pytest.raises(F.FutureDataError):
        F.build(evs, full_ais(), CUT)
    fr = F.build(F.window_events(evs, CUT), full_ais(), CUT)
    assert fr.event_ids == ["ok"]


def test_windowed_for_other_date_rejected():
    w = F.window_events([], CUT + timedelta(days=10), 180)
    with pytest.raises(F.FutureDataError):
        F.build(w, full_ais(), CUT)
    with pytest.raises(F.FutureDataError):
        F.build(F.window_events([], CUT, 90), full_ais(), CUT, window_days=180)


def test_every_used_event_is_inside_window_before_cutoff():
    rng = random.Random(3)
    cutoff = date(2025, 6, 1)
    evs = random_events(rng, 1, cutoff + timedelta(days=60), gap_rate=4, ru_share=0.5,
                        days_back=500)  # many events after the cutoff too
    by_id = {e.id: e for e in evs}
    for weeks in (0, 1, 4, 13):
        asof = F.as_instant(cutoff) - timedelta(weeks=weeks)
        fr = F.build(F.window_events(evs, asof, 180), full_ais(), asof)
        assert fr.event_ids, "test needs some used events"
        n_region = 0
        for i in fr.event_ids:  # worldwide features use events outside the box too
            e = by_id[i]
            assert e.end <= asof and e.start >= asof - timedelta(days=180)
            n_region += F.in_region(e)
        assert n_region == fr.n_events_in_region


def test_region_filter():
    evs = [ev("sea", "gap", CUT - timedelta(days=5), CUT - timedelta(days=4), pos=IN_SEA),
           ev("med", "gap", CUT - timedelta(days=5), CUT - timedelta(days=4), pos=OUTSIDE),
           ev("nopos", "gap", CUT - timedelta(days=5), CUT - timedelta(days=4), pos=None),
           ev("azov", "loitering", CUT - timedelta(days=9), CUT - timedelta(days=8),
              pos=(46.5, 36.5))]
    fr = F.build(F.window_events(evs, CUT), full_ais(), CUT)
    assert sorted(fr.event_ids) == ["azov", "med", "nopos", "sea"]  # every event used
    assert fr.raw["n_gaps"] == 1 and fr.n_events_in_region == 2  # in-region features: box only
    assert fr.raw["n_gaps_world"] == 3 and fr.raw["n_loitering_world"] == 1


def test_worldwide_features_same_window_and_no_future():
    evs = [ev("g-med", "gap", CUT - timedelta(days=20), CUT - timedelta(days=19), pos=OUTSIDE,
              duration=30.0),
           ev("g-old", "gap", CUT - timedelta(days=200), CUT - timedelta(days=199), pos=OUTSIDE),
           ev("g-straddle", "gap", CUT - timedelta(hours=10), CUT + timedelta(hours=10),
              pos=OUTSIDE),
           ev("l-med", "loitering", CUT - timedelta(days=30), CUT - timedelta(days=29),
              pos=OUTSIDE, duration=6.0),
           ev("p-ru", "port_visit", CUT - timedelta(days=40), CUT - timedelta(days=39),
              pos=OUTSIDE, port_flag="RUS"),
           ev("p-sea", "port_visit", CUT - timedelta(days=50), CUT - timedelta(days=49),
              pos=IN_SEA, port_flag="RUS"),
           ev("p-tr", "port_visit", CUT - timedelta(days=60), CUT - timedelta(days=59),
              pos=OUTSIDE, port_flag="TUR")]
    fr = F.build(F.window_events(evs, CUT), full_ais(), CUT)
    r = fr.raw
    assert (r["n_gaps"], r["n_gaps_world"], r["gap_hours_world"]) == (0, 1, 30.0)
    assert (r["n_loitering_world"], r["loitering_hours_world"]) == (1, 6.0)
    assert (r["n_port_visits_world"], r["n_port_visits_ru_world"]) == (3, 2)
    assert (r["n_port_visits"], r["n_port_visits_ru"]) == (1, 1)
    assert fr.inputs["gaps_world_per30"] == pytest.approx(1 * 30 / 180)
    assert fr.inputs["port_visits_ru_world_per30"] == pytest.approx(2 * 30 / 180)
    assert set(fr.event_ids) == {"g-med", "l-med", "p-ru", "p-sea", "p-tr"}
    assert "g-old" not in fr.event_ids and "g-straddle" not in fr.event_ids
    assert fr.event_days == 10  # 5 one-day events over two days each
    assert set(F.MODEL_FEATURES) >= {"gaps_world_per30", "gap_hours_world_per30",
                                     "loitering_world_per30", "loitering_hours_world_per30",
                                     "port_visits_ru_world_per30"}
    assert "encounters_per30" not in F.MODEL_FEATURES


def test_identity_history_only_up_to_cutoff():
    ids = [ident("a", IMO, CUT - timedelta(days=300), CUT - timedelta(days=100), flag="SYA",
                 name="SYNTH A"),
           ident("b", IMO, CUT - timedelta(days=100), None, flag="SYB", name="SYNTH B"),
           ident("c", IMO, CUT + timedelta(days=5), None, flag="SYC", name="SYNTH C")]
    fr = F.build([], ids, CUT)
    assert (fr.raw["n_identities"], fr.raw["n_flags"], fr.raw["n_names"]) == (2, 2, 2)
    assert fr.ais_days == pytest.approx(180.0)  # union of a and b, clipped to the window


def test_ais_days_union_and_clip():
    ids = [ident("a", IMO, CUT - timedelta(days=50), CUT - timedelta(days=20)),
           ident("b", IMO, CUT - timedelta(days=40), CUT - timedelta(days=10)),  # overlaps a
           ident("c", IMO, CUT - timedelta(days=5), CUT + timedelta(days=50))]  # clipped
    assert F.ais_days(ids, CUT, 180) == pytest.approx(45.0)


def test_rates_per_30_ais_days_and_ru_share():
    ids = [ident("a", IMO, CUT - timedelta(days=60))]
    evs = [ev(f"g{i}", "gap", CUT - timedelta(days=10 + i), CUT - timedelta(days=10 + i) +
              timedelta(hours=10), intentional=(i == 0)) for i in range(4)]
    evs += [ev("p1", "port_visit", CUT - timedelta(days=30), CUT - timedelta(days=29),
               port_flag="RUS"),
            ev("p2", "port_visit", CUT - timedelta(days=40), CUT - timedelta(days=39),
               port_flag="BGR")]
    fr = F.build(F.window_events(evs, CUT), ids, CUT)
    assert fr.ais_days == pytest.approx(60.0)
    assert fr.inputs["gaps_per30"] == pytest.approx(2.0)
    assert fr.raw["gap_hours"] == pytest.approx(40.0) and fr.raw["n_gaps_intentional"] == 1
    assert fr.raw["share_port_visits_ru"] == pytest.approx(0.5)
    assert fr.radar_passes == 0


def test_insufficient_ais_days_status():
    ids = [ident("a", IMO, CUT - timedelta(days=12))]
    fr = F.build([], ids, CUT, min_ais_days=30)
    assert fr.status == F.STATUS_INSUFFICIENT
