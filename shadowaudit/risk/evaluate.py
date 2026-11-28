"""Evaluation of the risk score: PR-AUC, precision/recall@k, bootstrap interval, early warning
and a leakage smoke check. Plain accuracy is deliberately not reported: with few sanctioned
vessels among many comparison vessels it rewards "nobody is suspicious".

Caveat (positive-unlabeled): a comparison vessel that was never listed is not proven clean, so
every precision measured here is a lower bound.
"""
from __future__ import annotations

import re
import statistics
from datetime import timedelta
from typing import Callable, Iterable, Sequence

import numpy as np

from .features import (MODEL_FEATURES, STATUS_NO_REGION, STATUS_OK, FeatureResult, as_instant,
                       vector)

DEFAULT_KS = (10, 25, 50)
DEFAULT_OFFSETS_WEEKS = tuple(range(0, 27))  # every week, cutoff to cutoff - 26 w
EXTRA_THRESHOLDS = (80.0, 95.0)  # frozen alongside the main one, reported too
DEFAULT_THRESHOLD_SCORE = 90.0  # = 10 % of TRAIN controls above it, by the calibration; provisional
LEAK_AP = 0.95
LEAK_SINGLE_AUC = 0.98
N_BOOT = 1000


def average_precision(y: Sequence[int], s: Sequence[float]) -> float | None:
    """sklearn's AP. It steps once per DISTINCT score (a tied group enters as one block), so it
    does not depend on row order; a constant score gives exactly the prevalence."""
    from sklearn.metrics import average_precision_score
    y = np.asarray(y, dtype=int)
    if y.sum() == 0:
        return None
    return float(average_precision_score(y, np.asarray(s, dtype=float)))


def expected_hits_at_k(y, s, k: int) -> float:
    """Expected number of positives among the top ``k`` when rows with equal scores are put in
    random order (exact, no sampling): whole tied groups above the cut count fully, the group
    that straddles position k contributes slots_left x positives_in_group / group_size."""
    y = np.asarray(y, dtype=int)
    s = np.asarray(s, dtype=float)
    k = min(int(k), len(y))
    if k <= 0:
        return 0.0
    vals, inv = np.unique(-s, return_inverse=True)  # ascending -s = descending score
    size = np.bincount(inv, minlength=len(vals))
    pos = np.bincount(inv, weights=y, minlength=len(vals))
    hits, taken = 0.0, 0
    for g in range(len(vals)):
        if taken >= k:
            break
        take = min(int(size[g]), k - taken)
        hits += take * pos[g] / size[g]
        taken += take
    return float(hits)


def precision_at_k(y, s, k: int) -> float | None:
    """Expected precision@k under random order within ties; denominator min(k, n)."""
    if k <= 0 or len(y) == 0:
        return None
    return expected_hits_at_k(y, s, k) / min(int(k), len(y))


def recall_at_k(y, s, k: int) -> float | None:
    """Expected recall@k under random order within ties."""
    y = np.asarray(y, dtype=int)
    if k <= 0 or y.sum() == 0:
        return None
    return expected_hits_at_k(y, s, k) / float(y.sum())


def metrics(y, s, ks: Iterable[int] = DEFAULT_KS) -> dict:
    y = np.asarray(y, dtype=int)
    ks = sorted({int(k) for k in ks if int(k) > 0} | ({int(y.sum())} if y.sum() else set()))
    return {
        "n": int(len(y)), "n_positive": int(y.sum()),
        "pr_auc": average_precision(y, s),
        "prevalence": float(y.mean()) if len(y) else None,  # AP of a random ranking
        "at_k_basis": "expected value under random order within tied scores (exact)",
        "at_k": {str(k): {"precision": precision_at_k(y, s, k), "recall": recall_at_k(y, s, k),
                          "k_exceeds_n": k > len(y)} for k in ks},
    }


def _canonical(y, s):
    """Rows sorted by (score, label), so resampling sees the same input whatever order the
    rows came in."""
    y = np.asarray(y, dtype=int)
    s = np.asarray(s, dtype=float)
    o = np.lexsort((y, s))
    return y[o], s[o]


