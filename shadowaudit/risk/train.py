"""Fit the risk model on the stored dataset and write model + report.

    python -m shadowaudit.risk.train [--window 180] [--split-date 2026-01-01] ...

Exit codes: 0 ok, 2 missing data (says what is missing), 3 possible leakage (stop and inspect).
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Sequence

import numpy as np

from . import dataset as D
from . import evaluate as E
from . import features as F
from . import model as M
from .gfw import ATTRIBUTION, REPO_ROOT, vessel_type

DEFAULT_OUT = REPO_ROOT / "runs" / "risk"
DEFAULT_SPLIT = date(2026, 1, 1)  # provisional: cohorts published in 2026 -> test
N_PERM = 200  # label permutations for the significance check
# Sensitivity check run next to the saved model by the CLI (not by ``run`` unless asked):
# both classes restricted to these GFW types before the split. Never replaces the saved model.
DEFAULT_SENSITIVITY_TYPES = ("OTHER_NON_FISHING",)
VESSELS_FILE = "report_vessels.json"  # per-vessel rows; local only (runs/), never published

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


def gfw_type(rec: D.VesselRecord, cohorts: dict) -> str:
    """GFW type of a stored vessel in the year of its cohort cutoff, by the same rule the dataset
    filter used (``gfw.vessel_type``); ``NONE`` without identities (not-found stubs)."""
    if not rec.identities:
        return "NONE"
    return vessel_type(rec.identities, cohort_cutoff(rec, cohorts).year) or "NONE"


def filter_types(records: Sequence[D.VesselRecord], cohorts: dict,
                 only_types: Sequence[str]) -> list[D.VesselRecord]:
    """Records of BOTH classes whose GFW type is in ``only_types`` (case-insensitive)."""
    keep = {t.upper() for t in only_types}
    return [r for r in records if gfw_type(r, cohorts) in keep]


def type_crosstab(examples: Sequence["Example"], cohorts: dict) -> dict:
    """Class x GFW type counts of the scored rows, separately for train and test."""
    out = {}
    for side in ("train", "test"):
        t: dict = {"positive": {}, "control": {}}
        for e in examples:
            if e.side == side:
                k = gfw_type(e.rec, cohorts)
                t[e.rec.role][k] = t[e.rec.role].get(k, 0) + 1
        out[side] = {r: dict(sorted(v.items())) for r, v in t.items()}
    return out


def score_dynamics(mdl: M.RiskModel, test: Sequence["Example"], feat, names: Sequence[str],
                   threshold: float, weeks: int, cohorts: dict | None = None) -> dict:
    """For the test vessels above ``threshold`` at their cutoff: how much the score moves between
    ``weeks`` before the cutoff and the cutoff, whether the identity inputs changed, and the share
    of the decision value above a train-average vessel (sum of coef x z; z = 0 is the train mean)
    that comes from the identity inputs. Aggregates only."""
    ident = [n for n in F.IDENTITY_FEATURES if n in names]
    out = {"threshold_score": threshold, "weeks": weeks, "identity_inputs": ident,
           "share_definition": "sum of coef*z over the identity inputs / sum of coef*z over all "
                               "inputs, at the cutoff; only vessels with a positive total"}
    for role, cls in (("positive", "positives"), ("control", "controls")):
        rows = []
        for e in test:
            if e.rec.role != role:
                continue
            x0 = F.vector(e.fr, names)
            s0 = float(mdl.score(np.asarray([x0]))[0])
            if s0 < threshold:
                continue
            fr_w = feat(e.rec, F.as_instant(e.rec.cutoff) - timedelta(weeks=weeks))
            ok_w = E.eligibility(fr_w) == F.STATUS_OK
            sw = float(mdl.score(np.asarray([F.vector(fr_w, names)]))[0]) if ok_w else None
            c = mdl.contributions(x0)
            rows.append({"s0": s0, "sw": sw, "tot": sum(c.values()),
                         "type": gfw_type(e.rec, cohorts or {}),
                         "id_sum": sum(c[n] for n in ident),
                         "id_same": all(fr_w.inputs[n] == e.fr.inputs[n]
                                        for n in F.IDENTITY_FEATURES)})
        ch = [abs(r["s0"] - r["sw"]) for r in rows if r["sw"] is not None]
        sh = [r["id_sum"] / r["tot"] for r in rows if r["tot"] > 0]
        out[cls] = {
            "n_flagged_at_cutoff": len(rows),
            "n_scoreable_at_weeks": len(ch),
            "abs_score_change_median": float(np.median(ch)) if ch else None,
            "abs_score_change_max": float(np.max(ch)) if ch else None,
            "n_identity_inputs_unchanged": sum(1 for r in rows if r["id_same"]),
            "n_with_positive_total": len(sh),
            "identity_share_median": float(np.median(sh)) if sh else None,
            "identity_share_min": float(np.min(sh)) if sh else None,
            "identity_share_max": float(np.max(sh)) if sh else None,
            "flagged_by_type": {t: sum(1 for r in rows if r["type"] == t)
                                for t in sorted({r["type"] for r in rows})},
        }
    return out


def split_vessel_rows(report: dict) -> dict:
    """Move every per-vessel row (IMO lists, per-vessel early-warning series) out of ``report``
    into a separate dict. The report keeps counts only, so it can be published."""
    vessels = {"insufficient_data": report.pop("insufficient_data", []),
               "no_future_scan_examples": (report.get("no_future_scan") or {}).pop("examples", [])}
    report["insufficient_data_count"] = len(vessels["insufficient_data"])
    for which, ew in (report.get("early_warning") or {}).items():
        vessels[f"early_warning_{which}"] = {"positives": ew.pop("vessels", []),
                                             "controls": ew.pop("controls", [])}
    return vessels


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


def _baseline_vec(examples: Sequence[Example]) -> np.ndarray:
    return np.asarray([e.fr.inputs[M.BASELINE_FEATURE] for e in examples], dtype=float)


def class_stats(examples: Sequence[Example]) -> dict:
    """Median and mean of every raw count and every model input, per class (train rows)."""
    out = {}
    for label, cls in ((1, "positives"), (0, "controls")):
        rows = [e.fr for e in examples if e.rec.label == label]
        d = {}
        for src, keys in (("raw", F.RAW_COUNTS), ("inputs", F.MODEL_FEATURES)):
            for k in keys:
                v = [float(getattr(fr, src)[k]) for fr in rows]
                d[f"{src}:{k}"] = {"median": float(np.median(v)) if v else None,
                                   "mean": float(np.mean(v)) if v else None}
        out[cls] = {"n": len(rows), "stats": d}
    return out


def no_future_scan(records: Sequence[D.VesselRecord]) -> dict:
    """Every stored event of every vessel, checked against its cutoff instant and fetch start."""
    n_ev = after = before = 0
    bad = []
    for r in records:
        cut = r.cutoff_instant
        lo = F.as_instant(r.fetch_start) if r.fetch_start else None
        for e in r.events:
            n_ev += 1
            if e.end > cut:
                after += 1
                if len(bad) < 5:
                    bad.append(f"{r.role} {r.imo} {e.id}")
            if lo is not None and e.start < lo:
                before += 1
    return {"vessels_checked": len(records), "events_checked": n_ev,
            "events_ending_after_cutoff": after, "events_starting_before_fetch_start": before,
            "examples": bad}


def permutation_test(Xtr, ytr, cohorts_tr, Xte, yte, names, btr, *, C, seed, n_perm,
                     real_ap) -> dict | None:
    """Shuffle TRAIN labels within each train cohort, refit, record test PR-AUC.
    p = (1 + #{perm AP >= real AP}) / (n_perm + 1)."""
    if n_perm <= 0 or real_ap is None or len(yte) == 0 or yte.sum() == 0:
        return None
    rng = np.random.default_rng(seed)
    coh = np.asarray(cohorts_tr)
    groups = [np.flatnonzero(coh == c) for c in sorted(set(cohorts_tr))]
    vals = []
    for _ in range(n_perm):
        yp = ytr.copy()
        for idx in groups:
            yp[idx] = rng.permutation(ytr[idx])
        if len(set(yp.tolist())) < 2:
            continue
        m = M.fit(Xtr, yp, C=C, random_state=seed, names=names, baseline_values=btr)
        vals.append(E.average_precision(yte, m.decision(Xte)))
    ge = sum(1 for v in vals if v >= real_ap)
    return {"n_perm": len(vals), "real_test_pr_auc": real_ap,
            "perm_mean": float(np.mean(vals)), "perm_q95": float(np.quantile(vals, 0.95)),
            "perm_max": float(np.max(vals)), "n_perm_ge_real": ge,
            "p_value": (1 + ge) / (len(vals) + 1),
            "method": "train labels shuffled within each train cohort, model refitted, "
                      "test PR-AUC recorded"}


def per_cohort(test: Sequence[Example], s_model: np.ndarray, s_base: np.ndarray, *,
               n_boot: int, seed: int, ks: Sequence[int]) -> dict:
    out = {}
    coh = np.asarray([e.rec.cohort for e in test])
    y = np.asarray([e.rec.label for e in test], dtype=int)
    for c in sorted(set(coh.tolist())):
        i = coh == c
        mm = E.metrics(y[i], s_model[i], ks)
        mm["pr_auc_ci95"] = E.bootstrap_ap(y[i], s_model[i], n_boot, seed)
        out[c] = {"model": mm, "baseline": E.metrics(y[i], s_base[i], ks)}
    return out


def listed_breakdown(manifest: dict, records: Sequence[D.VesselRecord], test_cohorts: set,
                     examples: Sequence[Example]) -> dict:
    """M = vessels whose FIRST listing is in a test package (from the sanctions CSV), and where
    the ones that are not scored went."""
    out = {"listed": None, "source": None}
    pos = [e for e in examples if e.rec.role == "positive" and e.rec.cohort in test_cohorts]
    if manifest.get("csv"):
        try:
            lst = D.listings(D.read_rows(manifest["csv"]))
            n = sum(1 for L in lst.values() if L.first_package in test_cohorts)
            if n >= len(pos):
                out["listed"] = n
                out["source"] = "sanctions CSV, first listing in a test package"
        except (D.DatasetMissing, OSError):
            pass
    out["stored"] = len(pos)
    out["not_found_in_gfw"] = sum(1 for e in pos if e.status == F.STATUS_NOT_FOUND)
    out["no_black_sea_event_in_window"] = sum(1 for e in pos if e.status == F.STATUS_NO_REGION)
    out["insufficient_ais"] = sum(1 for e in pos if e.status == F.STATUS_INSUFFICIENT)
    out["scored"] = sum(1 for e in pos if e.status == F.STATUS_OK)
    if out["listed"] is not None:
        out["not_stored_invalid_imo_or_type"] = out["listed"] - out["stored"]
    return out


def _wk(v, top):
    if v is None:
        return "n/a"
    s = f"{v:g}"
    return f">= {s}" if top is not None and v >= top else s


def summary_sentence(ew: dict, lb: dict, test_year: int | None) -> str:
    t = ew["by_threshold"][f"{float(ew['threshold_score']):g}"]
    P, Cn = t["positives"], t["controls"]
    top = max(ew["offsets_weeks"]) if ew["offsets_weeks"] else None
    N, K = P["n"], P["n_above_at_cutoff"]
    W = _wk(P["sustained_weeks"]["median"], top)
    when = f"sanctioned in {test_year}" if test_year else "sanctioned in the test packages"
    M_ = lb.get("listed")
    if M_ is None:
        paren = "out of an unknown number listed"
    else:
        parts = []
        if lb.get("no_black_sea_event_in_window"):
            parts.append(f"{lb['no_black_sea_event_in_window']} have no Black Sea activity in "
                         "GFW in the 180 days before listing")
        if lb.get("not_found_in_gfw"):
            n = lb["not_found_in_gfw"]
            parts.append(f"{n} {'was' if n == 1 else 'were'} not found in GFW")
        if lb.get("not_stored_invalid_imo_or_type"):
            n = lb["not_stored_invalid_imo_or_type"]
            parts.append(f"{n} {'is' if n == 1 else 'are'} not of an allowed vessel type or "
                         f"{'has' if n == 1 else 'have'} no valid IMO")
        if lb.get("insufficient_ais"):
            parts.append(f"{lb['insufficient_ais']} have too few AIS days")
        paren = f"out of {M_} listed; of the other {M_ - N}, " + ", ".join(parts) if parts \
            else f"out of {M_} listed"
    return (f"Of the {N} vessels {when} that we could score ({paren}), {K} were above the "
            f"alert threshold (score {ew['threshold_score']:g}) on the day before listing and "
            f"had been above it continuously for a median of {W} weeks; at the same threshold "
            f"{Cn['n_above_at_cutoff']} of the {Cn['n']} comparison vessels were also flagged.")


def run(dataset_dir: Path | str, out_dir: Path | str, *, window_days: int = F.DEFAULT_WINDOW_DAYS,
        split_date: date = DEFAULT_SPLIT, min_ais_days: float = F.DEFAULT_MIN_AIS_DAYS,
        C: float = M.DEFAULT_C, threshold: float = E.DEFAULT_THRESHOLD_SCORE,
        ks: Sequence[int] = E.DEFAULT_KS, seed: int = 0, n_boot: int = E.N_BOOT,
        offsets_weeks: Sequence[int] = E.DEFAULT_OFFSETS_WEEKS,
        feature_set: str = F.DEFAULT_FEATURE_SET, exclude: Sequence[str] = (),
        compare_sets: bool = True, n_perm: int = N_PERM, only_types: Sequence[str] = (),
        sensitivity_types: Sequence[str] = ()) -> tuple[int, dict]:
    """Returns (exit code, report). Raises DatasetMissing if there is no dataset. The model of
    ``feature_set`` minus ``exclude`` is saved; every named set is also fitted for the
    comparison table (``compare_sets``). ``only_types`` restricts BOTH classes to these GFW
    types before the split (default: off). ``sensitivity_types`` additionally fits a separate
    run restricted to those types into ``out_dir/sens_<abbrev>/`` and summarises it in the
    report; the saved model of ``out_dir`` is not affected."""
    candidate = F.feature_names(feature_set, exclude)
    manifest, records = D.load_dataset(dataset_dir)
    cohorts = manifest.get("cohorts", {})
    if only_types:
        records = filter_types(records, cohorts, only_types)
    examples, funnel = prepare(records, cohorts, window_days=window_days,
                               min_ais_days=min_ais_days, split_date=split_date)
    train = [e for e in examples if e.side == "train"]
    test = [e for e in examples if e.side == "test"]
    Xall, _ = matrix(train, candidate)
    names, dropped = drop_constant(Xall, candidate, keep=())
    test_cohorts = {c for c, d in cohorts.items() if date.fromisoformat(d) >= split_date}
    test_years = {date.fromisoformat(cohorts[c]).year for c in test_cohorts}
    report = {
        "synthetic": bool(manifest.get("synthetic")),
        "attribution": ATTRIBUTION,
        "funnel_dataset_positives": manifest.get("funnel_positives"),
        "funnel_dataset_controls": manifest.get("funnel_controls"),
        "funnel": funnel,
        "insufficient_data": sorted(e.rec.imo for e in examples
                                    if e.status == F.STATUS_INSUFFICIENT),
        "cohorts": cohorts,
        "only_types": [t.upper() for t in only_types],
        "type_crosstab": type_crosstab(examples, cohorts),
        "feature_set": feature_set,
        "features_excluded": list(exclude),
        "features_used": names,
        "features_dropped_zero_variance": dropped,
        "split": {"split_date": split_date.isoformat(),
                  "train_cohorts": sorted({e.rec.cohort for e in train}),
                  "test_cohorts": sorted({e.rec.cohort for e in test})},
        "params": {"window_days": window_days, "min_ais_days": min_ais_days, "C": C,
                   "threshold_score": threshold, "extra_thresholds": list(E.EXTRA_THRESHOLDS),
                   "ks": list(ks), "seed": seed, "n_boot": n_boot, "n_perm": n_perm,
                   "offsets_weeks": list(offsets_weeks), "region_bbox": list(F.REGION_BBOX),
                   "feature_sets": {k: list(v) for k, v in F.FEATURE_SETS.items()},
                   "dataset_params": manifest.get("params")},
        "no_future_scan": no_future_scan(records),
    }
    ytr_all = np.asarray([e.rec.label for e in train], dtype=int)
    if len(set(ytr_all.tolist())) < 2:
        report["error"] = "train side needs both sanctioned and comparison vessels with enough data"
        return 2, report
    if not names:
        report["error"] = f"feature set {feature_set!r} has no input that varies on train rows"
        return 2, report

    fcache: dict = {}

    def feat(rec, asof):
        key = (rec.role, rec.imo, asof)
        if key not in fcache:
            fcache[key] = D.featurize(rec, asof, window_days, min_ais_days)
        return fcache[key]

    pos = [e.rec for e in test if e.rec.label == 1]
    ctl = [e.rec for e in test if e.rec.label == 0]
    btr, bte = _baseline_vec(train), _baseline_vec(test)
    common = dict(featurize=feat, cutoff_of=lambda r: r.cutoff, cohort_of=lambda r: r.cohort,
                  offsets_weeks=offsets_weeks, threshold=threshold)

    def fit_set(set_names):
        Xtr, ytr = matrix(train, set_names)
        Xte, yte = matrix(test, set_names)
        meta = {"split_date": split_date.isoformat(), "n_train": int(len(ytr)),
                "n_train_positive": int(ytr.sum()),
                "train_cohorts": report["split"]["train_cohorts"],
                "window_days": window_days, "min_ais_days": min_ais_days,
                "threshold_score": threshold, "synthetic": report["synthetic"]}
        mdl = M.fit(Xtr, ytr, C=C, random_state=seed, meta=meta, names=set_names,
                    baseline_values=btr)
        cd = np.asarray(mdl.control_decisions)
        mdl.meta["threshold_decision"] = float(np.quantile(cd, threshold / 100.0))
        ste = mdl.decision(Xte) if len(Xte) else np.zeros(0)
        res = {
            "features_used": list(set_names),
            "test": E.metrics(yte, ste, ks),
            "train_reference": E.metrics(ytr, mdl.decision(Xtr), ks),
            "coefficients": dict(zip(mdl.feature_names, mdl.coef)),
            "train_controls_share_at_or_above": {
                f"{t:g}": float(np.mean(mdl.score(Xtr[ytr == 0]) >= t))
                for t in sorted({threshold, *E.EXTRA_THRESHOLDS})},
        }
        res["test"]["pr_auc_ci95"] = E.bootstrap_ap(yte, ste, n_boot, seed)
        res["early_warning"] = E.early_warning(pos, ctl, score_fn=mdl.score, names=set_names,
                                               **common)
        res["per_cohort_test"] = per_cohort(test, ste, mdl.baseline_from_values(bte)
                                            if len(bte) else np.zeros(0),
                                            n_boot=n_boot, seed=seed, ks=ks)
        return mdl, res, (Xtr, ytr, Xte, yte, ste)

    mdl, main_res, (Xtr, ytr, Xte, yte, ste) = fit_set(names)
    mdl.meta["feature_set"] = feature_set
    mdl.meta["features_excluded"] = list(exclude)
    sbte = mdl.baseline_from_values(bte) if len(bte) else np.zeros(0)
    sbtr = mdl.baseline_from_values(btr)
    report["metrics"] = {
        "test": {"model": main_res["test"], "baseline": E.metrics(yte, sbte, ks)},
        "train_reference": {"model": main_res["train_reference"],
                            "baseline": E.metrics(ytr, sbtr, ks)},
    }
    report["metrics"]["test"]["baseline"]["pr_auc_ci95"] = E.bootstrap_ap(yte, sbte, n_boot, seed)
    report["boosting_comparison"] = M.compare_boosting(Xtr, ytr, C=C, random_state=seed,
                                                       names=names)
    report["coefficients"] = main_res["coefficients"]
    report["train_controls_share_at_or_above"] = main_res["train_controls_share_at_or_above"]
    report["per_cohort_test"] = main_res["per_cohort_test"]
    report["early_warning"] = {
        "model": main_res["early_warning"],
        "baseline": E.early_warning(
            pos, ctl, score_fn=lambda X: mdl.baseline_from_values(np.asarray(X)[:, 0]),
            names=(M.BASELINE_FEATURE,), **common),
    }
    lb = listed_breakdown(manifest, records, test_cohorts, examples)
    report["test_listed_breakdown"] = lb
    report["summary_sentence"] = summary_sentence(
        main_res["early_warning"], lb, next(iter(test_years)) if len(test_years) == 1 else None)
    report["class_stats_train"] = class_stats(train)
    report["score_dynamics_test"] = score_dynamics(mdl, test, feat, names, threshold,
                                                   max(offsets_weeks) if offsets_weeks else 0,
                                                   cohorts)
    report["permutation_test"] = permutation_test(
        Xtr, ytr, [e.rec.cohort for e in train], Xte, yte, names, btr, C=C, seed=seed,
        n_perm=n_perm, real_ap=main_res["test"]["pr_auc"])

    comparison = {}
    if compare_sets:
        for sname in F.FEATURE_SETS:
            if sname == feature_set and not exclude:
                r = main_res
            else:
                Xa, _ = matrix(train, F.FEATURE_SETS[sname])
                sn, sd = drop_constant(Xa, F.FEATURE_SETS[sname], keep=())
                if not sn:
                    comparison[sname] = {"skipped": "no input varies on train rows"}
                    continue
                r = fit_set(sn)[1]
                r["features_dropped_zero_variance"] = sd
            ew = r["early_warning"]
            comparison[sname] = {k: v for k, v in r.items() if k != "early_warning"}
            comparison[sname]["early_warning"] = {"by_threshold": ew["by_threshold"],
                                                  "offsets_weeks": ew["offsets_weeks"]}
            comparison[sname]["summary_sentence"] = summary_sentence(
                ew, lb, next(iter(test_years)) if len(test_years) == 1 else None)
    report["feature_set_comparison"] = comparison

    aucs = {"train": E.single_feature_auc(Xtr, ytr, names),
            "test": E.single_feature_auc(Xte, yte, names)}
    report["single_feature_auc"] = aucs
    warnings = E.leak_check(report["metrics"]["test"]["model"]["pr_auc"], aucs["train"])
    warnings += [w for w in E.leak_check(None, aucs["test"]) if w not in warnings]
    nf = report["no_future_scan"]
    if nf["events_ending_after_cutoff"]:
        warnings.append(f"{nf['events_ending_after_cutoff']} stored event(s) end after the "
                        "vessel's cutoff")
    report["leak_warnings"] = warnings
    report["leak_check_active"] = {"max_test_pr_auc": E.LEAK_AP,
                                   "max_single_feature_auc": E.LEAK_SINGLE_AUC}

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if sensitivity_types and not only_types:
        sub = out / ("sens_" + "+".join("".join(w[0] for w in t.lower().split("_"))
                                        for t in sensitivity_types))
        _, srep = run(dataset_dir, sub, window_days=window_days, split_date=split_date,
                      min_ais_days=min_ais_days, C=C, threshold=threshold, ks=ks, seed=seed,
                      n_boot=n_boot, offsets_weeks=offsets_weeks, feature_set=feature_set,
                      exclude=exclude, compare_sets=False, n_perm=n_perm,
                      only_types=sensitivity_types)
        report["sensitivity"] = [sensitivity_summary(srep, sub)]
    mdl.meta["funnel"] = funnel
    if only_types:
        mdl.meta["only_types"] = [t.upper() for t in only_types]
    mdl.save(out / "model.json")
    vessels = split_vessel_rows(report)
    (out / VESSELS_FILE).write_text(json.dumps(vessels, indent=1, default=str), encoding="utf-8")
    (out / "report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    (out / "report.md").write_text(render_md(report), encoding="utf-8")
    return (3 if warnings else 0), report


def sensitivity_summary(r: dict, out_dir: Path) -> dict:
    """Headline numbers of a restricted run, for the main report."""
    if r.get("error"):
        return {"only_types": r.get("only_types"), "out_dir": Path(out_dir).name,
                "error": r["error"]}
    m = r["metrics"]["test"]["model"]
    thr = f"{float(r['params']['threshold_score']):g}"
    t = r["early_warning"]["model"]["by_threshold"][thr]
    pt = r.get("permutation_test") or {}
    tr = r["metrics"]["train_reference"]["model"]
    return {"only_types": r["only_types"], "out_dir": Path(out_dir).name,
            "n_train": tr["n"], "n_train_positive": tr["n_positive"],
            "n_test": m["n"], "n_test_positive": m["n_positive"], "prevalence": m["prevalence"],
            "pr_auc": m["pr_auc"], "pr_auc_ci95": m.get("pr_auc_ci95"),
            "baseline_pr_auc": r["metrics"]["test"]["baseline"]["pr_auc"],
            "threshold_score": float(thr),
            "positives_above_at_cutoff": t["positives"]["n_above_at_cutoff"],
            "controls_above_at_cutoff": t["controls"]["n_above_at_cutoff"],
            "n_test_controls": t["controls"]["n"],
            "permutation_p": pt.get("p_value"), "n_perm": pt.get("n_perm"),
            "features_used": r.get("features_used"),
            "type_crosstab": r.get("type_crosstab")}


def _f(v, nd=3):
    return "n/a" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def _ci(m):
    ci = m.get("pr_auc_ci95")
    return f"{_f(m['pr_auc'])} ({_f(ci['low'])}-{_f(ci['high'])})" if ci else _f(m["pr_auc"])


def _ew_line(t: dict, top) -> str:
    P, Cn = t["positives"], t["controls"]
    s = P["sustained_weeks"]
    return (f"| {t['threshold_score']:g} | {P['n_above_at_cutoff']}/{P['n']} | "
            f"{Cn['n_above_at_cutoff']}/{Cn['n']} | {P['n_ever_above']}/{P['n']} | "
            f"{Cn['n_ever_above']}/{Cn['n']} | {_wk(s['median'], top)} "
            f"({_wk(s['q1'], top)}-{_wk(s['q3'], top)}), n={s['n']}, "
            f"censored={s['n_censored_at_max_offset']} | "
            f"{_wk(Cn['sustained_weeks']['median'], top)} |")


EW_HEAD = ["| threshold | positives above at cutoff | controls above at cutoff | "
           "positives ever above (26 w) | controls ever above (26 w) | "
           "positives sustained lead, weeks: median (q1-q3) | controls sustained median |",
           "|---|---|---|---|---|---|---|"]


def render_md(r: dict) -> str:
    L = ["# Risk score: training report", ""]
    if r.get("synthetic"):
        L += ["**SYNTHETIC DATASET: these numbers mean nothing about real vessels.**", ""]
    if r.get("summary_sentence"):
        L += ["## Summary (generated from the numbers below; saved model, main threshold)", "",
              r["summary_sentence"], ""]
        ew0 = (r.get("early_warning") or {}).get("model")
        if ew0 and ew0.get("by_threshold"):
            t0 = ew0["by_threshold"][f"{float(ew0['threshold_score']):g}"]
            top0 = max(ew0["offsets_weeks"]) if ew0["offsets_weeks"] else None
            L += [f"Caveat on the weeks: the flagged comparison vessels have a sustained median "
                  f"lead of {_wk(t0['controls']['sustained_weeks']['median'], top0)} weeks too, "
                  "the score changes slowly (identity inputs are lifetime counts; see 'Score "
                  f"dynamics'), and the lead is capped at {top0} weeks by the evaluation. Quote "
                  "the counts (positives vs comparison vessels above the threshold), not the "
                  "weeks.", ""]
    L += ["## Funnel", "", "| stage | positives | controls |", "|---|---|---|"]
    dp = r.get("funnel_dataset_positives") or {}
    for k in ("listed", "valid_imo", "found_in_gfw", "type_allowed"):
        if k in dp:
            L.append(f"| list: {k} | {dp[k]} | |")
    fp, fc = r["funnel"]["positive"], r["funnel"]["control"]
    for k in fp:
        lab = "stored (files, incl. not-found stubs)" if k == "stored" else k
        L.append(f"| {lab} | {fp[k]} | {fc[k]} |")
    L += ["", "'list: type_allowed' counts listed vessels found in GFW with an allowed type; "
          "'stored' counts every vessel file, including listed vessels not found in GFW "
          "(not_found stubs, no type), so stored = type_allowed + not found.", "",
          f"Insufficient data (\"date insuficiente\", excluded, not scored): "
          f"{r.get('insufficient_data_count', len(r.get('insufficient_data') or []))}. "
          "Limit: ais_days is an upper bound (union of identity transmission ranges), so this "
          "gate almost never fires.", ""]
    if r.get("only_types"):
        L += [f"**Restricted run: both classes filtered to GFW type(s) "
              f"{', '.join(r['only_types'])} before the split; score 90 is recalibrated on the "
              "train controls of this run.**", ""]
    ct = r.get("type_crosstab")
    if ct:
        kinds = sorted({k for sd_ in ct.values() for c in sd_.values() for k in c})
        L += ["## Class x GFW vessel type (scored rows; type in the cutoff year)", "",
              "| side | class | " + " | ".join(kinds) + " |",
              "|---|---|" + "---|" * len(kinds)]
        for side, sd_ in ct.items():
            for cls, c in sd_.items():
                L.append(f"| {side} | {cls} | " + " | ".join(str(c.get(k, 0)) for k in kinds)
                         + " |")
        L.append("")
    if r.get("test_listed_breakdown"):
        L += [f"Test packages, listed vessels: {json.dumps(r['test_listed_breakdown'])}", ""]
    L += ["## Cohorts (package: cutoff = first publication date)", "",
          ", ".join(f"{k}: {v}" for k, v in sorted(r["cohorts"].items(), key=lambda kv: kv[1]))
          or "-", "",
          "## Split", "", f"split date {r['split']['split_date']}; train cohorts "
          f"{', '.join(r['split']['train_cohorts']) or '-'}; test cohorts "
          f"{', '.join(r['split']['test_cohorts']) or '-'}", ""]
    L += ["## Model inputs (saved model)", "",
          f"feature set: {r.get('feature_set')}; excluded: "
          f"{', '.join(r.get('features_excluded') or []) or '-'}", "",
          f"used: {', '.join(r.get('features_used') or []) or '-'}",
          "", "dropped (zero variance on train rows): "
          f"{', '.join(r.get('features_dropped_zero_variance') or []) or '-'}", "",
          "Why this set is the default: the comparison vessels were picked from vessels present "
          "in the Black Sea box in 4 sampled 7-day periods, so they are frequent Black Sea "
          "visitors by construction, while positives only need >= 1 in-region event. The "
          "in-region volume inputs (loitering_per30, loitering_hours_per30, port_visits_per30, "
          "port_visits_ru_per30) measure exactly that and are dropped. Caveat: the worldwide "
          "rates also include the in-region events, so the distortion is reduced, not removed.",
          ""]
    nf = r.get("no_future_scan")
    if nf:
        L += ["## No-future scan of the stored dataset", "",
              f"{nf['events_checked']} events of {nf['vessels_checked']} vessels checked; "
              f"{nf['events_ending_after_cutoff']} end after the vessel's cutoff instant; "
              f"{nf['events_starting_before_fetch_start']} start before the fetch start.", ""]
    if "metrics" in r:
        L += ["## Metrics, saved model (PR-AUC, expected precision/recall@k; precision is a "
              "lower bound: never-listed is not proven clean)", "",
              "precision/recall@k are the exact expected values under random order within tied "
              "scores; PR-AUC (sklearn AP) steps once per distinct score. Neither depends on "
              "row order.", ""]
        for side in ("test", "train_reference"):
            for which in ("model", "baseline"):
                m = r["metrics"][side][which]
                L.append(f"- {side} / {which}: n={m['n']}, positives={m['n_positive']}, "
                         f"PR-AUC={_ci(m)}, prevalence={_f(m['prevalence'])}")
                for k, v in m["at_k"].items():
                    L.append(f"  - k={k}: precision={_f(v['precision'])}, "
                             f"recall={_f(v['recall'])}")
    comp = r.get("feature_set_comparison") or {}
    if comp:
        L += ["", "## Feature-set comparison (same split, C, window, thresholds)", "",
              "`all` is affected by the control selection (in-region volume inputs). "
              "Early-warning columns: main threshold, test positives vs test controls.", "",
              "| set | inputs | test PR-AUC (95% CI) | P@10 | R@10 | P@25 | R@25 | "
              "pos above at cutoff | ctl above at cutoff | pos ever above | ctl ever above | "
              "train ctl >= thr |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        thr = f"{float(r['params']['threshold_score']):g}"
        for s, c in comp.items():
            if "skipped" in c:
                L.append(f"| {s} | skipped: {c['skipped']} |")
                continue
            t, a = c["early_warning"]["by_threshold"][thr], c["test"]["at_k"]
            g = lambda k, f: _f((a.get(k) or {}).get(f))  # noqa: E731
            L.append(f"| {s}{' (saved)' if s == r.get('feature_set') else ''} | "
                     f"{len(c['features_used'])} | {_ci(c['test'])} | {g('10', 'precision')} | "
                     f"{g('10', 'recall')} | {g('25', 'precision')} | {g('25', 'recall')} | "
                     f"{t['positives']['n_above_at_cutoff']}/{t['positives']['n']} | "
                     f"{t['controls']['n_above_at_cutoff']}/{t['controls']['n']} | "
                     f"{t['positives']['n_ever_above']}/{t['positives']['n']} | "
                     f"{t['controls']['n_ever_above']}/{t['controls']['n']} | "
                     f"{_f(c['train_controls_share_at_or_above'].get(thr))} |")
        L += ["", "Coefficients per set (standardised log1p inputs):", ""]
        for s, c in comp.items():
            if "coefficients" in c:
                L.append(f"- {s}: " + ", ".join(f"{k} {v:+.2f}"
                                                for k, v in c["coefficients"].items()))
        L += ["", "Per-cohort test PR-AUC per set:", ""]
        for s, c in comp.items():
            if "per_cohort_test" in c:
                L.append(f"- {s}: " + "; ".join(
                    f"{k}: {_ci(v['model'])} (n={v['model']['n']}, pos={v['model']['n_positive']}, "
                    f"prevalence {_f(v['model']['prevalence'])})"
                    for k, v in c["per_cohort_test"].items()))
    if "early_warning" in r:
        ew = r["early_warning"]["model"]
        top = max(ew["offsets_weeks"]) if ew["offsets_weeks"] else None
        L += ["", "## Early warning (saved model; thresholds frozen before looking at test)", "",
              f"Checked as-of dates: every week from the cutoff back to {top} weeks before it "
              f"({len(ew['offsets_weeks'])} dates). Controls are scored at their cohort cutoff "
              "minus the same offsets. 'first above' = earliest checked date at which the vessel "
              "is above the threshold; 'sustained' = earliest checked date from which it stays "
              "above at every later checked date up to the cutoff (needs above at cutoff). "
              "A lead of w weeks means between w and w+1 weeks; a lead at the largest offset "
              f"is censored ('>= {top}'). {ew.get('unscoreable_week_rule', '')}. "
              "The pitch uses the sustained definition at the main threshold "
              f"({ew['threshold_score']:g}, declared before the test set was scored); 80 and 95 "
              "are shown so the choice of 90 can be checked.", ""]
        for which in ("model", "baseline"):
            e = r["early_warning"][which]
            L += [f"### {which}", ""] + EW_HEAD
            for t in e["by_threshold"].values():
                L.append(_ew_line(t, top))
            mt = e["by_threshold"][f"{float(e['threshold_score']):g}"]
            L += ["", f"Sustained lead brackets (positives, main threshold): "
                      f"{mt['positives']['sustained_brackets']}",
                  f"First-above brackets (positives, main threshold): "
                  f"{mt['positives']['first_above_brackets']}",
                  f"First-above brackets (controls, main threshold): "
                  f"{mt['controls']['first_above_brackets']}", ""]
    if r.get("per_cohort_test"):
        L += ["## Per-cohort test metrics (saved model)", ""]
        for k, v in r["per_cohort_test"].items():
            L.append(f"- {k}: model PR-AUC {_ci(v['model'])}, baseline "
                     f"{_f(v['baseline']['pr_auc'])}, n={v['model']['n']}, "
                     f"positives={v['model']['n_positive']}, "
                     f"prevalence {_f(v['model']['prevalence'])}")
        L.append("")
    for s in r.get("sensitivity") or []:
        L += [f"## Sensitivity: only GFW type {', '.join(s['only_types'] or [])} (both classes, "
              "filtered before the split; not the saved model)", ""]
        if s.get("error"):
            L += [f"ERROR: {s['error']}", ""]
            continue
        ci = s.get("pr_auc_ci95") or {}
        mt = r["metrics"]["test"]["model"]
        tr = r["metrics"]["train_reference"]["model"]
        tm = r["early_warning"]["model"]["by_threshold"][
            f"{float(r['params']['threshold_score']):g}"]
        L += ["| run | train n (positives) | test n | test positives | prevalence | "
              "test PR-AUC (95% CI) | baseline PR-AUC | pos above 90 at cutoff | "
              "ctl above 90 at cutoff | permutation p |",
              "|---|---|---|---|---|---|---|---|---|---|",
              f"| saved model (all allowed types) | {tr['n']} ({tr['n_positive']}) | {mt['n']} | "
              f"{mt['n_positive']} | {_f(mt['prevalence'])} | {_ci(mt)} | "
              f"{_f(r['metrics']['test']['baseline']['pr_auc'])} | "
              f"{tm['positives']['n_above_at_cutoff']}/{tm['positives']['n']} | "
              f"{tm['controls']['n_above_at_cutoff']}/{tm['controls']['n']} | "
              f"{_f((r.get('permutation_test') or {}).get('p_value'), 4)} |",
              f"| only {', '.join(s['only_types'])} ({s['out_dir']}/) | {s['n_train']} "
              f"({s['n_train_positive']}) | {s['n_test']} | {s['n_test_positive']} | "
              f"{_f(s['prevalence'])} | {_f(s['pr_auc'])} ({_f(ci.get('low'))}-"
              f"{_f(ci.get('high'))}) | {_f(s['baseline_pr_auc'])} | "
              f"{s['positives_above_at_cutoff']}/{s['n_test_positive']} | "
              f"{s['controls_above_at_cutoff']}/{s['n_test_controls']} | "
              f"{_f(s['permutation_p'], 4)} |",
              "", "Same feature set, C, window, split and threshold rule; the restricted run's "
              "score is calibrated on its own train controls. Judge its PR-AUC against its own "
              "prevalence.", ""]
    sd = r.get("score_dynamics_test")
    if sd:
        L += [f"## Score dynamics of the flagged test vessels (saved model, threshold "
              f"{sd['threshold_score']:g})", "",
              "n_identities, n_flags and n_names are lifetime counts up to the as-of date "
              "(identities first seen on or before it), not 180-day window counts.", "",
              f"| class | flagged at cutoff | scoreable {sd['weeks']} w before | median abs score "
              f"change ({sd['weeks']} w before -> cutoff) | max | identity inputs unchanged "
              f"({sd['weeks']} w before vs cutoff) | "
              "identity share of above-average decision: median (min-max), n | flagged by GFW "
              "type |",
              "|---|---|---|---|---|---|---|---|"]
        for cls in ("positives", "controls"):
            d = sd[cls]
            L.append(f"| {cls} | {d['n_flagged_at_cutoff']} | {d['n_scoreable_at_weeks']} | "
                     f"{_f(d['abs_score_change_median'], 1)} | {_f(d['abs_score_change_max'], 1)}"
                     f" | {d['n_identity_inputs_unchanged']}/{d['n_flagged_at_cutoff']} | "
                     f"{_f(d['identity_share_median'], 2)} ({_f(d['identity_share_min'], 2)}-"
                     f"{_f(d['identity_share_max'], 2)}), n={d['n_with_positive_total']} | "
                     + ", ".join(f"{k} {v}" for k, v in d.get("flagged_by_type", {}).items())
                     + " |")
        L += ["", f"Share = {sd['share_definition']}. The lead in weeks is capped at "
              f"{sd['weeks']} by the evaluation design.", ""]
    pt = r.get("permutation_test")
    if pt:
        L += ["## Permutation test (saved model)", "",
              f"{pt['method']}; {pt['n_perm']} permutations. Real test PR-AUC "
              f"{_f(pt['real_test_pr_auc'])}; permuted mean {_f(pt['perm_mean'])}, 95th "
              f"percentile {_f(pt['perm_q95'])}, max {_f(pt['perm_max'])}; "
              f"{pt['n_perm_ge_real']} permutations >= real; p = {_f(pt['p_value'], 4)}.", ""]
    cs = r.get("class_stats_train")
    if cs:
        P, Cn = cs["positives"], cs["controls"]
        L += ["## Train rows per class: median / mean of every raw feature and input", "",
              "Shows the selection effect of the control sampling (controls are frequent Black "
              "Sea visitors by construction).", "",
              f"| feature | positives (n={P['n']}) median | mean | controls (n={Cn['n']}) median "
              "| mean |", "|---|---|---|---|---|"]
        for k in P["stats"]:
            a, b = P["stats"][k], Cn["stats"][k]
            L.append(f"| {k} | {_f(a['median'], 2)} | {_f(a['mean'], 2)} | "
                     f"{_f(b['median'], 2)} | {_f(b['mean'], 2)} |")
        L.append("")
    if "boosting_comparison" in r:
        L += [f"Boosting comparison (train-time validation only): {r['boosting_comparison']}",
              ""]
    L += ["## Leak smoke check", "",
          f"Active: stop if test PR-AUC > {E.LEAK_AP} or one feature alone has AUC > "
          f"{E.LEAK_SINGLE_AUC}, or a stored event ends after its cutoff. Warnings: "
          f"{len(r.get('leak_warnings') or [])}.", ""]
    if r.get("leak_warnings"):
        L += ["## POSSIBLE LEAKAGE, STOP AND INSPECT", ""] + [f"- {w}" for w in r["leak_warnings"]]
    L += ["", "## Parameters", "", "```", json.dumps(r["params"], indent=1, default=str), "```"]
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
    ap.add_argument("--feature-set", default=F.DEFAULT_FEATURE_SET, choices=sorted(F.FEATURE_SETS))
    ap.add_argument("--exclude-features", default="",
                    help="comma-separated model inputs to leave out of the saved model")
    ap.add_argument("--n-perm", type=int, default=N_PERM)
    ap.add_argument("--only-types", default="",
                    help="comma-separated GFW types: keep only vessels of these types, both "
                         "classes, before the split (default: off)")
    ap.add_argument("--sensitivity-types", default=",".join(DEFAULT_SENSITIVITY_TYPES),
                    help="comma-separated GFW types for the sensitivity run written to "
                         "<out-dir>/sens_<abbrev>/ and summarised in the report; '' = none. "
                         "Ignored with --only-types.")
    a = ap.parse_args(argv)
    only = tuple(x.strip().upper() for x in a.only_types.split(",") if x.strip())
    sens = tuple(x.strip().upper() for x in a.sensitivity_types.split(",") if x.strip())
    excl = tuple(x.strip() for x in a.exclude_features.split(",") if x.strip())
    try:
        F.feature_names(a.feature_set, excl)
    except ValueError as exc:
        print(f"ERROR: {exc}")
        return 2
    try:
        code, rep = run(a.dataset_dir, a.out_dir, window_days=a.window,
                        split_date=date.fromisoformat(a.split_date), min_ais_days=a.min_ais_days,
                        C=a.C, threshold=a.threshold, seed=a.seed, feature_set=a.feature_set,
                        exclude=excl, n_perm=a.n_perm, only_types=only,
                        sensitivity_types=() if only else sens)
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
    print(f"feature set: {rep['feature_set']} ({len(rep['features_used'])} inputs)")
    for side in ("test", "train_reference"):
        for which in ("model", "baseline"):
            m = rep["metrics"][side][which]
            print(f"{side:16s} {which:8s} n={m['n']:4d} pos={m['n_positive']:3d} "
                  f"PR-AUC={_f(m['pr_auc'])}")
    for s, c in rep.get("feature_set_comparison", {}).items():
        if "test" in c:
            print(f"  set {s:17s} test PR-AUC={_ci(c['test'])}")
    if rep.get("permutation_test"):
        print(f"permutation p = {rep['permutation_test']['p_value']:.4f}")
    for s in rep.get("sensitivity") or []:
        if s.get("error"):
            print(f"sensitivity only {s['only_types']}: {s['error']}")
        else:
            print(f"sensitivity only {','.join(s['only_types'])}: test n={s['n_test']} "
                  f"pos={s['n_test_positive']} prevalence={_f(s['prevalence'])} "
                  f"PR-AUC={_f(s['pr_auc'])} p={_f(s['permutation_p'], 4)} -> {s['out_dir']}/")
    print(rep.get("summary_sentence", ""))
    if rep["leak_warnings"]:
        print("!!! POSSIBLE LEAKAGE, STOP AND INSPECT !!!")
        for w in rep["leak_warnings"]:
            print("  -", w)
    print(f"Wrote {Path(a.out_dir) / 'model.json'} and report.json / report.md")
    print(ATTRIBUTION)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
