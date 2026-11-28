"""Risk model: logistic regression on standardised behaviour features, plus a baseline that ranks
by the worldwide AIS-gap rate (the in-region gap count is zero for every real vessel probed).

Everything here is fitted on the TRAIN cohorts only. Prediction runs from the stored numbers
(numpy), so a model loaded from JSON scores exactly like the one that was fitted. No pickle.

Score 0-100 (calibration): the percentile of a vessel's decision value within the decision values
of the TRAIN comparison vessels (controls). Score 90 = more suspicious than 90 % of the
comparison vessels seen in training. It is NOT a probability of being sanctioned.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Sequence

import numpy as np

from .features import MODEL_FEATURES, SHARE_FEATURES, FeatureResult

DEFAULT_C = 1.0  # provisional
RANDOM_STATE = 0
BASELINE_FEATURE = "gaps_world_per30"
BOOSTING_MARGIN = 0.05  # boosting replaces logistic only if validation AP is this much higher
SCHEMA = "shadowaudit.risk.model/1"


def transform(X: np.ndarray, names: Sequence[str] = MODEL_FEATURES) -> np.ndarray:
    """log1p on counts/hours/rates; shares stay as they are."""
    X = np.asarray(X, dtype=float).copy()
    for j, n in enumerate(names):
        if n not in SHARE_FEATURES:
            X[:, j] = np.log1p(np.clip(X[:, j], 0.0, None))
    return X


def percentile_score(values: np.ndarray, reference_sorted: np.ndarray) -> np.ndarray:
    """Share (0-100) of the reference strictly below each value. Monotonic, within 0-100."""
    ref = np.asarray(reference_sorted, dtype=float)
    v = np.atleast_1d(np.asarray(values, dtype=float))
    if ref.size == 0:
        raise ValueError("empty reference distribution")
    return 100.0 * np.searchsorted(ref, v, side="left") / ref.size


@dataclass
class RiskModel:
    feature_names: list
    mean: list
    std: list
    coef: list
    intercept: float
    control_decisions: list  # sorted decision values of the TRAIN controls (the calibration)
    baseline_feature: str = BASELINE_FEATURE
    baseline_control_values: list = field(default_factory=list)  # sorted, TRAIN controls
    params: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)  # dates, counts, funnel

    # -- prediction
    def standardised(self, X: np.ndarray) -> np.ndarray:
        Z = transform(np.atleast_2d(X), self.feature_names)
        return (Z - np.asarray(self.mean)) / np.asarray(self.std)

    def decision(self, X: np.ndarray) -> np.ndarray:
        return self.standardised(X) @ np.asarray(self.coef) + self.intercept

    def score(self, X: np.ndarray) -> np.ndarray:
        return percentile_score(self.decision(X), np.asarray(self.control_decisions))

    def baseline_score(self, X: np.ndarray) -> np.ndarray:
        """Baseline from a matrix over ``feature_names`` (needs the baseline column in it)."""
        j = self.feature_names.index(self.baseline_feature)
        return self.baseline_from_values(np.atleast_2d(X)[:, j])

    def baseline_from_values(self, values) -> np.ndarray:
        """Baseline from the raw baseline-feature values; works for every feature set."""
        return percentile_score(np.asarray(values, dtype=float),
                                np.asarray(self.baseline_control_values))

    def contributions(self, x: Sequence[float]) -> dict:
        z = self.standardised(np.asarray([x], dtype=float))[0]
        return {n: float(c * v) for n, c, v in zip(self.feature_names, self.coef, z)}

    # -- persistence
    def to_dict(self) -> dict:
        return {"schema": SCHEMA, **asdict(self)}

    def save(self, path: Path | str) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=1), encoding="utf-8")
        return path

    @classmethod
    def from_dict(cls, d: dict) -> "RiskModel":
        if d.get("schema") != SCHEMA:
            raise ValueError(f"not a risk model file (schema {d.get('schema')!r})")
        d = {k: v for k, v in d.items() if k != "schema"}
        return cls(**d)

    @classmethod
    def load(cls, path: Path | str) -> "RiskModel":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def fit(X: np.ndarray, y: np.ndarray, *, C: float = DEFAULT_C, random_state: int = RANDOM_STATE,
        names: Sequence[str] = MODEL_FEATURES, meta: dict | None = None,
        baseline_values: Sequence[float] | None = None) -> RiskModel:
    """Fit scaler, logistic regression and score calibration on TRAIN rows only.
    ``baseline_values`` (one per row) is needed when the baseline feature is not a model input
    (e.g. the ``identity_only`` set); otherwise it is read from its column."""
    from sklearn.linear_model import LogisticRegression

    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=int)
    if len(set(y.tolist())) < 2:
        raise ValueError("training needs both sanctioned and comparison vessels")
    Z = transform(X, names)
    mean = Z.mean(axis=0)
    std = Z.std(axis=0)
    std[std == 0] = 1.0  # a constant feature gets coefficient ~0 instead of a division by zero
    S = (Z - mean) / std
    lr = LogisticRegression(C=C, class_weight="balanced", max_iter=5000,  # default L2
                            random_state=random_state)
    lr.fit(S, y)
    dec = S @ lr.coef_[0] + lr.intercept_[0]
    if baseline_values is None:
        bv = X[:, list(names).index(BASELINE_FEATURE)]
    else:
        bv = np.asarray(baseline_values, dtype=float)
    return RiskModel(
        feature_names=list(names), mean=mean.tolist(), std=std.tolist(),
        coef=lr.coef_[0].tolist(), intercept=float(lr.intercept_[0]),
        control_decisions=sorted(dec[y == 0].tolist()),
        baseline_feature=BASELINE_FEATURE,
        baseline_control_values=sorted(bv[y == 0].tolist()),
        params={"C": C, "penalty": "l2", "class_weight": "balanced",
                "random_state": random_state, "transform": "log1p (shares unchanged)",
                "calibration": "percentile of decision value among TRAIN controls"},
        meta=dict(meta or {}),
    )


def compare_boosting(X: np.ndarray, y: np.ndarray, *, C: float = DEFAULT_C,
                     random_state: int = RANDOM_STATE, val_fraction: float = 0.25,
                     names: Sequence[str] = MODEL_FEATURES) -> dict:
    """Train-time comparison only: logistic vs HistGradientBoosting on a stratified validation
    split carved out of TRAIN. Never looks at test. Boosting cannot be saved without pickle and
    has no coefficients to explain, so even when it wins the saved model stays logistic and the
    report says so."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import average_precision_score
    from sklearn.model_selection import train_test_split

    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=int)
    if min(np.bincount(y, minlength=2)) < 4:
        return {"skipped": "too few vessels per class for a validation split"}
    Xa, Xb, ya, yb = train_test_split(X, y, test_size=val_fraction, stratify=y,
                                      random_state=random_state)
    if len(set(yb.tolist())) < 2 or len(set(ya.tolist())) < 2:
        return {"skipped": "validation split lacks a class"}
    lr = fit(Xa, ya, C=C, random_state=random_state, names=names,
             baseline_values=np.zeros(len(ya)))
    ap_lr = float(average_precision_score(yb, lr.decision(Xb)))
    hgb = HistGradientBoostingClassifier(random_state=random_state, class_weight="balanced")
    hgb.fit(transform(Xa, names), ya)
    ap_hgb = float(average_precision_score(yb, hgb.predict_proba(transform(Xb, names))[:, 1]))
    return {"val_ap_logistic": ap_lr, "val_ap_boosting": ap_hgb, "margin": BOOSTING_MARGIN,
            "boosting_wins_clearly": ap_hgb >= ap_lr + BOOSTING_MARGIN,
            "saved_model": "logistic", "n_val": int(len(yb))}


