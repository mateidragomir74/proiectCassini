"""Build and load the training dataset: sanctioned vessels (positives) and never-listed
comparison vessels (controls), with their GFW identities and events stored once per vessel.

UNTESTED AGAINST THE REAL GFW API (no token yet): tested only with a fake client.

Per vessel we store events for the longest range any evaluation needs:
``cutoff - lookback_weeks - window_days ... cutoff``. Rolling early-warning features are then
recomputed offline with no extra API calls.

Cutoff: positives use the ``oj_date`` (publication date, the earlier public date) of the act that
first listed them, at 00:00 UTC. Controls use the cutoff of the package cohort they are assigned
to; each control is assigned to exactly one cohort.

Client interface (``gfw.GFW`` has the first two; the last two are NOT in gfw.py yet):
  search_imo(imo) -> list[Identity]
  events(vessel_ids, start, end, kinds) -> list[Event]
  region_events(geometry, start, end, kinds) -> list[Event]   POST /v3/events with geometry
  identities_by_vessel_id(vessel_ids) -> list[Identity]       GET /v3/vessels?ids[...]
  requests_made: int
"""
from __future__ import annotations

import csv
import json
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Iterable, Sequence

from ..ais import imo as imo_mod
from . import features as F
from .gfw import ALL_KINDS, REPO_ROOT, Event, Identity

DEFAULT_CSV = REPO_ROOT / "data" / "sanctions" / "eu_vessels.csv"
DEFAULT_DATASET_DIR = REPO_ROOT / "data" / "gfw" / "dataset"
MANIFEST = "manifest.json"
DEFAULT_CONTROLS_PER_POSITIVE = 10  # provisional
DEFAULT_LOOKBACK_WEEKS = 26  # longest early-warning offset
DEFAULT_MAX_REQUESTS = 20_000  # GFW daily limit is 50,000
DEFAULT_SEED = 0
DISCOVERY_KINDS = ("port_visit",)  # provisional: port visits are the least behaviour-biased way
# to find comparison vessels (discovering them through gaps would make every control a gap-haver)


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
            "first_seen": i.first_seen.isoformat() if i.first_seen else None,
            "last_seen": i.last_seen.isoformat() if i.last_seen else None}


def identity_from_dict(d: dict) -> Identity:
    p = lambda v: datetime.fromisoformat(v) if v else None  # noqa: E731
    return Identity(vessel_id=d["vessel_id"], ssvid=d.get("ssvid"), shipname=d.get("shipname"),
                    flag=d.get("flag"), imo=d["imo"], shiptype=d.get("shiptype"),
                    first_seen=p(d.get("first_seen")), last_seen=p(d.get("last_seen")))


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
                "synthetic": self.synthetic,
                "identities": [identity_to_dict(i) for i in self.identities],
                "events": [event_to_dict(e) for e in self.events]}

    @classmethod
    def from_dict(cls, d: dict) -> "VesselRecord":
        return cls(imo=d["imo"], name=d.get("name", ""), role=d["role"], cohort=d["cohort"],
                   cutoff=date.fromisoformat(d["cutoff"]), status=d.get("status", F.STATUS_OK),
                   identities=[identity_from_dict(i) for i in d.get("identities", [])],
                   events=[event_from_dict(e) for e in d.get("events", [])],
                   fetch_start=_d(d.get("fetch_start")), fetch_end=_d(d.get("fetch_end")),
                   synthetic=bool(d.get("synthetic")))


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
            f"--max-requests {max_requests}. Re-run later: cached responses cost nothing.")


def fetch_range(cutoff: date, window_days: int, lookback_weeks: int) -> tuple[date, date]:
    return cutoff - timedelta(weeks=lookback_weeks, days=window_days), cutoff


def type_ok(identities: Sequence[Identity], allowed: set | None) -> bool:
    if allowed is None:
        return True
    return any((i.shiptype or "").lower() in allowed for i in identities)


def _fetch_vessel(client, rec: VesselRecord, identities: list[Identity], window_days: int,
                  lookback_weeks: int, kinds: Sequence[str]) -> VesselRecord:
    """Identical path for positives and controls: all identity ids -> events."""
    start, end = fetch_range(rec.cutoff, window_days, lookback_weeks)
    rec.identities = identities
    rec.fetch_start, rec.fetch_end = start, end
    rec.events = client.events([i.vessel_id for i in identities], start, end, kinds)
    return rec


