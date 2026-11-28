"""Evaluation of the risk score: PR-AUC, precision/recall@k, bootstrap interval, early warning
and a leakage smoke check. Plain accuracy is deliberately not reported: with few sanctioned
vessels among many comparison vessels it rewards "nobody is suspicious".

Caveat (positive-unlabeled): a comparison vessel that was never listed is not proven clean, so
every precision measured here is a lower bound.
"""
from __future__ import annotations

import statistics
from datetime import timedelta
from typing import Callable, Iterable, Sequence

import numpy as np

from .features import (MODEL_FEATURES, STATUS_NO_REGION, STATUS_OK, FeatureResult, as_instant,
                       vector)

DEFAULT_KS = (10, 25, 50)
DEFAULT_OFFSETS_WEEKS = (0, 1, 2, 4, 8, 12, 26)
DEFAULT_THRESHOLD_SCORE = 90.0  # = 10 % of TRAIN controls above it, by the calibration; provisional
LEAK_AP = 0.95
LEAK_SINGLE_AUC = 0.98
N_BOOT = 1000


def average_precision(y: Sequence[int], s: Sequence[float]) -> float | None:
    from sklearn.metrics import average_precision_score
    y = np.asarray(y, dtype=int)
    if y.sum() == 0:
        return None
    return float(average_precision_score(y, np.asarray(s, dtype=float)))


def _ranked(y, s):
    y = np.asarray(y, dtype=int)
    s = np.asarray(s, dtype=float)
    order = np.argsort(-s, kind="stable")
    return y[order]


def precision_at_k(y, s, k: int) -> float | None:
    if k <= 0 or len(y) == 0:
        return None
    r = _ranked(y, s)[:k]
    return float(r.sum() / len(r))


def recall_at_k(y, s, k: int) -> float | None:
    y = np.asarray(y, dtype=int)
    if k <= 0 or y.sum() == 0:
        return None
    return float(_ranked(y, s)[:k].sum() / y.sum())


def metrics(y, s, ks: Iterable[int] = DEFAULT_KS) -> dict:
    y = np.asarray(y, dtype=int)
    ks = sorted({int(k) for k in ks if int(k) > 0} | ({int(y.sum())} if y.sum() else set()))
    return {
        "n": int(len(y)), "n_positive": int(y.sum()),
        "pr_auc": average_precision(y, s),
        "prevalence": float(y.mean()) if len(y) else None,  # AP of a random ranking
        "at_k": {str(k): {"precision": precision_at_k(y, s, k), "recall": recall_at_k(y, s, k),
                          "k_exceeds_n": k > len(y)} for k in ks},
    }


def bootstrap_ap(y, s, n_boot: int = N_BOOT, seed: int = 0, level: float = 0.95) -> dict | None:
    """Percentile interval of PR-AUC, resampling vessels with replacement."""
    y = np.asarray(y, dtype=int)
    s = np.asarray(s, dtype=float)
    if y.sum() == 0 or y.sum() == len(y):
        return None
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(y), len(y))
        if 0 < y[idx].sum() < len(idx):
            vals.append(average_precision(y[idx], s[idx]))
    if not vals:
        return None
    a = (1 - level) / 2
    return {"low": float(np.quantile(vals, a)), "high": float(np.quantile(vals, 1 - a)),
            "n_boot_used": len(vals), "level": level}


def single_feature_auc(X, y, names: Sequence[str] = MODEL_FEATURES) -> dict:
    """ROC-AUC of each feature alone, folded so 0.5 = useless and 1.0 = perfect separation."""
    from sklearn.metrics import roc_auc_score
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=int)
    if len(set(y.tolist())) < 2:
        return {}
    out = {}
    for j, n in enumerate(names):
        a = float(roc_auc_score(y, X[:, j]))
        out[n] = max(a, 1 - a)
    return out


