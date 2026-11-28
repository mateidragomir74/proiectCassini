"""Train/score CLIs, time+vessel split, train-only fitting, insufficient data (synthetic only)."""
import json
from datetime import date, timedelta

import numpy as np
import pytest

from shadowaudit.ais import imo as imo_mod
from shadowaudit.risk import dataset as D
from shadowaudit.risk import features as F
from shadowaudit.risk import gfw
from shadowaudit.risk import model as M
from shadowaudit.risk import score as S
from shadowaudit.risk import train as T
from test_risk_synth import COHORTS, dt, ev, ident, synth_dataset, synth_imo, synth_record

import random


def test_train_exit_2_without_dataset(tmp_path, monkeypatch, capsys):
    def boom(*a, **k):
        raise AssertionError("train must not touch GFW or the token")

    monkeypatch.setattr(gfw, "GFW", boom)
    monkeypatch.setattr(gfw, "load_token", boom)
    code = T.main(["--dataset-dir", str(tmp_path / "none"), "--out-dir", str(tmp_path / "o")])
    out = capsys.readouterr().out
    assert code == 2
    assert "token" in out and "probe" in out and "dataset" in out
    assert not (tmp_path / "o").exists()


def insufficient_record():
    rng = random.Random(1)
    r = synth_record(900, "positive", "P1", COHORTS["P1"], rng, ais_days_back=10)
    return r


def test_end_to_end_synthetic(tmp_path, capsys):
    ds, recs = synth_dataset(tmp_path, extra=[insufficient_record()])
    out = tmp_path / "out"
    code = T.main(["--dataset-dir", str(ds), "--out-dir", str(out)])
    text = capsys.readouterr().out
    assert code == 0, text
    assert "SYNTHETIC" in text and "Powered by Global Fishing Watch" in text
    rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
    md = (out / "report.md").read_text(encoding="utf-8")
    assert "Powered by Global Fishing Watch" in md and "SYNTHETIC" in md
    f = rep["funnel"]
    assert f["positive"]["insufficient_data"] == 1
    assert rep["insufficient_data_count"] == 1 and "insufficient_data" not in rep
    vessels = json.loads((out / T.VESSELS_FILE).read_text(encoding="utf-8"))
    assert synth_imo(900) in vessels["insufficient_data"]
    for role in ("positive", "control"):
        assert f[role]["train"] + f[role]["test"] == f[role]["enough_data"]
    assert rep["split"]["test_cohorts"] == ["P3"]
    assert rep["split"]["train_cohorts"] == ["P1", "P2"]
    assert "accuracy" not in json.dumps(rep["metrics"])
    assert rep["metrics"]["test"]["model"]["pr_auc_ci95"] is not None
    assert rep["early_warning"]["model"]["n_positives"] == 10
    m = M.RiskModel.load(out / "model.json")
    assert m.meta["synthetic"] is True and m.meta["train_cohorts"] == ["P1", "P2"]


def test_split_is_disjoint_and_in_time(tmp_path):
    ds, recs = synth_dataset(tmp_path)
    man, recs = D.load_dataset(ds)
    ex, _ = T.prepare(recs, man["cohorts"], window_days=180, min_ais_days=30,
                      split_date=date(2026, 1, 1))
    tr = [e for e in ex if e.side == "train"]
    te = [e for e in ex if e.side == "test"]
    assert tr and te
    assert not ({e.rec.imo for e in tr} & {e.rec.imo for e in te})
    assert max(e.rec.cutoff for e in tr) < date(2026, 1, 1) <= min(e.rec.cutoff for e in te)


def test_changing_test_data_does_not_change_fitted_parts(tmp_path):
    ds, recs = synth_dataset(tmp_path)
    T.run(ds, tmp_path / "o1", n_boot=50)
    # wildly change every TEST vessel's events
    man, recs = D.load_dataset(ds)
    for r in recs:
        if r.cohort == "P3":
            t1 = r.cutoff_instant
            r.events = r.events + [ev(f"{r.imo}-extra{i}", "gap", t1 - timedelta(days=3 + i),
                                      t1 - timedelta(days=2 + i), duration=50.0)
                                   for i in range(40)]
    D.save_records(ds, recs, man)
    T.run(ds, tmp_path / "o2", n_boot=50)
    a = M.RiskModel.load(tmp_path / "o1" / "model.json")
    b = M.RiskModel.load(tmp_path / "o2" / "model.json")
    for k in ("mean", "std", "coef", "control_decisions", "baseline_control_values"):
        assert getattr(a, k) == getattr(b, k), k
    assert a.intercept == b.intercept
    assert a.meta["threshold_decision"] == b.meta["threshold_decision"]


