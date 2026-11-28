"""Synthetic builders shared by the risk tests (SYNTH names, IMOs failing the check digit).

Nothing here is real: no valid IMO ever gets an event or a score.
"""
import csv
import random
from datetime import date, datetime, timedelta, timezone

from shadowaudit.ais import imo as imo_mod
from shadowaudit.risk import dataset as D
from shadowaudit.risk.gfw import Event, Identity

UTC = timezone.utc
IN_SEA = (43.2, 34.0)  # lat, lon inside the Black Sea box
OUTSIDE = (36.0, 15.0)  # Mediterranean
CSV_FIELDS = ["imo", "name", "other_names", "package", "listed_on", "oj_date", "act", "celex",
              "grounds_point", "delisted_on", "delisted_by", "imo_valid", "source_url"]


def dt(y, m, d, h=0):
    return datetime(y, m, d, h, tzinfo=UTC)


def ev(eid, kind, start, end, pos=IN_SEA, intentional=None, port_flag=None, duration=None,
       vessel_id="synth-v"):
    detail = {}
    if intentional is not None:
        detail["intentionalDisabling"] = intentional
    if port_flag is not None:
        detail["startAnchorage"] = {"flag": port_flag, "name": "SYNTH PORT", "id": "p"}
    lat, lon = pos if pos else (None, None)
    dur = duration if duration is not None else (end - start).total_seconds() / 3600
    return Event(id=eid, kind=kind, start=start, end=end, lat=lat, lon=lon, vessel_id=vessel_id,
                 distance_from_shore_km=None, duration_h=dur, detail=detail)


def ident(vid, imo, first, last=None, flag="SYN", name="SYNTH ONE", shiptype="other"):
    return Identity(vessel_id=vid, ssvid="900000001", shipname=name, flag=flag, imo=imo,
                    shiptype=shiptype, first_seen=first, last_seen=last)


def synth_imo(n):
    s = imo_mod.synthetic(n)
    assert not imo_mod.is_valid(s)
    return s


def allow_synthetic(s):
    """IMO check used in tests: accepts only numbers that FAIL the real check digit."""
    return not imo_mod.is_valid(s)


def random_events(rng, n_vessel, cutoff: date, *, gap_rate, ru_share, loiter_rate=1.0,
                  days_back=362, vessel_id="v"):
    """Events spread over [cutoff - days_back, cutoff], plus one that straddles the cutoff."""
    t1 = datetime(cutoff.year, cutoff.month, cutoff.day, tzinfo=UTC)
    t0 = t1 - timedelta(days=days_back)
    out = []
    months = days_back / 30.0

    def when(hours):
        s = t0 + timedelta(seconds=rng.uniform(0, (t1 - t0).total_seconds() - hours * 3600 - 1))
        return s, s + timedelta(hours=hours)

    def poisson(lam):
        # Knuth; small lambdas only
        L, k, p = pow(2.718281828, -lam), 0, 1.0
        while True:
            p *= rng.random()
            if p <= L:
                return k
            k += 1

    k = 0
    for _ in range(poisson(gap_rate * months)):
        h = rng.uniform(4, 60)
        s, e = when(h)
        out.append(ev(f"{n_vessel}-g{k}", "gap", s, e, intentional=rng.random() < 0.3,
                      vessel_id=vessel_id)); k += 1
    for _ in range(poisson(loiter_rate * months)):
        h = rng.uniform(2, 30)
        s, e = when(h)
        out.append(ev(f"{n_vessel}-l{k}", "loitering", s, e, vessel_id=vessel_id)); k += 1
    for _ in range(poisson(2.0 * months)):
        s, e = when(rng.uniform(6, 48))
        flag = "RUS" if rng.random() < ru_share else "BGR"
        out.append(ev(f"{n_vessel}-p{k}", "port_visit", s, e, port_flag=flag,
                      vessel_id=vessel_id)); k += 1
    for _ in range(poisson(0.2 * months)):
        s, e = when(rng.uniform(1, 6))
        out.append(ev(f"{n_vessel}-e{k}", "encounter", s, e, vessel_id=vessel_id)); k += 1
    if rng.random() < 0.3:  # an occasional event outside the region
        s, e = when(10)
        out.append(ev(f"{n_vessel}-x{k}", "gap", s, e, pos=OUTSIDE, vessel_id=vessel_id)); k += 1
    out.append(ev(f"{n_vessel}-straddle", "gap", t1 - timedelta(hours=20),
                  t1 + timedelta(hours=30), vessel_id=vessel_id))
    return out


def synth_record(n, role, cohort, cutoff: date, rng, *, ais_days_back=400, n_identities=None):
    imo = synth_imo(n)
    t1 = datetime(cutoff.year, cutoff.month, cutoff.day, tzinfo=UTC)
    k = n_identities or rng.choice([1, 1, 1, 2, 2, 3])
    ids = []
    for j in range(k):
        first = t1 - timedelta(days=ais_days_back - j * 30)
        ids.append(ident(f"synth-{n}-{j}", imo, first, None, flag=rng.choice(["SYA", "SYB"]),
                         name=f"SYNTH {n} {j % 2}"))
    pos = role == "positive"
    evs = random_events(rng, n, cutoff, gap_rate=rng.uniform(1.2, 3.5) if pos else rng.uniform(0.3, 2.5),
                        ru_share=0.45 if pos else 0.25, vessel_id=ids[0].vessel_id)
    start, end = D.fetch_range(cutoff, 180, 26)
    evs = [e for e in evs if e.end <= t1]  # stored records obey the hard rule (keep_window)
    return D.VesselRecord(imo=imo, name=f"SYNTH {n}", role=role, cohort=cohort, cutoff=cutoff,
                          identities=ids, events=evs, fetch_start=start, fetch_end=end,
                          synthetic=True)


COHORTS = {"P1": date(2025, 3, 1), "P2": date(2025, 8, 1), "P3": date(2026, 3, 1)}


def synth_dataset(tmp_path, seed=7, n_pos=10, n_ctrl=30, extra=None):
    rng = random.Random(seed)
    recs, n = [], 1
    for pkg, cut in COHORTS.items():
        for _ in range(n_pos):
            recs.append(synth_record(n, "positive", pkg, cut, rng)); n += 1
        for _ in range(n_ctrl):
            recs.append(synth_record(n, "control", pkg, cut, rng)); n += 1
    recs += list(extra or [])
    manifest = {"synthetic": True, "cohorts": {k: v.isoformat() for k, v in COHORTS.items()},
                "funnel_positives": {"listed": 3 * n_pos}, "funnel_controls": {},
                "params": {"synthetic_test": True}}
    out = tmp_path / "dataset"
    D.save_records(out, recs, manifest)
    return out, recs


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in CSV_FIELDS})
    return path


def test_synth_imos_fail_check_digit():
    for n in range(1, 200):
        assert not imo_mod.is_valid(synth_imo(n))
