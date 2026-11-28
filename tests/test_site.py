import json
from pathlib import Path

import pytest

from shadowaudit import site

ROOT = Path(__file__).resolve().parent.parent
SCENE = "S1C_IW_GRDH_1SDV_20261124T155932_20261124T155957_010481_014F2A"
RUN = ROOT / "runs" / "varna" / SCENE


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo")
    site.export("varna", d)
    return d


@pytest.mark.skipif(not (RUN / "targets.geojson").exists() or not (ROOT / "cache" / "varna").exists(),
                    reason="needs the processed Varna scene")
def test_export_matches_detections(out):
    passes = json.loads((out / "passes.json").read_text())
    p = next(x for x in passes if x["scene"] == SCENE)
    (s, w), (n, e) = p["bounds"]
    assert s < n and w < e
    assert 42 < s and n < 44 and 27 < w and e < 30
    assert p["mode_label"] in ("REAL DATA", "REAL RADAR · SIMULATED AIS", "REAL RADAR · NO AIS CHECK")

    jpg = out / p["overlay"]
    assert jpg.exists() and jpg.stat().st_size < 2_000_000

    layers = json.loads((out / "passes" / SCENE / "layers.json").read_text())
    n_targets = len(json.loads((RUN / "targets.geojson").read_text())["features"])
    assert len(layers["targets"]) == n_targets
    assert {t["class"] for t in layers["targets"]} <= {"matched", "dark", "suspect", "unchecked", "fixed"}
    assert isinstance(layers["alerts"], list)
    assert (out / "vessels.json").exists()
    passes_sorted = [x["acquired"] for x in passes]
    assert passes_sorted == sorted(passes_sorted, reverse=True)