def test_planted_leak_exits_3(tmp_path, capsys):
    ds, recs = synth_dataset(tmp_path)
    man, recs = D.load_dataset(ds)
    for r in recs:  # positives get many extra identities: perfectly separating
        if r.role == "positive":
            r.identities = r.identities + [
                ident(f"{r.imo}-x{j}", r.imo, r.cutoff_instant - timedelta(days=500), None,
                      flag=f"SX{j}", name=f"SYNTH X{j}") for j in range(6)]
    D.save_records(ds, recs, man)
    code = T.main(["--dataset-dir", str(ds), "--out-dir", str(tmp_path / "o")])
    out = capsys.readouterr().out
    assert code == 3 and "POSSIBLE LEAKAGE" in out


def test_insufficient_data_never_gets_a_score(tmp_path):
    ds, recs = synth_dataset(tmp_path)
    T.run(ds, tmp_path / "o", n_boot=20)
    mdl = M.RiskModel.load(tmp_path / "o" / "model.json")
    r = insufficient_record()
    res = S.score_vessel(mdl, r.identities, r.events, r.cutoff)
    assert res["status"] == F.STATUS_INSUFFICIENT and res["score"] is None
    assert res["label"] == "date insuficiente"
    nf = S.score_vessel(mdl, [], [], r.cutoff)
    assert nf["score"] is None and nf["status"] == "not_found"
    ok = next(x for x in recs if x.role == "positive" and x.cohort == "P3")
    res = S.score_vessel(mdl, ok.identities, ok.events, ok.cutoff)
    assert res["status"] == "ok" and 0 <= res["score"] <= 100
    assert res["basis"]["radar_passes"] == 0


def test_score_cli_refuses_valid_imo_with_synthetic_model(tmp_path, monkeypatch, capsys):
    ds, recs = synth_dataset(tmp_path)
    T.run(ds, tmp_path / "o", n_boot=20)
    imo = recs[0].imo
    monkeypatch.setattr(imo_mod, "is_valid", lambda s: True)  # pretend it were a real IMO
    code = S.main(["--imo", imo, "--model", str(tmp_path / "o" / "model.json"),
                   "--dataset-dir", str(ds), "--csv", str(tmp_path / "none.csv")])
    assert code == 2 and "Refusing" in capsys.readouterr().out


def test_score_cli_from_stored_dataset(tmp_path, capsys):
    ds, recs = synth_dataset(tmp_path)
    T.run(ds, tmp_path / "o", n_boot=20)
    r = next(x for x in recs if x.role == "control" and x.cohort == "P3")
    code = S.main(["--imo", r.imo, "--asof", r.cutoff.isoformat(),
                   "--model", str(tmp_path / "o" / "model.json"), "--dataset-dir", str(ds),
                   "--csv", str(tmp_path / "none.csv")])
    out = capsys.readouterr().out
    assert code == 0 and "Powered by Global Fishing Watch" in out
    assert "radar passes" in out


def test_empty_test_side_does_not_crash(tmp_path):
    ds, _ = synth_dataset(tmp_path, n_pos=6, n_ctrl=15)
    code, rep = T.run(ds, tmp_path / "o", split_date=date(2030, 1, 1), n_boot=20)
    assert rep["metrics"]["test"]["model"]["n"] == 0
    assert rep["metrics"]["test"]["model"]["pr_auc"] is None
    assert rep["early_warning"]["model"]["n_positives"] == 0
    assert "Cohorts" in (tmp_path / "o" / "report.md").read_text(encoding="utf-8")


def test_drop_constant_keeps_baseline():
    X = np.array([[0.0, 1.0, 0.0], [0.0, 2.0, 0.0]])
    kept, dropped = T.drop_constant(X, ["a", "b", M.BASELINE_FEATURE])
    assert kept == ["b", M.BASELINE_FEATURE] and dropped == ["a"]


def test_zero_in_region_gaps_are_dropped_at_fit(tmp_path):
    """Real data: GFW gaps never fall in the Black Sea box. Move every synthetic gap outside it;
    the in-region gap columns must leave the model automatically and be listed in the report."""
    from dataclasses import replace
    from test_risk_synth import OUTSIDE
    ds, recs = synth_dataset(tmp_path)
    for r in recs:
        r.events = [replace(e, lat=OUTSIDE[0], lon=OUTSIDE[1]) if e.kind == "gap" else e
                    for e in r.events]
    manifest, _ = D.load_dataset(ds)
    manifest.pop("files")
    D.save_records(ds, recs, manifest)
    code, rep = T.run(ds, tmp_path / "out", n_boot=20)
    assert code in (0, 3)
    for n in ("gaps_per30", "gap_hours_per30", "gaps_intentional_per30", "max_gap_hours"):
        assert n in rep["features_dropped_zero_variance"]
        assert n not in rep["features_used"]
    assert "gaps_world_per30" in rep["features_used"]
    m = M.RiskModel.load(tmp_path / "out" / "model.json")
    assert m.feature_names == rep["features_used"]
    assert m.baseline_feature == "gaps_world_per30"
    assert "zero variance" in (tmp_path / "out" / "report.md").read_text(encoding="utf-8")


def _move_out_of_region(r):
    from dataclasses import replace
    from test_risk_synth import OUTSIDE
    r.events = [replace(e, lat=OUTSIDE[0], lon=OUTSIDE[1]) for e in r.events]
    return r