# ---------------------------------------------------------------- explanation

_TEXT = {
    "gaps_per30": "{n_gaps} AIS gaps, {gap_hours:.0f} h in total, in {window} days",
    "gap_hours_per30": "{n_gaps} AIS gaps, {gap_hours:.0f} h in total, in {window} days",
    "gaps_intentional_per30": "{n_gaps_intentional} AIS gaps flagged by GFW as likely "
                              "intentional, in {window} days",
    "max_gap_hours": "longest AIS gap {max_gap_hours:.0f} h",
    "loitering_per30": "{n_loitering} loitering events, {loitering_hours:.0f} h in total, "
                       "in {window} days",
    "loitering_hours_per30": "{n_loitering} loitering events, {loitering_hours:.0f} h in total, "
                             "in {window} days",
    "encounters_per30": "{n_encounters} encounters with other vessels in {window} days",
    "port_visits_per30": "{n_port_visits} port visits in {window} days",
    "port_visits_ru_per30": "{n_port_visits_ru} of {n_port_visits} port visits in Russian ports",
    "share_port_visits_ru": "{n_port_visits_ru} of {n_port_visits} port visits in Russian ports",
    "gaps_world_per30": "{n_gaps_world} AIS gaps anywhere in the world, {gap_hours_world:.0f} h "
                        "in total, in {window} days",
    "gap_hours_world_per30": "{n_gaps_world} AIS gaps anywhere in the world, "
                             "{gap_hours_world:.0f} h in total, in {window} days",
    "loitering_world_per30": "{n_loitering_world} loitering events anywhere in the world, "
                             "{loitering_hours_world:.0f} h in total, in {window} days",
    "loitering_hours_world_per30": "{n_loitering_world} loitering events anywhere in the world, "
                                   "{loitering_hours_world:.0f} h in total, in {window} days",
    "port_visits_ru_world_per30": "{n_port_visits_ru_world} of {n_port_visits_world} port visits "
                                  "worldwide in Russian ports, in {window} days",
    "n_identities": "{n_identities} AIS identities seen up to the as-of date",
    "n_flags": "{n_flags} flags seen up to the as-of date",
    "n_names": "{n_names} names seen up to the as-of date",
}


