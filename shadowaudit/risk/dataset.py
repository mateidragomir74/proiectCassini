"""Build and load the training dataset: sanctioned vessels (positives) and never-listed
comparison vessels (controls), with their GFW identities and events stored once per vessel.

Tested offline with a fake client; smoke-run on real GFW data for one package on 2026-11-28.

Per vessel we store events for the longest range any evaluation needs:
``cutoff - lookback_weeks - window_days ... cutoff``. Rolling early-warning features are then
recomputed offline with no extra API calls. HARD RULE: nothing after the cutoff is requested
(the request ends on the cutoff date, periods for control discovery end the day before) or
stored (``keep_window`` drops events that end after the cutoff instant, because GFW returns
every event that overlaps the requested range).

Cutoff: positives use the ``oj_date`` (publication date, the earlier public date) of the act that
first listed them, at 00:00 UTC. Controls use the cutoff of the package cohort they are assigned
to; each control is assigned to exactly one cohort.

Cost: events are fetched for many vessels per call (one call per event dataset per chunk of 20
GFW ids), grouped by exact cutoff date. Each vessel is written to ``vessels/<role>_<imo>.json``
as soon as its chunk is fetched, so a rerun skips finished vessels; every response is also in
the client's disk cache.

Client interface (``gfw.GFW``):
  search_imo(imo) -> list[Identity]
  events(vessel_ids, start, end, kinds) -> list[Event]
  presence_report(geometry, start, end) -> list[PresenceRow]   POST /v3/4wings/report
  requests_made: int
"""
from __future__ import annotations

import csv
import json
import random
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Iterable, Sequence

from ..ais import imo as imo_mod
from . import features as F
from .gfw import REPO_ROOT, VESSELS_PER_CALL, Event, Identity, vessel_type

DEFAULT_CSV = REPO_ROOT / "data" / "sanctions" / "eu_vessels.csv"
DEFAULT_DATASET_DIR = REPO_ROOT / "data" / "gfw" / "dataset"
MANIFEST = "manifest.json"
DEFAULT_CONTROLS_PER_POSITIVE = 3  # provisional (time-limited); per IN-REGION positive
DEFAULT_LOOKBACK_WEEKS = 26  # longest early-warning offset
DEFAULT_MAX_REQUESTS = 20_000  # GFW daily limit is 50,000
DEFAULT_SEED = 0
# Encounters are not fetched: 0 encounters for the listed vessels sampled on 2026-11-28
# (research/10-scor-ai.md).
DEFAULT_KINDS = ("gap", "loitering", "port_visit")
DEFAULT_TYPE_COVERAGE = 0.90  # allowed types = most common types covering >= 90 % of listed
DEFAULT_PERIODS = 4  # control discovery: 4 short periods spread over the cohort window
DEFAULT_PERIOD_DAYS = 7
PROGRESS_EVERY = 50


