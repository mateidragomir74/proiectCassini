"""Index of everything the pipeline has produced for one area.

Reads runs/<area>/<scene>/{targets.geojson, xref.json, events.json, alerts.json} and the AIS vessel
tables, so the audit can answer "what do we know about this vessel over time". Every function takes
an optional `root` (project folder) so tests can point it at a temporary tree.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def scene_dirs(area_key: str, root: Path = ROOT) -> list[Path]:
    base = root / "runs" / area_key
    return sorted(d for d in base.iterdir() if (d / "targets.geojson").exists()) if base.is_dir() else []


def _list(path: Path) -> list:
    data = _json(path, [])
    if isinstance(data, dict):                       # tolerate {"events": [...]} / {"alerts": [...]}
        data = next((v for v in data.values() if isinstance(v, list)), [])
    return data


def load_history(area_key: str, root: Path = ROOT) -> dict:
    events, seen_ids, alerts, passes = [], set(), [], []
    alert_ids = set()
    for d in scene_dirs(area_key, root):
        meta = _json(d / "targets.geojson", {})
        props = meta.get("properties", {})
        xref = _json(d / "xref.json", {})
        passes.append({
            "scene": props.get("scene", d.name), "acquired": props.get("acquired"), "orbit": props.get("orbit"),
            "ais_source": xref.get("ais_source"),
            "n_targets": props.get("targets", len(meta.get("features", []))),
        })
        for e in _list(d / "events.json"):
            if e.get("id") not in seen_ids:
                seen_ids.add(e.get("id"))
                events.append(e)
        for a in _list(d / "alerts.json"):
            if a.get("id") not in alert_ids:
                alert_ids.add(a.get("id"))
                alerts.append(a)
    passes.sort(key=lambda p: p["acquired"] or "")
    events.sort(key=lambda e: e.get("time") or "")
    alerts.sort(key=lambda a: a.get("last_time") or "")
    return {"events": events, "alerts": alerts, "passes": passes}


def vessel_table(area_key: str, root: Path = ROOT) -> dict[int, dict]:
    """mmsi -> {imo, name, ship_type, length_m, synthetic} from every AIS folder of the area."""
    files = sorted((root / "data" / "synthetic_ais" / area_key).glob("*/vessels.csv"))
    files.append(root / "data" / "ais" / area_key / "vessels.csv")
    out: dict[int, dict] = {}
    for f in files:
        if not f.exists():
            continue
        with f.open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                try:
                    m = int(r["mmsi"])
                except (KeyError, ValueError):
                    continue
                prev = out.get(m, {})
                out[m] = {"imo": r.get("imo") or prev.get("imo", ""), "name": r.get("name") or prev.get("name", ""),
                          "ship_type": r.get("ship_type", ""), "length_m": r.get("length_m", ""),
                          "synthetic": r.get("synthetic", "0") == "1" or prev.get("synthetic", False)}
    return out


def mmsi_for_imo(area_key: str, imo: str, root: Path = ROOT) -> int | None:
    imo = str(imo).upper().removeprefix("IMO").strip()
    for m, v in vessel_table(area_key, root).items():
        if v["imo"] == imo:
            return m
    return None


def vessel_presence(area_key: str, mmsi: int, root: Path = ROOT) -> list[dict]:
    """One row per processed pass that has been cross-referenced with AIS (xref.json)."""
    rows = []
    for d in scene_dirs(area_key, root):
        xref = _json(d / "xref.json", None)
        if xref is None:
            continue
        props = _json(d / "targets.geojson", {}).get("properties", {})
        rows.append({
            "scene": props.get("scene", d.name), "acquired": props.get("acquired"),
            "seen_by_ais": any(p.get("mmsi") == mmsi for p in xref.get("ais_positions", [])),
            "on_radar": any(m.get("mmsi") == mmsi for m in xref.get("matched", [])),
            "silent": any(s.get("mmsi") == mmsi for s in xref.get("silent_suspects", [])),
        })
    rows.sort(key=lambda r: r["acquired"] or "")
    return rows