def build(
    client,
    csv_path: Path | str = DEFAULT_CSV,
    out_dir: Path | str = DEFAULT_DATASET_DIR,
    *,
    allowed_types: Iterable[str] | None = None,
    controls_per_positive: int = DEFAULT_CONTROLS_PER_POSITIVE,
    window_days: int = F.DEFAULT_WINDOW_DAYS,
    lookback_weeks: int = DEFAULT_LOOKBACK_WEEKS,
    max_requests: int = DEFAULT_MAX_REQUESTS,
    seed: int = DEFAULT_SEED,
    imo_ok: Callable[[str], bool] = imo_mod.is_valid,
    kinds: Sequence[str] = ALL_KINDS,
    discovery_kinds: Sequence[str] = DISCOVERY_KINDS,
    bbox: Sequence[float] = F.REGION_BBOX,
) -> dict:
    """Pull positives and controls from GFW and store them under ``out_dir``. Returns the
    manifest (funnel counts, parameters, cohorts). ``imo_ok`` is the IMO validity check; tests
    pass a permissive one for synthetic IMOs, and the manifest then says ``synthetic: true``."""
    # fail before spending any request if the client cannot find comparison vessels
    region_events = _need(client, "region_events")
    by_vessel_id = _need(client, "identities_by_vessel_id")
    allowed = None if allowed_types is None else {t.lower() for t in allowed_types}
    synthetic = imo_ok is not imo_mod.is_valid
    rows = read_rows(csv_path)
    every_listed = listed_imos(rows)
    lst = listings(rows)
    coh = cohorts(lst)
    funnel = {"listed": len(lst), "valid_imo": 0, "found_in_gfw": 0, "type_allowed": 0}
    cfun = {"candidates": 0, "with_imo": 0, "never_listed": 0, "valid_imo": 0,
            "type_allowed": 0, "assigned": 0}
    records: list[VesselRecord] = []

    for k in sorted(lst):
        L = lst[k]
        if not imo_ok(k):
            continue
        funnel["valid_imo"] += 1
        _budget(client, max_requests, f"positive {k}")
        ids = client.search_imo(k)
        rec = VesselRecord(imo=k, name=L.name, role="positive", cohort=L.first_package,
                           cutoff=L.cutoff, synthetic=synthetic)
        if not ids:
            rec.status = F.STATUS_NOT_FOUND
            records.append(rec)
            continue
        funnel["found_in_gfw"] += 1
        if not type_ok(ids, allowed):
            continue
        funnel["type_allowed"] += 1
        _budget(client, max_requests, f"events of positive {k}")
        records.append(_fetch_vessel(client, rec, ids, window_days, lookback_weeks, kinds))

    rng = random.Random(seed)
    used: set[str] = set()
    n_pos = {}
    for r in records:
        if r.role == "positive" and r.status == F.STATUS_OK:
            n_pos[r.cohort] = n_pos.get(r.cohort, 0) + 1
    for pkg in sorted(coh, key=lambda p: (coh[p], p)):  # earliest cohort first, deterministic
        cap = controls_per_positive * n_pos.get(pkg, 0)
        if cap == 0:
            continue
        cut = coh[pkg]
        _budget(client, max_requests, f"control discovery for package {pkg}")
        evs = region_events(region_geometry(bbox), cut - timedelta(days=window_days), cut,
                            discovery_kinds)
        vids = sorted({e.vessel_id for e in evs if e.vessel_id})
        cfun["candidates"] += len(vids)
        _budget(client, max_requests, f"identities of control candidates for package {pkg}")
        by_imo: dict[str, list[Identity]] = {}
        for i in by_vessel_id(vids):
            if norm_imo(i.imo):
                by_imo.setdefault(norm_imo(i.imo), []).append(i)
        cfun["with_imo"] += len(by_imo)
        pool = []
        for k in sorted(by_imo):
            if k in every_listed:
                continue
            cfun["never_listed"] += 1
            if not imo_ok(k):
                continue
            cfun["valid_imo"] += 1
            if k in used or not type_ok(by_imo[k], allowed):
                continue
            cfun["type_allowed"] += 1
            pool.append(k)
        picked = sorted(rng.sample(pool, min(cap, len(pool))))
        for k in picked:
            used.add(k)
            _budget(client, max_requests, f"control {k}")
            ids = client.search_imo(k)  # full identity history, as for positives
            if not ids:
                continue
            name = next((i.shipname for i in ids if i.shipname), "") or ""
            rec = VesselRecord(imo=k, name=name, role="control", cohort=pkg, cutoff=cut,
                               synthetic=synthetic)
            _budget(client, max_requests, f"events of control {k}")
            records.append(_fetch_vessel(client, rec, ids, window_days, lookback_weeks, kinds))
            cfun["assigned"] += 1

    assert not ({r.imo for r in records if r.role == "control"} & every_listed)
    manifest = {
        "created": datetime.now().isoformat(timespec="seconds"),
        "synthetic": synthetic,
        "csv": str(csv_path),
        "funnel_positives": funnel,
        "funnel_controls": cfun,
        "cohorts": {p: d.isoformat() for p, d in coh.items()},
        "params": {"allowed_types": sorted(allowed) if allowed else None,
                   "controls_per_positive": controls_per_positive, "window_days": window_days,
                   "lookback_weeks": lookback_weeks, "seed": seed, "kinds": list(kinds),
                   "discovery_kinds": list(discovery_kinds), "bbox": list(bbox),
                   "max_requests": max_requests},
        "requests_made": client.requests_made,
        "attribution": "Powered by Global Fishing Watch",
    }
    save_records(out_dir, records, manifest)
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    import argparse
    from .gfw import GFW, GFWError

    ap = argparse.ArgumentParser(description="Pull the risk-score dataset from GFW (needs token).")
    ap.add_argument("--csv", default=str(DEFAULT_CSV))
    ap.add_argument("--out", default=str(DEFAULT_DATASET_DIR))
    ap.add_argument("--allowed-types", default=None,
                    help="comma-separated GFW shiptype values; measure them with probe first")
    ap.add_argument("--controls-per-positive", type=int, default=DEFAULT_CONTROLS_PER_POSITIVE)
    ap.add_argument("--window", type=int, default=F.DEFAULT_WINDOW_DAYS)
    ap.add_argument("--max-requests", type=int, default=DEFAULT_MAX_REQUESTS)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    a = ap.parse_args(argv)
    types = [t.strip() for t in a.allowed_types.split(",")] if a.allowed_types else None
    try:
        m = build(GFW(), a.csv, a.out, allowed_types=types,
                  controls_per_positive=a.controls_per_positive, window_days=a.window,
                  max_requests=a.max_requests, seed=a.seed)
    except (DatasetMissing, BudgetExceeded, ClientInterfaceMissing, GFWError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(json.dumps({k: m[k] for k in ("funnel_positives", "funnel_controls",
                                         "requests_made")}, indent=1))
    print(m["attribution"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