def leak_check(test_ap: float | None, feature_aucs: dict) -> list[str]:
    """Warnings that mean "possible leakage, stop and inspect"."""
    warn = []
    if test_ap is not None and test_ap > LEAK_AP:
        warn.append(f"test PR-AUC {test_ap:.3f} > {LEAK_AP}")
    for n, a in feature_aucs.items():
        if a > LEAK_SINGLE_AUC:
            warn.append(f"feature {n} alone separates the classes (AUC {a:.3f} > {LEAK_SINGLE_AUC})")
    return warn


def eligibility(fr: FeatureResult) -> str:
    """Same entry rule as training and scoring: in region first, then enough AIS days."""
    if fr.n_events_in_region == 0:
        return STATUS_NO_REGION
    return fr.status


def early_warning(
    positives: Sequence, controls: Sequence,
    featurize: Callable[[object, object], FeatureResult],
    score_fn: Callable[[np.ndarray], np.ndarray],
    cutoff_of: Callable[[object], object],
    cohort_of: Callable[[object], str],
    offsets_weeks: Sequence[int] = DEFAULT_OFFSETS_WEEKS,
    threshold: float = DEFAULT_THRESHOLD_SCORE,
    names: Sequence[str] = MODEL_FEATURES,
) -> dict:
    """Score each test positive at as-of = cutoff - w weeks (each time only the window before
    that as-of), with the threshold frozen from train. Controls of the same cohort are scored at
    the same as-of to give the positive's rank among them. Vessels with insufficient data at an
    as-of count as "not above" and are reported as such."""
    cache: dict = {}

    def scored(rec, asof):
        key = (id(rec), asof)
        if key not in cache:
            fr = featurize(rec, asof)
            st = eligibility(fr)
            sc = float(score_fn(np.asarray([vector(fr, names)]))[0]) if st == STATUS_OK else None
            cache[key] = (st, sc)
        return cache[key]

    def covers(rec, asof):
        fe = getattr(rec, "fetch_end", None)
        return fe is None or as_instant(fe) >= asof

    per = []
    for p in positives:
        cut = as_instant(cutoff_of(p))
        rows = []
        for w in sorted(set(offsets_weeks)):
            asof = cut - timedelta(weeks=w)
            st, sc = scored(p, asof)
            if st != STATUS_OK:
                rows.append({"weeks_before": w, "status": st, "above": False})
                continue
            ctrl_scores = []
            for c in controls:
                if cohort_of(c) != cohort_of(p) or not covers(c, asof):
                    continue
                cst, csc = scored(c, asof)
                if cst == STATUS_OK:
                    ctrl_scores.append(csc)
            share_below = (sum(1 for v in ctrl_scores if v < sc) / len(ctrl_scores)
                           if ctrl_scores else None)
            rows.append({"weeks_before": w, "status": STATUS_OK, "score": sc,
                         "above": sc >= threshold, "n_controls_scored": len(ctrl_scores),
                         "share_test_controls_below": share_below})
        above = [r["weeks_before"] for r in rows if r["above"]]
        contiguous = 0
        for r in rows:  # rows are sorted by weeks_before ascending (0 = cutoff)
            if not r["above"]:
                break
            contiguous = r["weeks_before"]
        per.append({"id": getattr(p, "imo", None), "cohort": cohort_of(p),
                    "above_at_cutoff": bool(rows and rows[0]["weeks_before"] == 0
                                            and rows[0]["above"]),
                    "earliest_weeks_above": max(above) if above else None,
                    "contiguous_weeks_above": contiguous if rows and rows[0]["above"] else None,
                    "rows": rows})
    lead = [x["earliest_weeks_above"] for x in per if x["earliest_weeks_above"] is not None]
    dist = {str(w): sum(1 for v in lead if v == w) for w in sorted(set(offsets_weeks))}
    return {
        "threshold_score": threshold, "offsets_weeks": sorted(set(offsets_weeks)),
        "n_positives": len(per),
        "n_above_at_cutoff": sum(1 for x in per if x["above_at_cutoff"]),
        "n_ever_above": len(lead),
        "median_weeks_earliest": statistics.median(lead) if lead else None,
        "distribution_earliest_weeks": dist,
        "vessels": per,
    }