class DatasetMissing(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass


class ClientInterfaceMissing(RuntimeError):
    pass


# ---------------------------------------------------------------- sanctions list

def norm_imo(value: str | int | None) -> str:
    s = str(value or "").upper().replace("IMO", "").strip()
    return "".join(ch for ch in s if ch.isdigit())


@dataclass
class Listing:
    imo: str
    name: str
    first_package: str
    cutoff: date  # min oj_date over every row of this IMO
    listed_on: date | None
    packages: list = field(default_factory=list)
    delisted_on: date | None = None


def _d(s: str | None) -> date | None:
    s = (s or "").strip()
    return date.fromisoformat(s[:10]) if s else None


def read_rows(path: Path | str) -> list[dict]:
    path = Path(path)
    if not path.is_file():
        raise DatasetMissing(f"sanctions list not found: {path}")
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def listed_imos(rows: Iterable[dict]) -> set[str]:
    """Every IMO that appears anywhere in the list: any package, later ones, delisted ones."""
    return {norm_imo(r.get("imo")) for r in rows if norm_imo(r.get("imo"))}


def listings(rows: Iterable[dict]) -> dict[str, Listing]:
    out: dict[str, Listing] = {}
    for r in rows:
        k = norm_imo(r.get("imo"))
        oj = _d(r.get("oj_date")) or _d(r.get("listed_on"))
        if not k or oj is None:
            continue
        pkg = (r.get("package") or "").strip()
        cur = out.get(k)
        if cur is None:
            out[k] = Listing(imo=k, name=(r.get("name") or "").strip(), first_package=pkg,
                             cutoff=oj, listed_on=_d(r.get("listed_on")), packages=[pkg],
                             delisted_on=_d(r.get("delisted_on")))
            continue
        cur.packages.append(pkg)
        if oj < cur.cutoff:
            cur.cutoff, cur.first_package = oj, pkg
            cur.listed_on = _d(r.get("listed_on"))
        if _d(r.get("delisted_on")):
            cur.delisted_on = _d(r.get("delisted_on"))
    return out


def cohorts(lst: dict[str, Listing]) -> dict[str, date]:
    """Package -> cohort cutoff (earliest first-listing oj_date among vessels of that package)."""
    out: dict[str, date] = {}
    for L in lst.values():
        c = out.get(L.first_package)
        out[L.first_package] = L.cutoff if c is None else min(c, L.cutoff)
    return out


# ---------------------------------------------------------------- records

def identity_to_dict(i: Identity) -> dict:
    return {"vessel_id": i.vessel_id, "ssvid": i.ssvid, "shipname": i.shipname, "flag": i.flag,
            "imo": i.imo, "shiptype": i.shiptype,
            "shiptypes": [list(t) for t in i.shiptypes],
            "first_seen": i.first_seen.isoformat() if i.first_seen else None,
            "last_seen": i.last_seen.isoformat() if i.last_seen else None}


def identity_from_dict(d: dict) -> Identity:
    p = lambda v: datetime.fromisoformat(v) if v else None  # noqa: E731
    return Identity(vessel_id=d["vessel_id"], ssvid=d.get("ssvid"), shipname=d.get("shipname"),
                    flag=d.get("flag"), imo=d["imo"], shiptype=d.get("shiptype"),
                    first_seen=p(d.get("first_seen")), last_seen=p(d.get("last_seen")),
                    shiptypes=tuple(tuple(t) for t in d.get("shiptypes") or ()))


def event_to_dict(e: Event) -> dict:
    return {"id": e.id, "kind": e.kind, "start": e.start.isoformat(), "end": e.end.isoformat(),
            "lat": e.lat, "lon": e.lon, "vessel_id": e.vessel_id,
            "distance_from_shore_km": e.distance_from_shore_km, "duration_h": e.duration_h,
            "detail": e.detail}


def event_from_dict(d: dict) -> Event:
    return Event(id=d["id"], kind=d["kind"], start=datetime.fromisoformat(d["start"]),
                 end=datetime.fromisoformat(d["end"]), lat=d.get("lat"), lon=d.get("lon"),
                 vessel_id=d.get("vessel_id"),
                 distance_from_shore_km=d.get("distance_from_shore_km"),
                 duration_h=d.get("duration_h"), detail=d.get("detail") or {})


@dataclass
class VesselRecord:
    imo: str
    name: str
    role: str  # positive | control
    cohort: str  # package
    cutoff: date
    status: str = F.STATUS_OK  # ok | not_found
    identities: list = field(default_factory=list)  # Identity
    events: list = field(default_factory=list)  # Event
    fetch_start: date | None = None
    fetch_end: date | None = None
    synthetic: bool = False
    kinds: list = field(default_factory=list)  # event datasets fetched

    @property
    def label(self) -> int:
        return 1 if self.role == "positive" else 0

    @property
    def cutoff_instant(self) -> datetime:
        return F.as_instant(self.cutoff)

    def to_dict(self) -> dict:
        return {"imo": self.imo, "name": self.name, "role": self.role, "cohort": self.cohort,
                "cutoff": self.cutoff.isoformat(), "status": self.status,
                "fetch_start": self.fetch_start.isoformat() if self.fetch_start else None,
                "fetch_end": self.fetch_end.isoformat() if self.fetch_end else None,
                "synthetic": self.synthetic, "kinds": list(self.kinds),
                "identities": [identity_to_dict(i) for i in self.identities],
                "events": [event_to_dict(e) for e in self.events]}

    @classmethod
    def from_dict(cls, d: dict) -> "VesselRecord":
        return cls(imo=d["imo"], name=d.get("name", ""), role=d["role"], cohort=d["cohort"],
                   cutoff=date.fromisoformat(d["cutoff"]), status=d.get("status", F.STATUS_OK),
                   identities=[identity_from_dict(i) for i in d.get("identities", [])],
                   events=[event_from_dict(e) for e in d.get("events", [])],
                   fetch_start=_d(d.get("fetch_start")), fetch_end=_d(d.get("fetch_end")),
                   synthetic=bool(d.get("synthetic")), kinds=list(d.get("kinds") or []))


def featurize(rec: VesselRecord, asof: date | datetime | None = None,
              window_days: int = F.DEFAULT_WINDOW_DAYS,
              min_ais_days: float = F.DEFAULT_MIN_AIS_DAYS) -> F.FeatureResult:
    """Features of a stored vessel at ``asof`` (default: its cutoff), no-future rule applied."""
    t = rec.cutoff_instant if asof is None else F.as_instant(asof)
    win = F.window_events(rec.events, t, window_days)
    return F.build(win, rec.identities, t, window_days, min_ais_days)


def save_records(out_dir: Path | str, records: Iterable[VesselRecord], manifest: dict) -> Path:
    """Write the records and a manifest listing exactly these files; files left over from an
    earlier build are not listed and so never loaded."""
    out = Path(out_dir)
    (out / "vessels").mkdir(parents=True, exist_ok=True)
    files = []
    for r in records:
        name = f"{r.role}_{r.imo}.json"
        (out / "vessels" / name).write_text(json.dumps(r.to_dict()), encoding="utf-8")
        files.append(name)
    manifest = {**manifest, "files": files}
    (out / MANIFEST).write_text(json.dumps(manifest, indent=1, default=str), encoding="utf-8")
    return out


def load_dataset(dataset_dir: Path | str) -> tuple[dict, list[VesselRecord]]:
    d = Path(dataset_dir)
    m = d / MANIFEST
    if not m.is_file():
        raise DatasetMissing(f"no dataset at {d} (missing {MANIFEST})")
    manifest = json.loads(m.read_text(encoding="utf-8"))
    if "files" not in manifest:
        raise DatasetMissing(f"{m} lists no vessel files; rebuild the dataset")
    recs = [VesselRecord.from_dict(json.loads((d / "vessels" / f).read_text(encoding="utf-8")))
            for f in manifest["files"]]
    return manifest, recs


# ---------------------------------------------------------------- GFW access

def region_geometry(bbox: Sequence[float] = F.REGION_BBOX) -> dict:
    x0, y0, x1, y1 = bbox
    return {"type": "Polygon",
            "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}


def _need(client, name: str):
    fn = getattr(client, name, None)
    if fn is None:
        raise ClientInterfaceMissing(
            f"the GFW client has no {name}(); gfw.py needs it before dataset.build can find "
            "comparison vessels (see the dataset.py module docstring)")
    return fn


def _budget(client, max_requests: int, what: str) -> None:
    if client.requests_made >= max_requests:
        raise BudgetExceeded(
            f"stopped before {what}: {client.requests_made} GFW requests used, budget "
            f"--max-requests {max_requests}. Re-run the same command: finished vessels are kept "
            "and cached responses cost nothing.")


def fetch_range(cutoff: date, window_days: int, lookback_weeks: int) -> tuple[date, date]:
    return cutoff - timedelta(weeks=lookback_weeks, days=window_days), cutoff


def type_ok(identities: Sequence[Identity], allowed: set | None, year: int | None = None) -> bool:
    """The vessel's GFW type (``gfw.vessel_type`` for ``year``; latest type without a year) is in
    ``allowed`` (case-insensitive). ``allowed=None`` lets everything through."""
    if allowed is None:
        return True
    if year is None:
        return any((i.shiptype or "").lower() in allowed for i in identities)
    return (vessel_type(identities, year) or "").lower() in allowed


def measure_types(found: dict[str, tuple[list, date]], coverage: float) -> tuple[dict, list]:
    """GFW type of each resolved listed vessel in its cutoff year -> counts, and the smallest set
    of most common types that covers >= ``coverage`` of them (vessels without a type count in
    the total but are never an allowed type)."""
    counts: dict[str, int] = {}
    for ids, cut in found.values():
        t = vessel_type(ids, cut.year) or "NONE"
        counts[t] = counts.get(t, 0) + 1
    total = sum(counts.values())
    allowed, cum = [], 0
    for t, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if total and cum / total >= coverage:
            break
        if t == "NONE":
            continue
        allowed.append(t)
        cum += n
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))), allowed


