"""Tie-safe ranking metrics, early warning with controls, feature sets and sanity checks
(synthetic only)."""
import json
from datetime import timedelta

import numpy as np
import pytest

from shadowaudit.risk import dataset as D
from shadowaudit.risk import evaluate as E
from shadowaudit.risk import features as F
from shadowaudit.risk import model as M
from shadowaudit.risk import train as T
from test_risk_synth import dt, ev, synth_dataset, synth_imo


def _all_metrics(y, s):
    m = E.metrics(y, s, ks=(1, 3, 5, 10, 25))
    m["ci"] = E.bootstrap_ap(y, s, n_boot=100, seed=3)
    return m


def test_ranking_metrics_do_not_depend_on_row_order():
    rng = np.random.default_rng(0)
    y = (rng.random(60) < 0.25).astype(int)
    s = rng.integers(0, 4, 60).astype(float)  # heavy ties
    ref = _all_metrics(y, s)
    for _ in range(10):
        p = rng.permutation(len(y))
        assert _all_metrics(y[p], s[p]) == ref


def test_constant_score_gives_prevalence_at_every_k():
    y = np.array([1] * 25 + [0] * 119)  # positives first, as in the stored arrays
    s = np.zeros(len(y))
    m = E.metrics(y, s, ks=(10, 25, 50))
    prev = 25 / 144
    for k in ("10", "25", "50"):
        assert m["at_k"][k]["precision"] == pytest.approx(prev)
    assert m["at_k"]["25"]["recall"] == pytest.approx(25 * prev / 25)
    assert m["pr_auc"] == pytest.approx(prev)


def test_expected_precision_on_a_straddling_tie():
    # top group {1.0}: 1 pos; next group {0.5} x 4 with 2 pos straddles k=3
    y = [1, 1, 0, 1, 0, 0]
    s = [1.0, 0.5, 0.5, 0.5, 0.5, 0.0]
    assert E.expected_hits_at_k(y, s, 3) == pytest.approx(1 + 2 * 2 / 4)
    assert E.precision_at_k(y, s, 3) == pytest.approx(2 / 3)
    assert E.recall_at_k(y, s, 3) == pytest.approx(2 / 3)
    assert E.precision_at_k(y, s, 10) == pytest.approx(3 / 6)  # k > n: denominator n


def test_lead_summary_first_vs_sustained():
    offs = list(range(0, 27))
    # above at 0-3, not at 4, above again 10-12
    s = [(w, 95.0 if (w <= 3 or 10 <= w <= 12) else 10.0) for w in offs]
    r = E.lead_summary(s, offs, 90)
    assert r["above_at_cutoff"] and r["first_above_weeks"] == 12 and r["sustained_weeks"] == 3
    # unscoreable week breaks the streak
    s2 = [(w, None if w == 2 else 95.0) for w in offs]
    assert E.lead_summary(s2, offs, 90)["sustained_weeks"] == 1
    # not above at cutoff: no sustained lead, but first above exists
    s3 = [(w, 95.0 if w == 5 else 10.0) for w in offs]
    r3 = E.lead_summary(s3, offs, 90)
    assert r3["sustained_weeks"] is None and r3["first_above_weeks"] == 5
    assert E._bracket(12, [0, 1, 2, 4, 8, 12, 26]) == "[12, 26)"
    assert E._bracket(26, offs) == ">= 26"


def test_early_warning_counts_controls_at_every_threshold():
    class R:
        def __init__(self, imo, val):
            self.imo, self.cohort, self.cutoff, self.val = imo, "P3", dt(2026, 3, 1), val

    def featurize(rec, asof):
        return F.FeatureResult(asof=asof, window_days=180, raw={}, ais_days=180.0,
                               inputs={n: rec.val for n in F.MODEL_FEATURES}, n_events_in_region=1)

    score_fn = lambda X: np.asarray(X)[:, 0]  # noqa: E731  score = value
    pos = [R(synth_imo(1), 96.0), R(synth_imo(2), 85.0)]
    ctl = [R(synth_imo(3), 92.0), R(synth_imo(4), 50.0), R(synth_imo(5), 81.0)]
    out = E.early_warning(pos, ctl, featurize, score_fn, lambda r: r.cutoff, lambda r: r.cohort)
    bt = out["by_threshold"]
    assert set(bt) == {"80", "90", "95"}
    assert bt["90"]["positives"]["n_above_at_cutoff"] == 1
    assert bt["90"]["controls"]["n_above_at_cutoff"] == 1 and bt["90"]["controls"]["n"] == 3
    assert bt["80"]["controls"]["n_ever_above"] == 2
    assert bt["95"]["controls"]["n_above_at_cutoff"] == 0
    assert bt["90"]["positives"]["sustained_weeks"]["median"] == 26
    assert bt["90"]["positives"]["sustained_weeks"]["n_censored_at_max_offset"] == 1
    # shuffling the vessels does not change anything
    out2 = E.early_warning(pos[::-1], ctl[::-1], featurize, score_fn, lambda r: r.cutoff,
                           lambda r: r.cohort)
    assert out2["by_threshold"] == bt
    row0 = out["vessels"][1]["rows"][0]  # 85 vs controls 92, 50, 81
    assert row0["share_test_controls_below"] == pytest.approx(2 / 3)
    assert row0["share_test_controls_tied"] == 0