def explain(model: RiskModel, fr: FeatureResult, top: int = 3) -> dict:
    """Top positive contributions (coefficient x standardised value) in plain words with raw
    values, plus the basis of the score. An input whose value is 0 is never listed as a reason:
    a negative coefficient times a below-average value is positive, but "0 AIS gaps" did not
    raise the score."""
    x = [fr.inputs[n] for n in model.feature_names]
    contrib = model.contributions(x)
    reasons, seen = [], set()
    for name, c in sorted(contrib.items(), key=lambda kv: kv[1], reverse=True):
        if c <= 0 or len(reasons) >= top:
            break
        if not fr.inputs[name]:  # raw count is 0 (rates are count / AIS days)
            continue
        text = _TEXT[name].format(window=fr.window_days, **fr.raw)
        if text in seen:
            continue
        seen.add(text)
        reasons.append({"feature": name, "contribution": round(c, 3), "text": text})
    return {
        "reasons": reasons,
        "reasons_note": (None if reasons else
                         "No input with a non-zero value raised this score above the "
                         "comparison vessels."),
        "basis": {"ais_days": round(fr.ais_days, 1), "event_days": fr.event_days,
                  "events_used": len(fr.event_ids),
                  "radar_passes": fr.radar_passes, "window_days": fr.window_days,
                  "asof": fr.asof.strftime("%Y-%m-%d")},
    }


def level_words(score: float) -> str:
    """Plain words for a score; cut points are provisional."""
    if score >= 95:
        return "very high (top 5% vs. comparison vessels)"
    if score >= 90:
        return "high (top 10% vs. comparison vessels)"
    if score >= 75:
        return "elevated"
    return "not elevated"