def discovery_periods(cutoff: date, window_days: int, n: int,
                      period_days: int) -> list[tuple[date, date]]:
    """``n`` short periods spread evenly over [cutoff - window, cutoff - 1 day]. Every period
    ends at least one day before the cutoff (GFW does not say whether the end is inclusive)."""
    lo = cutoff - timedelta(days=window_days)
    hi = cutoff - timedelta(days=1)
    step = ((hi - lo).days + 1) / max(n, 1)
    out = []
    for i in range(n):
        a = lo + timedelta(days=int(i * step))
        out.append((a, min(a + timedelta(days=period_days), hi)))
    return out


def keep_window(events: Iterable[Event], start: date, cutoff: date) -> list[Event]:
    """Hard rule before anything is stored: GFW returns every event that OVERLAPS the requested
    range (a 2012-2025 port visit comes back for a March 2024 query), so events that end after
    the cutoff instant or start before the fetch start are dropped here."""
    lo, hi = F.as_instant(start), F.as_instant(cutoff)
    return [e for e in events if e.end <= hi and e.start >= lo]


def _chunks(recs: list[VesselRecord], max_ids: int) -> list[list[VesselRecord]]:
    """Groups of vessels with at most ``max_ids`` GFW ids together (a vessel is never split)."""
    out, cur, n = [], [], 0
    for r in recs:
        k = len(r.identities)
        if cur and n + k > max_ids:
            out.append(cur)
            cur, n = [], 0
        cur.append(r)
        n += k
    if cur:
        out.append(cur)
    return out


