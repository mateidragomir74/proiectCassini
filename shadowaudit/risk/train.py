"""Fit the risk model on the stored dataset and write model + report.

    python -m shadowaudit.risk.train [--window 180] [--split-date 2026-01-01] ...

Exit codes: 0 ok, 2 missing data (says what is missing), 3 possible leakage (stop and inspect).
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Sequence

import numpy as np

from . import dataset as D
from . import evaluate as E
from . import features as F
from . import model as M
from .gfw import ATTRIBUTION, REPO_ROOT

DEFAULT_OUT = REPO_ROOT / "runs" / "risk"
DEFAULT_SPLIT = date(2026, 1, 1)  # provisional: cohorts published in 2026 -> test

MISSING_HELP = """No dataset found at {path}.
What is missing, in order:
  1. a Global Fishing Watch token: GFW_API_TOKEN=<token> in .env.local (free, {url})
  2. the sanctions list: data/sanctions/eu_vessels.csv
  3. the dataset pull (types of comparison vessels are measured on the listed vessels):
       python -m shadowaudit.risk.dataset --max-requests 20000
     (optional go/no-go first: python -m shadowaudit.risk.probe --n 20)
Then run this command again."""


@dataclass
class Example:
    rec: D.VesselRecord
    fr: F.FeatureResult | None
    status: str
    side: str | None = None  # train | test


def cohort_cutoff(rec: D.VesselRecord, cohorts: dict) -> date:
    c = cohorts.get(rec.cohort)
    return date.fromisoformat(c) if c else rec.cutoff


def prepare(records: Sequence[D.VesselRecord], cohorts: dict, *, window_days: int,
            min_ais_days: float, split_date: date) -> tuple[list[Example], dict]:
    """Features at each vessel's cutoff, status, and time split by cohort. Returns the examples
    and the funnel counts from "found in GFW" on."""
    out = []
    funnel = {r: {"stored": 0, "found_in_gfw": 0, "in_region": 0, "enough_data": 0,
                  "insufficient_data": 0, "train": 0, "test": 0}
              for r in ("positive", "control")}
    for rec in records:
        f = funnel[rec.role]
        f["stored"] += 1
        if rec.status == F.STATUS_NOT_FOUND:
            out.append(Example(rec, None, F.STATUS_NOT_FOUND))
            continue
        f["found_in_gfw"] += 1
        fr = D.featurize(rec, None, window_days, min_ais_days)
        if fr.n_events_in_region == 0:
            out.append(Example(rec, fr, F.STATUS_NO_REGION))
            continue
        f["in_region"] += 1
        if fr.status == F.STATUS_INSUFFICIENT:
            f["insufficient_data"] += 1
            out.append(Example(rec, fr, F.STATUS_INSUFFICIENT))
            continue
        f["enough_data"] += 1
        side = "test" if cohort_cutoff(rec, cohorts) >= split_date else "train"
        f[side] += 1
        out.append(Example(rec, fr, F.STATUS_OK, side))
    tr = {e.rec.imo for e in out if e.side == "train"}
    te = {e.rec.imo for e in out if e.side == "test"}
    if tr & te:
        raise AssertionError(f"vessel on both sides of the split: {sorted(tr & te)[:5]}")
    return out, funnel


def matrix(examples: Sequence[Example],
           names: Sequence[str] = F.MODEL_FEATURES) -> tuple[np.ndarray, np.ndarray]:
    X = np.asarray([F.vector(e.fr, names) for e in examples], dtype=float).reshape(-1, len(names))
    y = np.asarray([e.rec.label for e in examples], dtype=int)
    return X, y


def drop_constant(X: np.ndarray, names: Sequence[str],
                  keep: Sequence[str] = (M.BASELINE_FEATURE,)) -> tuple[list, list]:
    """Model inputs that vary on the TRAIN rows, and the zero-variance ones that were dropped.
    The baseline column is always kept (the baseline score needs it)."""
    X = np.asarray(X, dtype=float).reshape(-1, len(names))
    kept, dropped = [], []
    for j, n in enumerate(names):
        if n in keep or (len(X) and float(np.ptp(X[:, j])) > 0.0):
            kept.append(n)
        else:
            dropped.append(n)
    return kept, dropped


def run(dataset_dir: Path | str, out_dir: Path | str, *, window_days: int = F.DEFAULT_WINDOW_DAYS,
        split_date: date = DEFAULT_SPLIT, min_ais_days: float = F.DEFAULT_MIN_AIS_DAYS,
        C: float = M.DEFAULT_C, threshold: float = E.DEFAULT_THRESHOLD_SCORE,
        ks: Sequence[int] = E.DEFAULT_KS, seed: int = 0, n_boot: int = E.N_BOOT,
        offsets_weeks: Sequence[int] = E.DEFAULT_OFFSETS_WEEKS) -> tuple[int, dict]:
    """Returns (exit code, report). Raises DatasetMissing if there is no dataset."""
    manifest, records = D.load_dataset(dataset_dir)
    cohorts = manifest.get("cohorts", {})
    examples, funnel = prepare(records, cohorts, window_days=window_days,
                               min_ais_days=min_ais_days, split_date=split_date)
    train = [e for e in examples if e.side == "train"]
    test = [e for e in examples if e.side == "test"]
    Xall, _ = matrix(train)
    names, dropped = drop_constant(Xall, F.MODEL_FEATURES)
    Xtr, ytr = matrix(train, names)
    Xte, yte = matrix(test, names)
    report = {
        "synthetic": bool(manifest.get("synthetic")),
        "attribution": ATTRIBUTION,
        "funnel_dataset_positives": manifest.get("funnel_positives"),
        "funnel_dataset_controls": manifest.get("funnel_controls"),
        "funnel": funnel,
        "insufficient_data": sorted(e.rec.imo for e in examples
                                    if e.status == F.STATUS_INSUFFICIENT),
        "cohorts": cohorts,
        "features_used": names,
        "features_dropped_zero_variance": dropped,
        "split": {"split_date": split_date.isoformat(),
                  "train_cohorts": sorted({e.rec.cohort for e in train}),
                  "test_cohorts": sorted({e.rec.cohort for e in test})},
        "params": {"window_days": window_days, "min_ais_days": min_ais_days, "C": C,
                   "threshold_score": threshold, "ks": list(ks), "seed": seed,
                   "n_boot": n_boot, "offsets_weeks": list(offsets_weeks),
                   "region_bbox": list(F.REGION_BBOX),
                   "dataset_params": manifest.get("params")},
    }
    if len(set(ytr.tolist())) < 2:
        report["error"] = "train side needs both sanctioned and comparison vessels with enough data"
        return 2, report

    meta = {"split_date": split_date.isoformat(), "n_train": int(len(ytr)),
            "n_train_positive": int(ytr.sum()), "train_cohorts": report["split"]["train_cohorts"],
            "window_days": window_days, "min_ais_days": min_ais_days,
            "threshold_score": threshold, "synthetic": report["synthetic"]}
    mdl = M.fit(Xtr, ytr, C=C, random_state=seed, meta=meta, names=names)
    cd = np.asarray(mdl.control_decisions)
    mdl.meta["threshold_decision"] = float(np.quantile(cd, threshold / 100.0))

    def scores(X, base=False):
        if len(X) == 0:
            return np.zeros(0)
        return mdl.baseline_score(X) if base else mdl.decision(X)

    report["metrics"] = {
        "test": {"model": E.metrics(yte, scores(Xte), ks),
                 "baseline": E.metrics(yte, scores(Xte, True), ks)},
        "train_reference": {"model": E.metrics(ytr, scores(Xtr), ks),
                            "baseline": E.metrics(ytr, scores(Xtr, True), ks)},
    }
    report["metrics"]["test"]["model"]["pr_auc_ci95"] = E.bootstrap_ap(yte, scores(Xte), n_boot, seed)
    report["metrics"]["test"]["baseline"]["pr_auc_ci95"] = E.bootstrap_ap(
        yte, scores(Xte, True), n_boot, seed)
    report["boosting_comparison"] = M.compare_boosting(Xtr, ytr, C=C, random_state=seed,
                                                       names=names)
    report["coefficients"] = dict(zip(mdl.feature_names, mdl.coef))

    def feat(rec, asof):
        return D.featurize(rec, asof, window_days, min_ais_days)

    pos = [e.rec for e in test if e.rec.label == 1]
    ctl = [e.rec for e in test if e.rec.label == 0]
    common = dict(featurize=feat, cutoff_of=lambda r: r.cutoff,
                  cohort_of=lambda r: r.cohort, offsets_weeks=offsets_weeks, threshold=threshold,
                  names=names)
    report["early_warning"] = {
        "model": E.early_warning(pos, ctl, score_fn=mdl.score, **common),
        "baseline": E.early_warning(pos, ctl, score_fn=mdl.baseline_score, **common),
    }

    aucs = {"train": E.single_feature_auc(Xtr, ytr, names),
            "test": E.single_feature_auc(Xte, yte, names)}
    report["single_feature_auc"] = aucs
    warnings = E.leak_check(report["metrics"]["test"]["model"]["pr_auc"], aucs["train"])
    warnings += [w for w in E.leak_check(None, aucs["test"]) if w not in warnings]
    report["leak_warnings"] = warnings

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    mdl.meta["funnel"] = funnel
    mdl.save(out / "model.json")
    (out / "report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    (out / "report.md").write_text(render_md(report), encoding="utf-8")
    return (3 if warnings else 0), report


def _f(v, nd=3):
    return "n/a" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def render_md(r: dict) -> str:
    L = ["# Risk score: training report", ""]
    if r.get("synthetic"):
        L += ["**SYNTHETIC DATASET: these numbers mean nothing about real vessels.**", ""]
    L += ["## Funnel", "", "| stage | positives | controls |", "|---|---|---|"]
    dp = r.get("funnel_dataset_positives") or {}
    for k in ("listed", "valid_imo", "found_in_gfw", "type_allowed"):
        if k in dp:
            L.append(f"| list: {k} | {dp[k]} | |")
    fp, fc = r["funnel"]["positive"], r["funnel"]["control"]
    for k in fp:
        L.append(f"| {k} | {fp[k]} | {fc[k]} |")
    L += ["", f"Insufficient data (\"date insuficiente\", excluded, not scored): "
          f"{len(r['insufficient_data'])}", "",
          "## Cohorts (package: cutoff = first publication date)", "",
          ", ".join(f"{k}: {v}" for k, v in sorted(r["cohorts"].items(), key=lambda kv: kv[1]))
          or "-", "",
          "## Split", "", f"split date {r['split']['split_date']}; train cohorts "
          f"{', '.join(r['split']['train_cohorts']) or '-'}; test cohorts "
          f"{', '.join(r['split']['test_cohorts']) or '-'}", ""]
    L += ["## Model inputs", "", f"used: {', '.join(r.get('features_used') or []) or '-'}",
          "", "dropped (zero variance on train rows): "
          f"{', '.join(r.get('features_dropped_zero_variance') or []) or '-'}", ""]
    L += ["## Parameters", "", "```", json.dumps(r["params"], indent=1, default=str), "```", ""]
    if "metrics" in r:
        L += ["## Metrics (PR-AUC, precision/recall@k; precision is a lower bound: "
              "never-listed is not proven clean)", ""]
        for side in ("test", "train_reference"):
            for which in ("model", "baseline"):
                m = r["metrics"][side][which]
                ci = m.get("pr_auc_ci95")
                cis = f" (95% CI {_f(ci['low'])}-{_f(ci['high'])})" if ci else ""
                L.append(f"- {side} / {which}: n={m['n']}, positives={m['n_positive']}, "
                         f"PR-AUC={_f(m['pr_auc'])}{cis}, prevalence={_f(m['prevalence'])}")
                for k, v in m["at_k"].items():
                    L.append(f"  - k={k}: precision={_f(v['precision'])}, "
                             f"recall={_f(v['recall'])}")
        L += ["", "## Early warning (threshold frozen from train)", ""]
        for which in ("model", "baseline"):
            ew = r["early_warning"][which]
            L.append(f"- {which}: {ew['n_above_at_cutoff']} of {ew['n_positives']} test positives "
                     f"above score {ew['threshold_score']} at cutoff; ever above: "
                     f"{ew['n_ever_above']}; median earliest weeks: "
                     f"{_f(ew['median_weeks_earliest'])}; distribution "
                     f"{ew['distribution_earliest_weeks']}")
        L += ["", f"Boosting comparison (train-time validation only): {r['boosting_comparison']}"]
    if r.get("leak_warnings"):
        L += ["", "## POSSIBLE LEAKAGE, STOP AND INSPECT", ""] + [f"- {w}" for w in r["leak_warnings"]]
    if r.get("error"):
        L += ["", f"ERROR: {r['error']}"]
    L += ["", "Radar features: not included (radar_passes = 0).", "", ATTRIBUTION,
          "(GFW data: CC BY-NC 4.0, non-commercial use.)", ""]
    return "\n".join(L)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fit the sanctions-learned risk score.")
    ap.add_argument("--dataset-dir", default=str(D.DEFAULT_DATASET_DIR))
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--window", type=int, default=F.DEFAULT_WINDOW_DAYS)
    ap.add_argument("--split-date", default=DEFAULT_SPLIT.isoformat())
    ap.add_argument("--min-ais-days", type=float, default=F.DEFAULT_MIN_AIS_DAYS)
    ap.add_argument("--C", type=float, default=M.DEFAULT_C)
    ap.add_argument("--threshold", type=float, default=E.DEFAULT_THRESHOLD_SCORE)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    try:
        code, rep = run(a.dataset_dir, a.out_dir, window_days=a.window,
                        split_date=date.fromisoformat(a.split_date), min_ais_days=a.min_ais_days,
                        C=a.C, threshold=a.threshold, seed=a.seed)
    except D.DatasetMissing:
        from .gfw import TOKEN_URL
        print(MISSING_HELP.format(path=a.dataset_dir, url=TOKEN_URL))
        return 2
    if rep.get("synthetic"):
        print("SYNTHETIC DATASET: numbers below mean nothing about real vessels.")
    print("Funnel:", json.dumps(rep["funnel"]))
    if rep.get("error"):
        print("ERROR:", rep["error"])
        return code
    for side in ("test", "train_reference"):
        for which in ("model", "baseline"):
            m = rep["metrics"][side][which]
            print(f"{side:16s} {which:8s} n={m['n']:4d} pos={m['n_positive']:3d} "
                  f"PR-AUC={_f(m['pr_auc'])}")
    if rep["leak_warnings"]:
        print("!!! POSSIBLE LEAKAGE, STOP AND INSPECT !!!")
        for w in rep["leak_warnings"]:
            print("  -", w)
    print(f"Wrote {Path(a.out_dir) / 'model.json'} and report.json / report.md")
    print(ATTRIBUTION)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
