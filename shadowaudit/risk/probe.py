"""Go/no-go probe before the full GFW pull (needs the token).

    python -m shadowaudit.risk.probe --n 20

Takes n listed IMOs spread over the packages, resolves each with GFW, fetches events for the
window + 26 weeks before its cutoff, and reports: how many resolve, their GFW shiptype values,
events per kind (total and in the Black Sea box), how many have >=1 in-region event, and how
many requests were used. Writes runs/risk/probe.json.

Run against the real GFW API on 2026-11-28 (runs/risk/probe.json); offline tests use a fake
client. Counts only events inside [cutoff - window - 26 weeks, cutoff].
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Callable, Sequence

from ..ais import imo as imo_mod
from . import dataset as D
from . import features as F
from .gfw import ALL_KINDS, ATTRIBUTION, REPO_ROOT

DEFAULT_OUT = REPO_ROOT / "runs" / "risk" / "probe.json"


def pick_spread(lst: dict[str, D.Listing], n: int,
                imo_ok: Callable[[str], bool] = imo_mod.is_valid) -> list[D.Listing]:
    """Round-robin over packages (ordered by cohort date), IMOs sorted within each package."""
    by_pkg: dict[str, list[D.Listing]] = {}
    for L in sorted(lst.values(), key=lambda L: L.imo):
        if imo_ok(L.imo):
            by_pkg.setdefault(L.first_package, []).append(L)
    order = sorted(by_pkg, key=lambda p: (min(L.cutoff for L in by_pkg[p]), p))
    out: list[D.Listing] = []
    while len(out) < n and any(by_pkg[p] for p in order):
        for p in order:
            if by_pkg[p] and len(out) < n:
                out.append(by_pkg[p].pop(0))
    return out


def probe(client, csv_path: Path | str, n: int = 20, *,
          window_days: int = F.DEFAULT_WINDOW_DAYS,
          lookback_weeks: int = D.DEFAULT_LOOKBACK_WEEKS,
          imo_ok: Callable[[str], bool] = imo_mod.is_valid) -> dict:
    lst = D.listings(D.read_rows(csv_path))
    picked = pick_spread(lst, n, imo_ok)
    start_req = client.requests_made
    shiptypes: Counter = Counter()
    kinds_total: Counter = Counter()
    kinds_region: Counter = Counter()
    resolved = with_region = 0
    vessels = []
    for L in picked:
        ids = client.search_imo(L.imo)
        row = {"imo": L.imo, "package": L.first_package, "cutoff": L.cutoff.isoformat(),
               "resolved": bool(ids), "n_identities": len(ids)}
        if ids:
            resolved += 1
            types = sorted({i.shiptype or "None" for i in ids})
            shiptypes.update(types)
            start, end = D.fetch_range(L.cutoff, window_days, lookback_weeks)
            evs = D.keep_window(client.events([i.vessel_id for i in ids], start, end, ALL_KINDS),
                                start, end)  # GFW returns overlapping events: drop post-cutoff
            reg = [e for e in evs if F.in_region(e)]
            kinds_total.update(e.kind for e in evs)
            kinds_region.update(e.kind for e in reg)
            with_region += bool(reg)
            row.update(shiptypes=types, n_events=len(evs), n_events_region=len(reg))
        vessels.append(row)
    return {
        "n_requested": n, "n_picked": len(picked),
        "packages": sorted({L.first_package for L in picked}),
        "n_resolved": resolved, "shiptypes": dict(shiptypes),
        "events_per_kind": dict(kinds_total), "events_per_kind_black_sea": dict(kinds_region),
        "n_with_region_event": with_region,
        "requests_used": client.requests_made - start_req,
        "window_days": window_days, "lookback_weeks": lookback_weeks,
        "region_bbox": list(F.REGION_BBOX), "vessels": vessels, "attribution": ATTRIBUTION,
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="GFW go/no-go probe for the risk score.")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--csv", default=str(D.DEFAULT_CSV))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    a = ap.parse_args(argv)
    from .gfw import GFW, GFWError
    try:
        res = probe(GFW(), a.csv, a.n)
    except (D.DatasetMissing, GFWError) as exc:
        print(f"ERROR: {exc}")
        return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "vessels"}, indent=1))
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