def _vessel_file(out: Path, rec: VesselRecord) -> Path:
    return out / "vessels" / f"{rec.role}_{rec.imo}.json"


def _write(out: Path, rec: VesselRecord) -> None:
    p = _vessel_file(out, rec)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec.to_dict()), encoding="utf-8")
    tmp.replace(p)


def _done(out: Path, rec: VesselRecord, kinds: Sequence[str]) -> VesselRecord | None:
    """The stored record of this vessel if an earlier run finished it with the same cutoff,
    fetch range and event kinds."""
    p = _vessel_file(out, rec)
    if not p.is_file():
        return None
    try:
        old = VesselRecord.from_dict(json.loads(p.read_text(encoding="utf-8")))
    except (ValueError, KeyError):
        return None
    same = (old.cohort == rec.cohort and old.cutoff == rec.cutoff
            and old.fetch_start == rec.fetch_start and old.fetch_end == rec.fetch_end
            and sorted(old.kinds) == sorted(kinds))
    return old if same else None


def fetch_batch(client, recs: list[VesselRecord], kinds: Sequence[str], out: Path,
                max_requests: int, progress: Callable[[str], None] | None = None,
                counter: list | None = None) -> list[VesselRecord]:
    """Events for vessels that share one cutoff and fetch range: one call per event dataset per
    chunk of <= VESSELS_PER_CALL GFW ids, split back by ``vessel_id``. Finished vessels (same
    file, same parameters) are reused; each chunk is written as soon as it is fetched."""
    if not recs:
        return []
    start, end = recs[0].fetch_start, recs[0].fetch_end
    assert all(r.fetch_start == start and r.fetch_end == end for r in recs)
    assert end == recs[0].cutoff  # nothing after the cutoff is ever requested
    done, todo = [], []
    for r in recs:
        old = _done(out, r, kinds)
        (done if old is not None else todo).append(old if old is not None else r)
    for chunk in _chunks(todo, VESSELS_PER_CALL):
        _budget(client, max_requests, f"events of {chunk[0].role} {chunk[0].imo}")
        owner = {i.vessel_id: r for r in chunk for i in r.identities}
        evs = client.events(list(owner), start, end, kinds)
        per: dict[str, list[Event]] = {r.imo: [] for r in chunk}
        seen: set = set()
        for e in keep_window(evs, start, end):
            r = owner.get(e.vessel_id)
            if r is not None and (r.imo, e.id) not in seen:
                seen.add((r.imo, e.id))
                per[r.imo].append(e)
        for r in chunk:
            r.events = sorted(per[r.imo], key=lambda e: (e.start, e.id))
            r.kinds = list(kinds)
            _write(out, r)
            if counter is not None:
                counter[0] += 1
                if progress and counter[0] % PROGRESS_EVERY == 0:
                    progress(f"  {counter[0]} vessels fetched, {client.requests_made} requests")
    return done + todo


