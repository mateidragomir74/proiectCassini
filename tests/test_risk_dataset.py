"""Sanctions-list loader, dataset builder and probe with a fake GFW client (synthetic only)."""
import json
from datetime import date, timedelta

import pytest

from shadowaudit.risk import dataset as D
from shadowaudit.risk import probe as P
from test_risk_synth import (OUTSIDE, allow_synthetic, dt, ev, ident, synth_imo, write_csv)


class FakeGFW:
    """Stands in for gfw.GFW plus the two methods gfw.py does not have yet."""

    def __init__(self, identities, events, region, by_vid=None):
        self.identities = identities  # imo -> [Identity]
        self.ev = events  # vessel_id -> [Event]
        self.region = region  # [Event] returned by region_events
        self.by_vid = by_vid or {i.vessel_id: i for ids in identities.values() for i in ids}
        self.requests_made = 0
        self.calls = []

    def search_imo(self, imo):
        self.requests_made += 1
        self.calls.append(("search", imo))
        return list(self.identities.get(imo, []))

    def events(self, vessel_ids, start, end, kinds=()):
        self.requests_made += 1
        self.calls.append(("events", tuple(vessel_ids), start, end))
        return [e for v in vessel_ids for e in self.ev.get(v, [])]

    def region_events(self, geometry, start, end, kinds):
        self.requests_made += 1
        self.calls.append(("region", start, end, tuple(kinds)))
        assert geometry["type"] == "Polygon"
        return [e for e in self.region if start <= e.start.date() and e.end.date() <= end]

    def identities_by_vessel_id(self, vids):
        self.requests_made += 1
        return [self.by_vid[v] for v in vids if v in self.by_vid]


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
    events = {f"vid-{A}-1": [ev("a1", "gap", dt(2024, 5, 1), dt(2024, 5, 2))],
              f"vid-{CTRL1}-0": [ev("c1", "port_visit", dt(2024, 5, 3), dt(2024, 5, 4))]}
    # Region listing: the later-package and delisted vessels show up here too, in both windows,
    # and CTRL1 appears in both cohorts' windows.
    region = []
    for imo, when in [(LATER, dt(2024, 4, 1)), (DELISTED, dt(2024, 4, 2)),
                      (CTRL1, dt(2024, 4, 3)), (CTRL1, dt(2024, 12, 1)),
                      (CTRL2, dt(2024, 12, 2)), (CTRL3, dt(2024, 4, 4))]:
        region.append(ev(f"r-{imo}-{when:%m%d}", "port_visit", when, when + timedelta(hours=5),
                         vessel_id=f"vid-{imo}-0"))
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
    assert {r.imo for r in pos} == {A, B, C, LATER, DELISTED}
    assert man["synthetic"] is True and m["funnel_positives"]["listed"] == 5
    assert man["attribution"] == "Powered by Global Fishing Watch"


def test_controls_use_the_same_fetch_path_as_positives(tmp_path):
    client = fake_world()
    build(tmp_path, client)
    _, recs = D.load_dataset(tmp_path / "ds")
    c1 = next(r for r in recs if r.imo == CTRL1)
    assert len(c1.identities) == 3  # full identity history via search_imo, like positives
    assert ("search", CTRL1) in client.calls
    a = next(r for r in recs if r.imo == A)
    assert a.cutoff == date(2024, 6, 24)
    assert a.fetch_end == a.cutoff
    assert a.fetch_start == a.cutoff - timedelta(weeks=26, days=180)
    assert [e.id for e in a.events] == ["a1"]
    assert c1.fetch_end == c1.cutoff == date(2024, 6, 23)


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


def test_build_needs_region_interface(tmp_path):
    class NoRegion(FakeGFW):
        region_events = None

    w = fake_world()
    c = NoRegion(w.identities, w.ev, w.region)
    with pytest.raises(D.ClientInterfaceMissing, match="region_events"):
        build(tmp_path, c)
    assert c.requests_made == 0  # fails before spending any request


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
