"""Sanctions-list loader, dataset builder and probe with a fake GFW client (synthetic only)."""
import json
from datetime import date, timedelta

import pytest

from shadowaudit.risk import dataset as D
from shadowaudit.risk import features as F
from shadowaudit.risk.gfw import Identity, PresenceRow, vessel_type
from shadowaudit.risk import probe as P
from test_risk_synth import (OUTSIDE, allow_synthetic, dt, ev, ident, synth_imo, write_csv)


class FakeGFW:
    """Stands in for gfw.GFW (search_imo, events, presence_report)."""

    def __init__(self, identities, events, region):
        self.identities = identities  # imo -> [Identity]
        self.ev = events  # vessel_id -> [Event]
        self.region = region  # [(imo, seen_from, seen_to)] for presence_report
        self.requests_made = 0
        self.calls = []

    def search_imo(self, imo):
        self.requests_made += 1
        self.calls.append(("search", imo))
        return list(self.identities.get(imo, []))

    def events(self, vessel_ids, start, end, kinds=()):
        self.requests_made += 1
        self.calls.append(("events", tuple(vessel_ids), start, end, tuple(kinds)))
        return [e for v in vessel_ids for e in self.ev.get(v, [])]

    def presence_report(self, geometry, start, end):
        self.requests_made += 1
        self.calls.append(("presence", start, end))
        assert geometry["type"] == "Polygon"
        return [PresenceRow(f"vid-{imo}-0", imo, (self.identities[imo][0].shiptype or "").upper(),
                            None, None, None, 1.0, None, None)
                for imo, a, b in self.region if a <= end and b >= start]


A, B, C, LATER, DELISTED, CTRL1, CTRL2, CTRL3 = (synth_imo(n) for n in range(1, 9))


def rows():
    return [
        {"imo": A, "name": "SYNTH A", "package": "14", "listed_on": "2024-06-25",
         "oj_date": "2024-06-24"},
        {"imo": f"IMO {A}", "name": "SYNTH A", "package": "16", "listed_on": "2025-02-25",
         "oj_date": "2025-02-24"},  # relisted later: cutoff stays the first one
        {"imo": B, "name": "SYNTH B", "package": "14", "listed_on": "2024-06-25",
         "oj_date": "2024-06-23"},
        {"imo": C, "name": "SYNTH C", "package": "16", "listed_on": "2025-02-25",
         "oj_date": "2025-02-24"},
        {"imo": LATER, "name": "SYNTH LATER", "package": "19", "listed_on": "2026-02-24",
         "oj_date": "2026-02-23"},
        {"imo": DELISTED, "name": "SYNTH DEL", "package": "15", "listed_on": "2024-12-16",
         "oj_date": "2024-12-16", "delisted_on": "2025-05-20"},
    ]


def test_listings_cutoff_is_first_oj_date_and_all_rows_count(tmp_path):
    r = D.read_rows(write_csv(tmp_path / "l.csv", rows()))
    lst = D.listings(r)
    assert lst[A].cutoff == date(2024, 6, 24) and lst[A].first_package == "14"
    assert lst[A].packages == ["14", "16"]
    assert {LATER, DELISTED} <= D.listed_imos(r)
    coh = D.cohorts(lst)
    assert coh["14"] == date(2024, 6, 23) and coh["16"] == date(2025, 2, 24)


def test_missing_csv_raises(tmp_path):
    with pytest.raises(D.DatasetMissing):
        D.read_rows(tmp_path / "nope.csv")