def in_region_at_cutoff(rec: VesselRecord, window_days: int) -> bool:
    return rec.status == F.STATUS_OK and featurize(rec, None, window_days).n_events_in_region > 0


def build(
    client,
    csv_path: Path | str = DEFAULT_CSV,
    out_dir: Path | str = DEFAULT_DATASET_DIR,
    *,
    packages: Iterable[str] | None = None,
    allowed_types: Iterable[str] | None = None,
    type_coverage: float = DEFAULT_TYPE_COVERAGE,
    controls_per_positive: int = DEFAULT_CONTROLS_PER_POSITIVE,
    window_days: int = F.DEFAULT_WINDOW_DAYS,
    lookback_weeks: int = DEFAULT_LOOKBACK_WEEKS,
    max_requests: int = DEFAULT_MAX_REQUESTS,
    seed: int = DEFAULT_SEED,
    imo_ok: Callable[[str], bool] = imo_mod.is_valid,
    kinds: Sequence[str] = DEFAULT_KINDS,
    n_periods: int = DEFAULT_PERIODS,
    period_days: int = DEFAULT_PERIOD_DAYS,
    bbox: Sequence[float] = F.REGION_BBOX,
    progress: Callable[[str], None] | None = None,
) -> dict:
    """Pull positives and controls from GFW and store them under ``out_dir``; returns the
    manifest. ``packages`` limits positives and controls to those cohorts (the type
    measurement still uses every listed vessel). ``imo_ok`` is the IMO validity check; tests
    pass a permissive one for synthetic IMOs, and the manifest then says ``synthetic: true``."""
    t0 = time.time()
    presence = _need(client, "presence_report")  # fail before spending any request
    log = progress or (lambda s: None)
    synthetic = imo_ok is not imo_mod.is_valid
    out = Path(out_dir)
    rows = read_rows(csv_path)
    every_listed = listed_imos(rows)
    lst = listings(rows)
    coh = cohorts(lst)
    selected = set(coh) if packages is None else {p for p in packages}
    unknown = selected - set(coh)
    if unknown:
        raise DatasetMissing(f"unknown package(s) {sorted(unknown)}; known: {sorted(coh)}")
    req0 = client.requests_made

    # 1. resolve listed vessels (search is cached; all of them when the types are measured)
    measure = allowed_types is None
    funnel = {"listed": 0, "valid_imo": 0, "found_in_gfw": 0, "type_allowed": 0,
              "stored": 0, "in_region": 0}
    found: dict[str, tuple[list, date]] = {}
    sel_imos = [k for k in sorted(lst) if lst[k].first_package in selected]
    to_resolve = sorted(lst) if measure else sel_imos
    log(f"resolving {len(to_resolve)} listed IMOs ({len(sel_imos)} in the selected packages)")
    for n, k in enumerate(to_resolve, 1):
        if imo_ok(k):
            _budget(client, max_requests, f"search of listed {k}")
            ids = client.search_imo(k)
            if ids:
                found[k] = (ids, lst[k].cutoff)
        if n % PROGRESS_EVERY == 0:
            log(f"  {n}/{len(to_resolve)} resolved, {client.requests_made} requests")
    if measure:
        type_counts, allowed_list = measure_types(found, type_coverage)
    else:
        type_counts = measure_types(found, type_coverage)[0]
        allowed_list = sorted({t.upper() for t in allowed_types})
    allowed = {t.lower() for t in allowed_list}
    log(f"listed vessel types (cutoff year): {type_counts}; allowed: {allowed_list}")

    # 2. positives of the selected packages, batched per exact cutoff date
    records: list[VesselRecord] = []
    groups: dict[date, list[VesselRecord]] = {}
    for k in sel_imos:
        L = lst[k]
        funnel["listed"] += 1
        if not imo_ok(k):
            continue
        funnel["valid_imo"] += 1
        rec = VesselRecord(imo=k, name=L.name, role="positive", cohort=L.first_package,
                           cutoff=L.cutoff, synthetic=synthetic)
        rec.fetch_start, rec.fetch_end = fetch_range(L.cutoff, window_days, lookback_weeks)
        if k not in found:
            rec.status = F.STATUS_NOT_FOUND
            rec.kinds = list(kinds)
            _write(out, rec)
            records.append(rec)
            continue
        funnel["found_in_gfw"] += 1
        ids = found[k][0]
        if not type_ok(ids, allowed, L.cutoff.year):
            continue
        funnel["type_allowed"] += 1
        rec.identities = ids
        groups.setdefault(L.cutoff, []).append(rec)
    counter = [0]
    for cut in sorted(groups):
        log(f"events of {len(groups[cut])} positives with cutoff {cut}")
        records += fetch_batch(client, groups[cut], kinds, out, max_requests, log, counter)
    pos_in_region: dict[str, int] = {}
    for r in records:
        if r.role == "positive" and r.status == F.STATUS_OK:
            funnel["stored"] += 1
            if in_region_at_cutoff(r, window_days):
                funnel["in_region"] += 1
                pos_in_region[r.cohort] = pos_in_region.get(r.cohort, 0) + 1

    # 3. controls: vessels present in the box in a few short periods of the cohort window
    geom = region_geometry(bbox)
    used: set[str] = set()
    cfun_all: dict[str, dict] = {}
    periods_all: dict[str, list] = {}
    for pkg in sorted(coh, key=lambda p: (coh[p], p)):  # earliest cohort first, deterministic
        if pkg not in selected:
            continue
        cut = coh[pkg]
        cap = controls_per_positive * pos_in_region.get(pkg, 0)
        cf = {"cap": cap, "rows": 0, "with_imo": 0, "valid_imo": 0, "never_listed": 0,
              "not_used_by_earlier_cohort": 0, "type_prefilter": 0, "tried": 0,
              "not_found": 0, "type_mismatch": 0, "stored": 0, "in_region": 0}
        cfun_all[pkg] = cf
        if cap == 0:
            continue
        periods = discovery_periods(cut, window_days, n_periods, period_days)
        periods_all[pkg] = [[a.isoformat(), b.isoformat()] for a, b in periods]
        type_of: dict[str, str] = {}
        for a, b in periods:
            assert b < cut  # nothing at or after the cutoff is requested
            _budget(client, max_requests, f"presence report {a}..{b} for package {pkg}")
            for row in presence(geom, a, b):
                cf["rows"] += 1
                k = norm_imo(row.imo)
                if k:
                    type_of.setdefault(k, (row.vessel_type or "").lower())
        cf["with_imo"] = len(type_of)
        pool = []
        for k in sorted(type_of):
            if not imo_ok(k):
                continue
            cf["valid_imo"] += 1
            if k in every_listed:
                continue
            cf["never_listed"] += 1
            if k in used:
                continue
            cf["not_used_by_earlier_cohort"] += 1
            if type_of[k] not in allowed:
                continue
            cf["type_prefilter"] += 1
            pool.append(k)
        random.Random(f"{seed}:{pkg}").shuffle(pool)
        picked: list[VesselRecord] = []
        for k in pool:
            if len(picked) >= cap:
                break
            cf["tried"] += 1
            _budget(client, max_requests, f"search of control {k}")
            ids = client.search_imo(k)  # full identity history, as for positives
            if not ids:
                cf["not_found"] += 1
                continue
            if not type_ok(ids, allowed, cut.year):
                cf["type_mismatch"] += 1
                continue
            used.add(k)
            name = next((i.shipname for i in ids if i.shipname), "") or ""
            rec = VesselRecord(imo=k, name=name, role="control", cohort=pkg, cutoff=cut,
                               identities=ids, synthetic=synthetic)
            rec.fetch_start, rec.fetch_end = fetch_range(cut, window_days, lookback_weeks)
            picked.append(rec)
        log(f"package {pkg}: {len(pool)} candidate controls, {len(picked)} picked (cap {cap})")
        got = fetch_batch(client, picked, kinds, out, max_requests, log, counter)
        cf["stored"] = len(got)
        cf["in_region"] = sum(1 for r in got if in_region_at_cutoff(r, window_days))
        records += got

    ctl = {r.imo for r in records if r.role == "control"}
    assert not (ctl & every_listed)
    assert len(ctl) == sum(1 for r in records if r.role == "control")  # one cohort each
    for r in records:  # the hard rule, checked once more on what is about to be listed
        assert all(e.end <= r.cutoff_instant for e in r.events), r.imo
    cfun = {k: sum(c[k] for c in cfun_all.values())
            for k in next(iter(cfun_all.values()), {})}
    manifest = {
        "created": datetime.now().isoformat(timespec="seconds"),
        "synthetic": synthetic,
        "csv": str(csv_path),
        "packages": sorted(selected, key=lambda p: (coh[p], p)),
        "funnel_positives": funnel,
        "positives_in_region_per_cohort": pos_in_region,
        "funnel_controls": cfun,
        "funnel_controls_per_cohort": cfun_all,
        "discovery": {"route": "POST /v3/4wings/report public-global-presence, group-by "
                               "VESSEL_ID, Black Sea box", "periods": periods_all},
        "type_counts_listed": type_counts,
        "type_counts_basis": f"{len(found)} resolved listed vessels, GFW type in cutoff year",
        "cohorts": {p: d.isoformat() for p, d in coh.items()},
        "params": {"allowed_types": allowed_list, "type_coverage": type_coverage,
                   "controls_per_positive": controls_per_positive, "window_days": window_days,
                   "lookback_weeks": lookback_weeks, "seed": seed, "kinds": list(kinds),
                   "n_periods": n_periods, "period_days": period_days, "bbox": list(bbox),
                   "max_requests": max_requests},
        "requests_made": client.requests_made - req0,
        "seconds": round(time.time() - t0, 1),
        "attribution": "Powered by Global Fishing Watch",
    }
    save_records(out, records, manifest)
    log(f"done: {len(records)} vessel files, {manifest['requests_made']} requests, "
        f"{manifest['seconds']} s")
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    import argparse
    from .gfw import GFW, GFWError

    ap = argparse.ArgumentParser(description="Pull the risk-score dataset from GFW (needs token).")
    ap.add_argument("--csv", default=str(DEFAULT_CSV))
    ap.add_argument("--out", default=str(DEFAULT_DATASET_DIR))
    ap.add_argument("--packages", default=None,
                    help="comma-separated packages to build (e.g. 14th); default: all")
    ap.add_argument("--allowed-types", default=None,
                    help="comma-separated GFW types; default: measured on all listed vessels "
                         f"(types covering >= {DEFAULT_TYPE_COVERAGE:.0%}".replace("%", "%%") + ")")
    ap.add_argument("--controls-per-positive", type=int, default=DEFAULT_CONTROLS_PER_POSITIVE)
    ap.add_argument("--window", type=int, default=F.DEFAULT_WINDOW_DAYS)
    ap.add_argument("--max-requests", type=int, default=DEFAULT_MAX_REQUESTS)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    a = ap.parse_args(argv)
    types = [t.strip() for t in a.allowed_types.split(",")] if a.allowed_types else None
    pkgs = [p.strip() for p in a.packages.split(",")] if a.packages else None
    try:
        m = build(GFW(), a.csv, a.out, packages=pkgs, allowed_types=types,
                  controls_per_positive=a.controls_per_positive, window_days=a.window,
                  max_requests=a.max_requests, seed=a.seed,
                  progress=lambda s: print(s, flush=True))
    except (DatasetMissing, BudgetExceeded, ClientInterfaceMissing, GFWError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(json.dumps({k: m[k] for k in ("funnel_positives", "funnel_controls",
                                         "type_counts_listed", "requests_made", "seconds")},
                     indent=1))
    print(m["attribution"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