def test_no_black_sea_event_is_out_of_population_and_gets_no_number(tmp_path):
    ds, recs = synth_dataset(tmp_path)
    T.run(ds, tmp_path / "o", n_boot=20)
    mdl = M.RiskModel.load(tmp_path / "o" / "model.json")
    r = _move_out_of_region(next(x for x in recs if x.role == "positive" and x.cohort == "P3"))
    assert not imo_mod.is_valid(r.imo)
    res = S.score_vessel(mdl, r.identities, r.events, r.cutoff)
    assert res["status"] == F.STATUS_NO_REGION and res["score"] is None
    assert res["label"] == ("în afara populației de antrenare: fără activitate în Marea Neagră "
                            "în fereastră")
    assert "outside the training population" in res["reason"]
    assert "level" not in res and "baseline_score" not in res


def test_score_cli_out_of_population_prints_no_number(tmp_path, capsys):
    ds, recs = synth_dataset(tmp_path)
    T.run(ds, tmp_path / "o", n_boot=20)
    man, recs = D.load_dataset(ds)
    man.pop("files")
    r = _move_out_of_region(next(x for x in recs if x.role == "positive" and x.cohort == "P3"))
    D.save_records(ds, recs, man)
    capsys.readouterr()
    code = S.main(["--imo", r.imo, "--asof", r.cutoff.isoformat(),
                   "--model", str(tmp_path / "o" / "model.json"), "--dataset-dir", str(ds),
                   "--csv", str(tmp_path / "none.csv")])
    out = capsys.readouterr().out
    assert code == 0
    assert "în afara populației de antrenare" in out and "stored dataset" in out
    assert "Score " not in out and "/100" not in out


def test_only_types_filters_both_classes_and_reports_crosstab(tmp_path):
    ds, recs = synth_dataset(tmp_path)
    man, recs = D.load_dataset(ds)
    man.pop("files")
    for i, r in enumerate(recs):  # half of each class becomes CARGO
        if i % 2:
            r.identities = [replace_type(x, "cargo") for x in r.identities]
    D.save_records(ds, recs, man)
    code, full = T.run(ds, tmp_path / "full", n_boot=20, n_perm=0, compare_sets=False)
    ct = full["type_crosstab"]
    assert set(ct) == {"train", "test"}
    assert ct["train"]["positive"].get("CARGO") and ct["train"]["control"].get("CARGO")
    code, rep = T.run(ds, tmp_path / "only", n_boot=20, n_perm=0, compare_sets=False,
                      only_types=["other"])
    assert rep["only_types"] == ["OTHER"]
    for side in ("train", "test"):
        for cls in ("positive", "control"):
            assert set(rep["type_crosstab"][side][cls]) <= {"OTHER"}
    n_full = sum(full["funnel"][r]["stored"] for r in ("positive", "control"))
    n_only = sum(rep["funnel"][r]["stored"] for r in ("positive", "control"))
    assert 0 < n_only < n_full
    assert M.RiskModel.load(tmp_path / "only" / "model.json").meta["only_types"] == ["OTHER"]


def test_sensitivity_run_goes_to_its_own_dir_and_main_model_is_unchanged(tmp_path):
    ds, recs = synth_dataset(tmp_path)
    T.run(ds, tmp_path / "a", n_boot=20, n_perm=0, compare_sets=False)
    T.run(ds, tmp_path / "b", n_boot=20, n_perm=0, compare_sets=False,
          sensitivity_types=["OTHER"])
    a = json.loads((tmp_path / "a" / "model.json").read_text(encoding="utf-8"))
    b = json.loads((tmp_path / "b" / "model.json").read_text(encoding="utf-8"))
    assert a == b
    assert (tmp_path / "b" / "sens_o" / "model.json").is_file()
    rep = json.loads((tmp_path / "b" / "report.json").read_text(encoding="utf-8"))
    assert rep["sensitivity"][0]["only_types"] == ["OTHER"]
    assert "Sensitivity: only GFW type OTHER" in (tmp_path / "b" / "report.md").read_text(
        encoding="utf-8")


def test_report_has_no_per_vessel_rows(tmp_path):
    """report.json / report.md carry aggregates only; IMOs live in report_vessels.json."""
    ds, recs = synth_dataset(tmp_path, extra=[insufficient_record()])
    out = tmp_path / "o"
    T.run(ds, out, n_boot=20, n_perm=0)
    text = (out / "report.json").read_text(encoding="utf-8") + (out / "report.md").read_text(
        encoding="utf-8")
    man, recs = D.load_dataset(ds)
    assert recs and not [r.imo for r in recs if r.imo in text]
    assert (out / T.VESSELS_FILE).is_file()
    rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
    sd = rep["score_dynamics_test"]
    assert sd["weeks"] == 26 and "positives" in sd and "controls" in sd


def replace_type(identity, t):
    from dataclasses import replace
    return replace(identity, shiptype=t, shiptypes=())