def bootstrap_ap(y, s, n_boot: int = N_BOOT, seed: int = 0, level: float = 0.95) -> dict | None:
    """Percentile interval of PR-AUC, resampling vessels with replacement (row-order free)."""
    y, s = _canonical(y, s)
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


def lead_summary(series: Sequence[Sequence], offsets: Sequence[int], threshold: float) -> dict:
    """Alert flags of one vessel at one threshold. ``series`` = [(weeks_before, score|None)]
    sorted by weeks_before ascending (0 = cutoff). A week where the vessel cannot be scored
    (no region event, too few AIS days) counts as NOT above and breaks a streak.

    first_above: the earliest checked as-of (largest weeks_before) at which it is above.
    sustained: the earliest checked as-of from which it stays above at EVERY later checked
    as-of up to the cutoff (None unless above at the cutoff). Both are lower ends of a bracket
    [w, next checked offset); at the largest offset the bracket is open (">= w", censored)."""
    above = {w: (sc is not None and sc >= threshold) for w, sc in series}
    ws = sorted(above)
    at_cut = bool(ws and ws[0] == 0 and above[0])
    first = max((w for w in ws if above[w]), default=None)
    sustained = None
    if at_cut:
        for w in ws:
            if not above[w]:
                break
            sustained = w
    return {"above_at_cutoff": at_cut, "first_above_weeks": first,
            "sustained_weeks": sustained, "ever_above": first is not None}


def _bracket(w: int | None, offsets: Sequence[int]) -> str | None:
    if w is None:
        return None
    later = [o for o in offsets if o > w]
    return f"[{w}, {later[0]})" if later else f">= {w}"


def _quantiles(vals: Sequence[float]) -> dict:
    if not vals:
        return {"median": None, "q1": None, "q3": None}
    v = np.asarray(sorted(vals), dtype=float)
    return {"median": float(statistics.median(v)), "q1": float(np.quantile(v, 0.25)),
            "q3": float(np.quantile(v, 0.75))}


def threshold_summary(pos_series: Sequence, ctl_series: Sequence, offsets: Sequence[int],
                      threshold: float) -> dict:
    offsets = sorted(set(offsets))
    P = [lead_summary(s, offsets, threshold) for s in pos_series]
    Cn = [lead_summary(s, offsets, threshold) for s in ctl_series]
    top = offsets[-1] if offsets else None

    def side(rows):
        sus = [r["sustained_weeks"] for r in rows if r["sustained_weeks"] is not None]
        first = [r["first_above_weeks"] for r in rows if r["first_above_weeks"] is not None]
        brackets = {}
        for w in sus:
            b = _bracket(w, offsets)
            brackets[b] = brackets.get(b, 0) + 1
        fb = {}
        for w in first:
            b = _bracket(w, offsets)
            fb[b] = fb.get(b, 0) + 1
        def order(d):
            return dict(sorted(d.items(), key=lambda kv: int(re.search(r"\d+", kv[0]).group())))

        return {
            "n": len(rows),
            "n_above_at_cutoff": sum(r["above_at_cutoff"] for r in rows),
            "n_ever_above": sum(r["ever_above"] for r in rows),
            "sustained_weeks": {**_quantiles(sus), "n": len(sus),
                                "n_censored_at_max_offset": sum(1 for w in sus if w == top)},
            "sustained_brackets": order(brackets),
            "first_above_weeks": {**_quantiles(first), "n": len(first),
                                  "n_censored_at_max_offset": sum(1 for w in first if w == top)},
            "first_above_brackets": order(fb),
        }

    return {"threshold_score": threshold, "positives": side(P), "controls": side(Cn),
            "per_positive": P}