def fake_world():
    def ids_for(imo, n, shiptype="other"):
        return [ident(f"vid-{imo}-{j}", imo, dt(2023, 1, 1), None, name=f"SYNTH {imo}",
                      shiptype=shiptype) for j in range(n)]

    identities = {A: ids_for(A, 2), B: ids_for(B, 1), C: ids_for(C, 1),
                  LATER: ids_for(LATER, 1), DELISTED: ids_for(DELISTED, 1),
                  CTRL1: ids_for(CTRL1, 3), CTRL2: ids_for(CTRL2, 1),
                  CTRL3: ids_for(CTRL3, 1, shiptype="fishing")}
    events = {
        f"vid-{A}-1": [ev("a1", "gap", dt(2024, 5, 1), dt(2024, 5, 2), vessel_id=f"vid-{A}-1"),
                       # GFW returns events overlapping the range: these must never be stored
                       ev("a-straddle", "port_visit", dt(2024, 6, 23), dt(2024, 6, 25),
                          vessel_id=f"vid-{A}-1"),
                       ev("a-future", "loitering", dt(2024, 7, 1), dt(2024, 7, 2),
                          vessel_id=f"vid-{A}-1"),
                       ev("a-old", "port_visit", dt(2010, 1, 1), dt(2024, 3, 1),
                          vessel_id=f"vid-{A}-1")],
        f"vid-{C}-0": [ev("c-in", "port_visit", dt(2025, 1, 3), dt(2025, 1, 4),
                          vessel_id=f"vid-{C}-0")],
        f"vid-{CTRL1}-0": [ev("k1", "port_visit", dt(2024, 5, 3), dt(2024, 5, 4),
                              vessel_id=f"vid-{CTRL1}-0"),
                           ev("k1-future", "port_visit", dt(2024, 6, 30), dt(2024, 7, 1),
                              vessel_id=f"vid-{CTRL1}-0")],
    }
    # Presence in the box: (imo, seen from, seen to). The later-package and delisted vessels
    # show up too; CTRL1 is present in both cohorts' windows.
    region = [(LATER, date(2024, 1, 1), date(2024, 6, 1)),
              (DELISTED, date(2024, 1, 1), date(2024, 6, 1)),
              (CTRL1, date(2024, 1, 1), date(2024, 6, 1)),
              (CTRL3, date(2024, 1, 1), date(2024, 6, 1)),
              (CTRL1, date(2024, 9, 1), date(2025, 2, 1)),
              (CTRL2, date(2024, 9, 1), date(2025, 2, 1))]
    return FakeGFW(identities, events, region)


def build(tmp_path, client, **kw):
    csv = write_csv(tmp_path / "l.csv", rows())
    kw.setdefault("allowed_types", ["other"])
    return D.build(client, csv, tmp_path / "ds", imo_ok=allow_synthetic, **kw)


def test_build_controls_never_listed_and_one_cohort(tmp_path):
    client = fake_world()
    m = build(tmp_path, client, controls_per_positive=10)
    man, recs = D.load_dataset(tmp_path / "ds")
    ctl = [r for r in recs if r.role == "control"]
    pos = [r for r in recs if r.role == "positive"]
    assert {r.imo for r in ctl} == {CTRL1, CTRL2}  # CTRL3 is the wrong type
    assert not ({r.imo for r in ctl} & D.listed_imos(D.read_rows(tmp_path / "l.csv")))
    assert len(ctl) == len({r.imo for r in ctl})  # each control in exactly one cohort
    assert next(r for r in ctl if r.imo == CTRL1).cohort == "14"  # earliest cohort wins
    assert next(r for r in ctl if r.imo == CTRL2).cohort == "16"
    assert {r.imo for r in pos} == {A, B, C, LATER, DELISTED}
    assert man["synthetic"] is True and m["funnel_positives"]["listed"] == 5
    assert m["positives_in_region_per_cohort"] == {"14": 1, "16": 1}
    assert man["attribution"] == "Powered by Global Fishing Watch"


def test_control_cap_is_per_in_region_positive(tmp_path):
    client = fake_world()
    m = build(tmp_path, client)  # default 3 per in-region positive
    assert m["params"]["controls_per_positive"] == 3
    cf = m["funnel_controls_per_cohort"]
    assert cf["14"]["cap"] == 3 and cf["16"]["cap"] == 3
    assert cf["19"]["cap"] == 0 and cf["15"]["cap"] == 0  # no in-region positive, no control
    assert cf["14"]["never_listed"] == 2 and cf["14"]["type_prefilter"] == 1  # CTRL1 only
    assert len(m["discovery"]["periods"]["14"]) == D.DEFAULT_PERIODS