def test_feature_sets_defined_once():
    assert F.FEATURE_SETS["all"] == F.MODEL_FEATURES
    nr = F.FEATURE_SETS["no_region_volume"]
    for n in F.REGION_VOLUME_FEATURES:
        assert n not in nr
    assert "share_port_visits_ru" in nr and "n_flags" in nr and "gaps_world_per30" in nr
    assert F.FEATURE_SETS["identity_only"] == ("n_identities", "n_flags", "n_names")
    assert all("world" in n for n in F.FEATURE_SETS["world_only"])
    assert F.DEFAULT_FEATURE_SET == "no_region_volume"
    assert F.feature_names("all", ["n_names"]) == tuple(n for n in F.MODEL_FEATURES
                                                        if n != "n_names")
    with pytest.raises(ValueError):
        F.feature_names("nope")
    with pytest.raises(ValueError):
        F.feature_names("all", ["not_a_feature"])


def test_identity_only_model_saves_set_and_scores_baseline(tmp_path):
    ds, recs = synth_dataset(tmp_path)
    code, rep = T.run(ds, tmp_path / "o", n_boot=20, n_perm=5, feature_set="identity_only",
                      compare_sets=False)
    m = M.RiskModel.load(tmp_path / "o" / "model.json")
    assert m.meta["feature_set"] == "identity_only"
    assert M.BASELINE_FEATURE not in m.feature_names
    assert rep["metrics"]["test"]["baseline"]["pr_auc"] is not None
    assert rep["early_warning"]["baseline"]["n_positives"] == 10


def test_cli_exclude_features_and_report_contents(tmp_path, capsys):
    ds, recs = synth_dataset(tmp_path)
    out = tmp_path / "o"
    code = T.main(["--dataset-dir", str(ds), "--out-dir", str(out), "--n-perm", "10",
                   "--exclude-features", "n_names,share_port_visits_ru"])
    assert code == 0, capsys.readouterr().out
    rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
    m = M.RiskModel.load(out / "model.json")
    assert m.meta["features_excluded"] == ["n_names", "share_port_visits_ru"]
    assert "n_names" not in m.feature_names
    assert set(rep["feature_set_comparison"]) == set(F.FEATURE_SETS)
    assert rep["permutation_test"]["n_perm"] == 10
    assert 0 < rep["permutation_test"]["p_value"] <= 1
    assert set(rep["per_cohort_test"]) == {"P3"}
    assert rep["class_stats_train"]["positives"]["n"] == 20
    assert rep["no_future_scan"]["events_ending_after_cutoff"] == 0
    assert rep["no_future_scan"]["events_checked"] > 0
    assert rep["summary_sentence"].startswith("Of the 10 vessels sanctioned in 2026")
    md = (out / "report.md").read_text(encoding="utf-8")
    for s in ("Feature-set comparison", "Permutation test", "Per-cohort", "sustained",
              "No-future scan", "Powered by Global Fishing Watch"):
        assert s in md
    assert T.main(["--dataset-dir", str(ds), "--out-dir", str(out),
                   "--exclude-features", "bogus"]) == 2


def test_stored_future_event_is_flagged(tmp_path):
    ds, recs = synth_dataset(tmp_path)
    man, recs = D.load_dataset(ds)
    r = recs[0]
    t1 = r.cutoff_instant
    r.events.append(ev("late", "gap", t1 - timedelta(hours=2), t1 + timedelta(hours=5)))
    D.save_records(ds, recs, man)
    code, rep = T.run(ds, tmp_path / "o", n_boot=20, n_perm=0, compare_sets=False)
    assert rep["no_future_scan"]["events_ending_after_cutoff"] == 1
    assert code == 3 and any("after" in w for w in rep["leak_warnings"])