def early_warning(
    positives: Sequence, controls: Sequence,
    featurize: Callable[[object, object], FeatureResult],
    score_fn: Callable[[np.ndarray], np.ndarray],
    cutoff_of: Callable[[object], object],
    cohort_of: Callable[[object], str],
    offsets_weeks: Sequence[int] = DEFAULT_OFFSETS_WEEKS,
    threshold: float = DEFAULT_THRESHOLD_SCORE,
    names: Sequence[str] = MODEL_FEATURES,
    extra_thresholds: Sequence[float] = EXTRA_THRESHOLDS,
) -> dict:
    """Score every test positive AND every test control at as-of = own cutoff - w weeks for
    each checked w (each time only the window before that as-of), with thresholds frozen from
    train. Controls use their cohort's cutoff. For positives the rank among same-cohort
    controls scored at the positive's own as-of is also given (strictly below, and ties).
    Vessels with insufficient data at an as-of count as "not above" and are reported as such.
    Nothing here depends on row order."""
    offsets = sorted(set(int(w) for w in offsets_weeks))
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

    def series(rec):
        cut = as_instant(cutoff_of(rec))
        out = []
        for w in offsets:
            st, sc = scored(rec, cut - timedelta(weeks=w))
            out.append((w, st, sc))
        return out

    per, pos_series = [], []
    for p in positives:
        cut = as_instant(cutoff_of(p))
        rows = []
        for w, st, sc in series(p):
            if st != STATUS_OK:
                rows.append({"weeks_before": w, "status": st, "above": False})
                continue
            asof = cut - timedelta(weeks=w)
            ctrl_scores = []
            for c in controls:
                if cohort_of(c) != cohort_of(p) or not covers(c, asof):
                    continue
                cst, csc = scored(c, asof)
                if cst == STATUS_OK:
                    ctrl_scores.append(csc)
            n = len(ctrl_scores)
            below = sum(1 for v in ctrl_scores if v < sc)
            ties = sum(1 for v in ctrl_scores if v == sc)
            rows.append({"weeks_before": w, "status": STATUS_OK, "score": sc,
                         "above": sc >= threshold, "n_controls_scored": n,
                         "share_test_controls_below": below / n if n else None,
                         "share_test_controls_tied": ties / n if n else None,
                         "midrank_share_below": (below + 0.5 * ties) / n if n else None})
        s = [(r["weeks_before"], r.get("score")) for r in rows]
        pos_series.append(s)
        ls = lead_summary(s, offsets, threshold)
        per.append({"id": getattr(p, "imo", None), "cohort": cohort_of(p),
                    "above_at_cutoff": ls["above_at_cutoff"],
                    "earliest_weeks_above": ls["first_above_weeks"],
                    "contiguous_weeks_above": ls["sustained_weeks"],
                    "rows": rows})
    ctl_out, ctl_series = [], []
    for c in controls:
        s = [(w, sc) for w, st, sc in series(c)]
        ctl_series.append(s)
        ctl_out.append({"id": getattr(c, "imo", None), "cohort": cohort_of(c),
                        "scores_by_week": {str(w): (None if sc is None else round(sc, 2))
                                           for w, sc in s}})
    thresholds = sorted({float(threshold), *(float(t) for t in extra_thresholds)})
    by_thr = {}
    for t in thresholds:
        ts = threshold_summary(pos_series, ctl_series, offsets, t)
        ts.pop("per_positive")
        by_thr[f"{t:g}"] = ts
    main = by_thr[f"{float(threshold):g}"]
    lead = [x["earliest_weeks_above"] for x in per if x["earliest_weeks_above"] is not None]
    return {
        "threshold_score": threshold, "offsets_weeks": offsets,
        "unscoreable_week_rule": "A week where the vessel cannot be scored counts as not above "
                                 "and breaks a sustained streak (positives and controls alike)",
        "n_positives": len(per), "n_controls": len(ctl_out),
        "n_above_at_cutoff": main["positives"]["n_above_at_cutoff"],
        "n_ever_above": main["positives"]["n_ever_above"],
        "median_weeks_earliest": statistics.median(lead) if lead else None,
        "by_threshold": by_thr,
        "vessels": per,
        "controls": ctl_out,
    }