def test_nothing_after_the_cutoff_is_requested_or_stored(tmp_path):
    client = fake_world()
    build(tmp_path, client)
    coh = D.cohorts(D.listings(D.read_rows(tmp_path / "l.csv")))
    _, recs = D.load_dataset(tmp_path / "ds")
    cut_of = {r.imo: r.cutoff for r in recs}
    n_ev = 0
    for call in client.calls:
        if call[0] == "events":
            n_ev += 1
            _, vids, start, end, _k = call
            assert end <= min(cut_of[v.split("-")[1]] for v in vids)
        if call[0] == "presence":  # each period inside one cohort window, before its cutoff
            assert any(call[2] < cut and call[1] >= cut - timedelta(days=180)
                       for cut in coh.values())
    assert n_ev
    for r in recs:
        assert all(e.end <= r.cutoff_instant for e in r.events), r.imo
        assert all(e.start >= F.as_instant(r.fetch_start) for e in r.events), r.imo
    a = next(r for r in recs if r.imo == A)
    assert [e.id for e in a.events] == ["a1"]  # straddling, future and too-old events dropped
    k1 = next(r for r in recs if r.imo == CTRL1)
    assert [e.id for e in k1.events] == ["k1"]


def test_events_are_batched_and_split_back(tmp_path):
    client = fake_world()
    build(tmp_path, client)
    ev_calls = [c for c in client.calls if c[0] == "events"]
    # one call per cutoff group (A and B share package 14 but not the cutoff date)
    assert any(len(c[1]) > 1 for c in ev_calls)
    _, recs = D.load_dataset(tmp_path / "ds")
    c1 = next(r for r in recs if r.imo == CTRL1)
    assert len(c1.identities) == 3  # full identity history via search_imo, like positives
    assert ("search", CTRL1) in client.calls
    a = next(r for r in recs if r.imo == A)
    assert a.cutoff == date(2024, 6, 24) and a.fetch_end == a.cutoff
    assert a.fetch_start == a.cutoff - timedelta(weeks=26, days=180)
    assert c1.fetch_end == c1.cutoff == date(2024, 6, 23)
    assert a.kinds == list(D.DEFAULT_KINDS) and "encounter" not in D.DEFAULT_KINDS


def test_rerun_does_not_refetch_finished_vessels(tmp_path):
    build(tmp_path, fake_world())
    again = fake_world()
    m = build(tmp_path, again)
    assert not [c for c in again.calls if c[0] == "events"]
    _, recs = D.load_dataset(tmp_path / "ds")
    assert {r.imo for r in recs if r.role == "control"} == {CTRL1, CTRL2}
    assert m["funnel_positives"]["in_region"] == 2


def test_build_one_package_only(tmp_path):
    m = build(tmp_path, fake_world(), packages=["14"])
    _, recs = D.load_dataset(tmp_path / "ds")
    assert {r.imo for r in recs} == {A, B, CTRL1}
    assert m["packages"] == ["14"] and m["funnel_positives"]["listed"] == 2
    with pytest.raises(D.DatasetMissing, match="unknown package"):
        build(tmp_path, fake_world(), packages=["99"])


def test_allowed_types_measured_on_all_listed(tmp_path):
    client = fake_world()
    client.identities[C] = [ident("vid-c", C, dt(2023, 1, 1), shiptype="fishing")]
    m = build(tmp_path, client, allowed_types=None, packages=["14"])
    assert m["type_counts_listed"] == {"OTHER": 4, "FISHING": 1}  # all 5 listed, not just 14
    # 4/5 = 80 % < 90 %, so FISHING is needed to reach the coverage
    assert m["params"]["allowed_types"] == ["OTHER", "FISHING"]
    m = build(tmp_path / "b", client, allowed_types=None, type_coverage=0.8)
    assert m["params"]["allowed_types"] == ["OTHER"]


