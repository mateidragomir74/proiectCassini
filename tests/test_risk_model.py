"""Model, calibration, explanation, JSON round-trip, metrics and leak check (synthetic only)."""
from datetime import timedelta

import numpy as np
import pytest

from shadowaudit.risk import evaluate as E
from shadowaudit.risk import features as F
from shadowaudit.risk import model as M
from test_risk_synth import dt, ev, ident, synth_imo

NF = len(F.MODEL_FEATURES)


def toy(seed=0, n=200):
    rng = np.random.default_rng(seed)
    y = (rng.random(n) < 0.2).astype(int)
    X = rng.gamma(2.0, 1.0, size=(n, NF))
    X[:, 0] += y * rng.gamma(2.0, 1.0, size=n)  # gaps_per30 a bit higher for positives
    X[:, F.MODEL_FEATURES.index("share_port_visits_ru")] = rng.random(n)
    return X, y


def test_score_monotonic_and_bounded():
    X, y = toy()
    m = M.fit(X, y)
    d = np.linspace(-20, 20, 400)
    s = M.percentile_score(d, np.asarray(m.control_decisions))
    assert np.all(np.diff(s) >= 0) and s.min() >= 0 and s.max() <= 100
    assert s[0] == 0 and s[-1] == 100
    sc = m.score(X)
    assert np.all((sc >= 0) & (sc <= 100))
    # ordering of scores follows ordering of decision values
    order = np.argsort(m.decision(X))
    assert np.all(np.diff(sc[order]) >= 0)


def test_calibration_is_train_controls_percentile():
    X, y = toy()
    m = M.fit(X, y)
    sc = m.score(X[y == 0])
    assert np.mean(sc >= 90) == pytest.approx(0.10, abs=0.02)


def test_json_round_trip(tmp_path):
    X, y = toy()
    m = M.fit(X, y, meta={"split_date": "2026-01-01"})
    p = m.save(tmp_path / "model.json")
    m2 = M.RiskModel.load(p)
    assert np.allclose(m.decision(X), m2.decision(X))
    assert np.allclose(m.score(X), m2.score(X))
    assert np.allclose(m.baseline_score(X), m2.baseline_score(X))
    assert m2.meta["split_date"] == "2026-01-01"
    assert "pickle" not in p.read_text(encoding="utf-8")


def test_constant_feature_does_not_break_fit():
    X, y = toy()
    X[:, 3] = 0.0
    m = M.fit(X, y)
    assert np.all(np.isfinite(m.decision(X)))


def test_explanation_top_feature_on_constructed_case():
    names = list(F.MODEL_FEATURES)
    coef = [0.0] * NF
    coef[names.index("gaps_per30")] = 2.0
    coef[names.index("loitering_per30")] = 0.5
    coef[names.index("n_flags")] = -1.0
    m = M.RiskModel(feature_names=names, mean=[0.0] * NF, std=[1.0] * NF, coef=coef,
                    intercept=0.0, control_decisions=[-1.0, 0.0, 1.0],
                    baseline_control_values=[0.0, 1.0])
    imo = synth_imo(5)
    cut = dt(2025, 6, 1)
    ids = [ident("a", imo, cut - timedelta(days=400))]
    evs = [ev(f"g{i}", "gap", cut - timedelta(days=5 + 10 * i),
              cut - timedelta(days=5 + 10 * i) + timedelta(hours=1), duration=310 / 7)
           for i in range(7)]
    evs.append(ev("l1", "loitering", cut - timedelta(days=3), cut - timedelta(days=2)))
    fr = F.build(F.window_events(evs, cut), ids, cut)
    ex = M.explain(m, fr)
    assert ex["reasons"][0]["feature"] == "gaps_per30"
    assert ex["reasons"][0]["text"] == "7 AIS gaps, 310 h in total, in 180 days"
    assert [r["feature"] for r in ex["reasons"]] == ["gaps_per30", "loitering_per30"]  # no negatives
    assert ex["basis"]["radar_passes"] == 0 and ex["basis"]["events_used"] == 8


def test_zero_input_is_never_a_reason_even_with_negative_coefficient():
    names = list(F.MODEL_FEATURES)
    coef = [0.0] * NF
    coef[names.index("gaps_per30")] = -2.0  # more gaps lowers the score, so 0 gaps "raises" it
    mean = [0.0] * NF
    mean[names.index("gaps_per30")] = 1.0
    m = M.RiskModel(feature_names=names, mean=mean, std=[1.0] * NF, coef=coef,
                    intercept=0.0, control_decisions=[-1.0, 0.0, 1.0],
                    baseline_control_values=[0.0, 1.0])
    cut = dt(2025, 6, 1)
    ids = [ident("a", synth_imo(6), cut - timedelta(days=400))]
    evs = [ev("l1", "loitering", cut - timedelta(days=3), cut - timedelta(days=2))]
    fr = F.build(F.window_events(evs, cut), ids, cut)
    assert fr.raw["n_gaps"] == 0
    contrib = m.contributions([fr.inputs[n] for n in names])
    assert contrib["gaps_per30"] > 0  # the raw maths says it is positive
    ex = M.explain(m, fr)
    assert ex["reasons"] == []
    assert "No input" in ex["reasons_note"]


