"""Score one vessel with the fitted risk model.

    python -m shadowaudit.risk.score --imo <IMO> [--asof YYYY-MM-DD]

Prints the score (0-100, percentile among the TRAIN comparison vessels), level words, the top
contributing features, the basis (AIS days, events used, radar passes) or "date insuficiente".
A vessel with no Black Sea event in the window gets no number: it is outside the training
population ("în afara populației de antrenare").
Uses the stored dataset when it covers the as-of window (fetch_start <= as-of - window and
as-of <= fetch_end), otherwise asks GFW (needs the token). The default as-of is today, which is
past every stored window, so pass ``--asof`` to stay offline. The output says which source.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Sequence

import numpy as np

from ..ais import imo as imo_mod
from . import dataset as D
from . import features as F
from . import model as M
from .gfw import ATTRIBUTION

DEFAULT_MODEL = Path(__file__).resolve().parents[2] / "runs" / "risk" / "model.json"
INSUFFICIENT_RO = "date insuficiente"
# A vessel with no Black Sea event in the window is outside the population the model was trained
# on (every training row has >= 1 in-region event): no number, not even a marked one.
OUT_OF_POPULATION_RO = ("în afara populației de antrenare: fără activitate în Marea Neagră în "
                        "fereastră")
OUT_OF_POPULATION_EN = ("outside the training population: no Black Sea activity in the window; "
                        "no score is given")


def score_vessel(mdl: M.RiskModel, identities, events, asof, *,
                 window_days: int | None = None, min_ais_days: float | None = None) -> dict:
    """Score from identities + events. Insufficient data never gets a score."""
    window_days = int(window_days or mdl.meta.get("window_days", F.DEFAULT_WINDOW_DAYS))
    min_ais_days = float(min_ais_days if min_ais_days is not None
                         else mdl.meta.get("min_ais_days", F.DEFAULT_MIN_AIS_DAYS))
    if not identities:
        return {"status": F.STATUS_NOT_FOUND, "label": INSUFFICIENT_RO, "score": None,
                "reason": "vessel not found in GFW"}
    t = F.as_instant(asof)
    fr = F.build(F.window_events(events, t, window_days), identities, t, window_days,
                 min_ais_days)
    basis = {"ais_days": round(fr.ais_days, 1), "event_days": fr.event_days,
             "events_used": len(fr.event_ids),
             "radar_passes": fr.radar_passes, "window_days": window_days,
             "asof": t.strftime("%Y-%m-%d")}
    if fr.n_events_in_region == 0:
        return {"status": F.STATUS_NO_REGION, "label": OUT_OF_POPULATION_RO, "score": None,
                "reason": OUT_OF_POPULATION_EN, "basis": basis}
    if fr.status != F.STATUS_OK:
        return {"status": fr.status, "label": INSUFFICIENT_RO, "score": None,
                "reason": f"fewer than {min_ais_days:g} days of AIS in the window",
                "basis": basis}
    x = np.asarray([F.vector(fr, mdl.feature_names)])
    s = float(mdl.score(x)[0])
    return {"status": F.STATUS_OK, "score": round(s, 1), "level": M.level_words(s),
            "baseline_score": round(float(
                mdl.baseline_from_values([fr.inputs[mdl.baseline_feature]])[0]), 1),
            "feature_set": mdl.meta.get("feature_set"),
            **M.explain(mdl, fr)}


def _stored(dataset_dir: Path, imo: str) -> D.VesselRecord | None:
    for p in sorted((dataset_dir / "vessels").glob(f"*_{imo}.json")):
        return D.VesselRecord.from_dict(json.loads(p.read_text(encoding="utf-8")))
    return None


def _utf8_stdout() -> None:
    """The out-of-population label is Romanian (ț, ă): a Windows pipe defaults to cp1252."""
    enc = (getattr(sys.stdout, "encoding", None) or "").lower().replace("-", "")
    if enc != "utf8" and hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def main(argv: Sequence[str] | None = None) -> int:
    _utf8_stdout()
    ap = argparse.ArgumentParser(description="Score one vessel with the risk model.")
    ap.add_argument("--imo", required=True)
    ap.add_argument("--asof", default=None, help="YYYY-MM-DD (default: today)")
    ap.add_argument("--model", default=str(DEFAULT_MODEL))
    ap.add_argument("--dataset-dir", default=str(D.DEFAULT_DATASET_DIR))
    ap.add_argument("--csv", default=str(D.DEFAULT_CSV))
    a = ap.parse_args(argv)
    imo = D.norm_imo(a.imo)
    if not Path(a.model).is_file():
        print(f"No model at {a.model}. Run: python -m shadowaudit.risk.train")
        return 2
    mdl = M.RiskModel.load(a.model)
    if mdl.meta.get("synthetic") and imo_mod.is_valid(imo):
        print("Refusing: this model was trained on SYNTHETIC data and the IMO is a real, valid "
              "number. A synthetic score is never attached to a real vessel.")
        return 2
    asof = date.fromisoformat(a.asof) if a.asof else datetime.now(timezone.utc).date()
    window = int(mdl.meta.get("window_days", F.DEFAULT_WINDOW_DAYS))

    try:
        L = D.listings(D.read_rows(a.csv)).get(imo)
    except D.DatasetMissing:
        L = None
    if L is not None and asof > L.cutoff:
        print(f"WARNING: this vessel was listed by the EU (published {L.cutoff}); a score as of "
              f"{asof} includes behaviour after the listing.")

    rec = _stored(Path(a.dataset_dir), imo)
    lo = asof - timedelta(days=window)
    if rec and rec.fetch_start and rec.fetch_end and rec.fetch_start <= lo and asof <= rec.fetch_end:
        ids, evs = rec.identities, rec.events
        source = "stored dataset"
    else:
        source = "GFW API (live, cached in data/gfw/)"
        from .gfw import GFW, GFWError
        try:
            g = GFW()
            ids = g.search_imo(imo)
            evs = (g.events([i.vessel_id for i in ids], lo, asof, D.DEFAULT_KINDS)
                   if ids else [])
        except GFWError as exc:
            print(f"ERROR: {exc}")
            return 2
    res = score_vessel(mdl, ids, evs, asof)
    print(f"IMO {imo}, as of {asof} (data: {source})")
    if res["score"] is None:
        print(f"Status: {res['label']} ({res['reason']})")
    else:
        print(f"Score {res['score']:.0f}/100: {res['level']}  (baseline {res['baseline_score']:.0f})")
        print("  = more suspicious than this share of the comparison vessels seen in training;")
        print("    not a probability of being sanctioned.")
        if res.get("feature_set"):
            print(f"  model inputs: feature set {res['feature_set']}")
        for r in res["reasons"]:
            print(f"  - {r['text']}")
        if res.get("reasons_note"):
            print(f"  - {res['reasons_note']}")
    if "basis" in res:
        b = res["basis"]
        print(f"Basis: {b['ais_days']} AIS days (upper bound), {b['event_days']} days with "
              f"an event, {b['events_used']} events used, "
              f"{b['radar_passes']} radar passes, window {b['window_days']} days")
    print(ATTRIBUTION)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