def test_type_in_cutoff_year_decides():
    i = Identity("v", None, None, None, synth_imo(1), "INACTIVE", None, None,
                 shiptypes=(("CARGO", 2020, 2024), ("CARGO", 2026, 2026), ("INACTIVE", 2025, 2025)))
    assert i.shiptype_at(2025) == "CARGO" and i.shiptype_at(2022) == "CARGO"
    j = Identity("w", None, None, None, synth_imo(1), None, None, None,
                 shiptypes=(("FISHING", 2012, 2018), ("OTHER_NON_FISHING", 2019, 2026)))
    assert j.shiptype_at(2015) == "FISHING" and j.shiptype_at(2024) == "OTHER_NON_FISHING"
    assert vessel_type([i, j], 2024) == "CARGO"  # tie broken alphabetically
    assert D.type_ok([j], {"other_non_fishing"}, 2024) and not D.type_ok([j], {"fishing"}, 2024)
    old1, old2 = (Identity(v, None, None, None, synth_imo(1), None, None, None,
                           shiptypes=(("CARGO", 2015, 2018),)) for v in ("o1", "o2"))
    now = Identity("n", None, None, None, synth_imo(1), None, None, None,
                   shiptypes=(("OTHER_NON_FISHING", 2023, 2026),))
    assert vessel_type([old1, old2, now], 2024) == "OTHER_NON_FISHING"  # only covering ids vote
    assert vessel_type([old1, old2], 2024) == "CARGO"  # none covers: all vote


def test_build_not_found_and_type_filter(tmp_path):
    client = fake_world()
    del client.identities[B]
    client.identities[C] = [ident("vid-c", C, dt(2023, 1, 1), shiptype="fishing")]
    m = build(tmp_path, client)
    f = m["funnel_positives"]
    assert (f["listed"], f["valid_imo"], f["found_in_gfw"], f["type_allowed"]) == (5, 5, 4, 3)
    _, recs = D.load_dataset(tmp_path / "ds")
    assert next(r for r in recs if r.imo == B).status == "not_found"
    assert C not in {r.imo for r in recs}


def test_build_stops_at_budget(tmp_path):
    with pytest.raises(D.BudgetExceeded, match="max-requests 3"):
        build(tmp_path, fake_world(), max_requests=3)


def test_build_needs_presence_interface(tmp_path):
    class NoPresence(FakeGFW):
        presence_report = None

    w = fake_world()
    c = NoPresence(w.identities, w.ev, w.region)
    with pytest.raises(D.ClientInterfaceMissing, match="presence_report"):
        build(tmp_path, c)
    assert c.requests_made == 0  # fails before spending any request


def test_discovery_periods_stay_before_cutoff():
    cut = date(2024, 6, 23)
    ps = D.discovery_periods(cut, 180, 4, 7)
    assert len(ps) == 4 and ps[0][0] == cut - timedelta(days=180)
    assert all(b < cut and (b - a).days <= 7 for a, b in ps)


def test_stale_vessel_files_are_not_loaded(tmp_path):
    def rec(n):
        return D.VesselRecord(imo=synth_imo(n), name="SYNTH", role="control", cohort="14",
                              cutoff=date(2024, 6, 23), synthetic=True)

    D.save_records(tmp_path / "ds", [rec(1), rec(2)], {"run": 1})
    D.save_records(tmp_path / "ds", [rec(3)], {"run": 2})
    man, recs = D.load_dataset(tmp_path / "ds")
    assert [r.imo for r in recs] == [synth_imo(3)] and man["run"] == 2


def test_record_round_trip():
    r = D.VesselRecord(imo=A, name="SYNTH A", role="positive", cohort="14",
                       cutoff=date(2024, 6, 24),
                       identities=[ident("v", A, dt(2023, 1, 1), dt(2024, 1, 1))],
                       events=[ev("e", "port_visit", dt(2024, 1, 1), dt(2024, 1, 2),
                                  port_flag="RUS")], synthetic=True)
    r2 = D.VesselRecord.from_dict(json.loads(json.dumps(r.to_dict())))
    assert r2.events[0].port_flag == "RUS" and r2.identities[0].last_seen == dt(2024, 1, 1)
    assert r2.events[0].start == r.events[0].start


def test_probe_with_fake_client(tmp_path):
    client = fake_world()
    client.ev[f"vid-{A}-1"].append(ev("a2", "loitering", dt(2024, 5, 5), dt(2024, 5, 6),
                                      pos=OUTSIDE))
    res = P.probe(client, write_csv(tmp_path / "l.csv", rows()), n=3, imo_ok=allow_synthetic)
    assert res["n_picked"] == 3 and len(res["packages"]) == 3  # spread over packages
    assert res["n_resolved"] == 3
    assert res["requests_used"] == client.requests_made
    if any(v["imo"] == A for v in res["vessels"]):
        assert res["events_per_kind"].get("loitering") == 1
        assert "loitering" not in res["events_per_kind_black_sea"]