def test_metrics_edge_cases():
    y = [1, 0, 0, 1, 0]
    s = [0.9, 0.8, 0.1, 0.7, 0.2]
    m = E.metrics(y, s, ks=(1, 10))
    assert m["at_k"]["1"]["precision"] == 1.0
    assert m["at_k"]["10"]["k_exceeds_n"] is True and m["at_k"]["10"]["recall"] == 1.0
    assert "2" in m["at_k"]  # k = number of positives always included
    assert "accuracy" not in m
    z = E.metrics([0, 0], [0.1, 0.2])
    assert z["pr_auc"] is None
    assert E.bootstrap_ap([0, 0], [0.1, 0.2]) is None


def test_bootstrap_interval_contains_point():
    X, y = toy(1, 300)
    s = M.fit(X, y).decision(X)
    ci = E.bootstrap_ap(y, s, n_boot=200)
    ap = E.average_precision(y, s)
    assert ci["low"] <= ap <= ci["high"]


def test_leak_warning_on_planted_feature():
    X, y = toy()
    assert not E.leak_check(None, E.single_feature_auc(X, y))
    X[:, 5] = y * 10.0  # perfectly separating
    w = E.leak_check(None, E.single_feature_auc(X, y))
    assert any(F.MODEL_FEATURES[5] in x for x in w)
    Xr = X.copy()
    Xr[:, 5] = (1 - y) * 10.0  # inverted is just as suspicious
    assert E.leak_check(None, E.single_feature_auc(Xr, y))
    assert E.leak_check(0.97, {})


def test_compare_boosting_is_report_only():
    X, y = toy(2, 300)
    r = M.compare_boosting(X, y)
    assert r["saved_model"] == "logistic" and "val_ap_boosting" in r


def test_early_warning_uses_frozen_threshold():
    class R:
        def __init__(self, imo, cohort, cutoff, lead_weeks):
            self.imo, self.cohort, self.cutoff, self.lead = imo, cohort, cutoff, lead_weeks

    cut = dt(2026, 3, 1)

    def featurize(rec, asof):
        weeks = round((rec.cutoff - asof).days / 7)
        val = 10.0 if weeks <= rec.lead else 0.0
        return F.FeatureResult(asof=asof, window_days=180, raw={}, ais_days=180.0,
                               inputs={n: val for n in F.MODEL_FEATURES}, n_events_in_region=1)

    score_fn = lambda X: np.where(np.asarray(X)[:, 0] > 5, 95.0, 10.0)  # noqa: E731
    pos = [R(synth_imo(1), "P3", cut, 8), R(synth_imo(2), "P3", cut, -1)]
    ctl = [R(synth_imo(3), "P3", cut, -1)]
    out = E.early_warning(pos, ctl, featurize, score_fn, lambda r: r.cutoff, lambda r: r.cohort)
    assert out["n_above_at_cutoff"] == 1 and out["n_ever_above"] == 1
    assert out["vessels"][0]["earliest_weeks_above"] == 8
    assert out["vessels"][0]["contiguous_weeks_above"] == 8
    assert out["vessels"][1]["earliest_weeks_above"] is None


def test_early_warning_skips_controls_not_in_region():
    class R:
        def __init__(self, imo, region_from_weeks, val):
            self.imo, self.cohort, self.cutoff = imo, "P3", dt(2026, 3, 1)
            self.region_from, self.val = region_from_weeks, val

    def featurize(rec, asof):
        weeks = round((rec.cutoff - asof).days / 7)
        return F.FeatureResult(asof=asof, window_days=180, raw={}, ais_days=180.0,
                               inputs={n: rec.val for n in F.MODEL_FEATURES},
                               n_events_in_region=1 if weeks <= rec.region_from else 0)

    score_fn = lambda X: np.asarray(X)[:, 0] * 10  # noqa: E731
    pos = [R(synth_imo(1), 26, 5.0)]
    ctl = [R(synth_imo(2), 26, 9.0), R(synth_imo(3), 4, 1.0)]  # 2nd leaves the region before T-4
    out = E.early_warning(pos, ctl, featurize, score_fn, lambda r: r.cutoff, lambda r: r.cohort,
                          offsets_weeks=(0, 26), threshold=99)
    rows = {r["weeks_before"]: r for r in out["vessels"][0]["rows"]}
    assert rows[0]["n_controls_scored"] == 2 and rows[0]["share_test_controls_below"] == 0.5
    assert rows[26]["n_controls_scored"] == 1 and rows[26]["share_test_controls_below"] == 0.0
    out2 = E.early_warning([R(synth_imo(4), 0, 5.0)], ctl, featurize, score_fn,
                           lambda r: r.cutoff, lambda r: r.cohort, offsets_weeks=(0, 26))
    assert out2["vessels"][0]["rows"][1]["status"] == F.STATUS_NO_REGION
