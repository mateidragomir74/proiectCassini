"""Vessel report: everything the pipeline knows about one IMO over an audit window.

    python -m shadowaudit.audit --list
    python -m shadowaudit.audit --imo 9009995 [--days 90] [--json out.json] [--html out.html]

The report is a look-back for insurers and compliance teams. Signals come from events.json, the score
and tier from alerts.json (the highest alert of the vessel in the window), the coverage figures from
xref.json of each processed Sentinel-1 pass.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from PIL import Image
from pyproj import Transformer

from . import events as ev
from .aoi import AREAS
from .history import ROOT, _json, load_history, mmsi_for_imo, scene_dirs, vessel_presence, vessel_table

CHIP_PX = 80


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    t = datetime.fromisoformat(ts)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _confidence(n_passes: int) -> str:
    return "HIGH" if n_passes >= 6 else "MEDIUM" if n_passes >= 3 else "LOW"


_TEXT = {
    "ais_gap": "AIS transmissions stopped for longer than expected at this position.",
    "sar_gap_confirmation": "AIS was silent before the radar pass and a ship-sized radar target without AIS "
                            "lies where the vessel could have reached.",
    "ais_no_radar_return": "AIS reported the vessel in open sea but the radar saw nothing there.",
    "ais_position_contradicted": "A radar target of the vessel's size without AIS lies near the position AIS "
                                 "reported, where the radar saw nothing: the broadcast position is likely false.",
    "speed_inconsistency": "Reported speed does not fit the reported positions.",
    "loitering": "The vessel stayed in one area at low speed.",
    "position_jump": "The reported position jumped further than the vessel could travel.",
    "sar_dark_target": "A ship-sized radar target without any AIS vessel.",
    "sar_dark_target_uncovered": "A ship-sized radar target with no AIS coverage to compare against.",
}


def _explanations(alerts: list[dict]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for a in alerts:
        for f in a.get("factors", []):
            if f.get("why"):
                out.setdefault(f["type"], []).append(f["why"])
    return out


def _signals(events: list[dict], alerts: list[dict]) -> list[dict]:
    why = _explanations(alerts)
    out = []
    for e in sorted(events, key=lambda e: e.get("time") or ""):
        radar = bool(e.get("scene"))
        pos = [e["lat"], e["lon"]]
        try:
            from .scoring import _why
            text = _why(e["type"], [e])          # explanation built from this event's own numbers
        except Exception:
            text = None
        text = text or next(iter(why.get(e["type"], [])), None) or _TEXT.get(e["type"], e["type"].replace("_", " "))
        waived = (e.get("detail") or {}).get("waived_by_zone")
        s = {"type": e["type"], "injected": bool(e.get("injected")), "timestamp_utc": e.get("time"),
             "weight": 0 if waived else e.get("points", ev.POINTS.get(e["type"], 0))}
        if waived:
            s["waived"] = True
            s["waived_by_zone"] = waived
        if radar:
            s["sentinel1_scene_id"] = e["scene"]
        s["target"] = e.get("target")
        s["location" if radar else "last_position"] = pos
        s["explanation"] = text
        out.append(s)
    return out


def _interference_context(events: list[dict]) -> dict:
    """Penalties waived because the vessel's anomalies fell inside a GNSS interference zone.
    One penalty = one indicator type waived in one zone."""
    waived = {(e["type"], e["detail"]["waived_by_zone"]) for e in events
              if (e.get("detail") or {}).get("waived_by_zone")}
    return {"transited_jamming_zone": bool(waived), "false_positive_penalties_waived": len(waived)}


def _chip_gray(area, root: Path, scene: str, sea, cache: dict):
    if scene not in cache:
        f = root / "cache" / area.key / f"{scene}_vv.npy"
        if not f.exists() or sea is None:
            cache[scene] = None
        else:
            from .render import to_db_gray
            cache[scene] = to_db_gray(np.load(f), sea)
    return cache[scene]


def _write_chips(area, root: Path, wanted: list[tuple[str, str, tuple[float, float] | None]]) -> list[dict]:
    """wanted: (scene, target, fallback (lon, lat)). Missing image or cache -> that chip is skipped."""
    if not wanted or not (root / "cache" / area.key).is_dir():
        return []
    from .coast import sea_mask
    try:
        sea = sea_mask(area, root / "cache" / area.key)
    except Exception:
        return []
    transform, _w, _h = area.grid()
    inv = ~transform
    fwd = Transformer.from_crs(4326, area.epsg, always_xy=True).transform
    gray_cache: dict = {}
    out = []
    half = CHIP_PX // 2
    for scene, target, fallback in wanted:
        gray = _chip_gray(area, root, scene, sea, gray_cache)
        if gray is None:
            continue
        lonlat = fallback
        for f in _json(root / "runs" / area.key / scene / "targets.geojson", {}).get("features", []):
            if f["properties"].get("id") == target:
                lonlat = (f["properties"]["lon"], f["properties"]["lat"])
        if lonlat is None:
            continue
        col, row = inv @ fwd(*lonlat)
        r, c = int(round(row)), int(round(col))
        crop = np.zeros((CHIP_PX, CHIP_PX), dtype=np.uint8)
        r0, c0 = r - half, c - half
        src = gray[max(r0, 0):r + half, max(c0, 0):c + half]
        if src.size == 0:
            continue
        crop[max(-r0, 0):max(-r0, 0) + src.shape[0], max(-c0, 0):max(-c0, 0) + src.shape[1]] = src
        path = root / "runs" / area.key / scene / "chips" / f"{target}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(crop).save(path)
        out.append({"scene": scene, "target": target, "path": path.relative_to(root).as_posix()})
    return out


def _assemble(area_key: str, imo: str, mmsi: int, days: int, now: datetime, root: Path, chips: bool) -> dict:
    area = AREAS[area_key]
    t_from, t_to = now - timedelta(days=days), now

    def inside(ts):
        t = _parse(ts)
        return t is not None and t_from <= t <= t_to

    hist = load_history(area_key, root)
    me = vessel_table(area_key, root).get(mmsi, {})

    def mine(r):
        return r.get("mmsi") == mmsi or (r.get("imo") and r.get("imo") == imo)

    events = [e for e in hist["events"] if mine(e) and inside(e.get("time"))]
    alerts = [a for a in hist["alerts"] if mine(a) and inside(a.get("last_time") or a.get("first_time"))]
    top = max(alerts, key=lambda a: a.get("score", 0), default=None)
    presence = [p for p in vessel_presence(area_key, mmsi, root) if inside(p["acquired"])]
    in_scene = [p for p in presence if p["seen_by_ais"] or p["on_radar"] or p["silent"]]
    n_in = len(in_scene)
    signals = _signals(events, alerts)

    synthetic = (bool(me.get("synthetic"))
                 or any(e.get("data_mode", "REAL") != "REAL" or e.get("injected") for e in events)
                 or any(a.get("data_mode", "REAL") != "REAL" for a in alerts)
                 or any(p.get("ais_source") == "synthetic" for p in hist["passes"] if inside(p["acquired"])))

    wanted: list[tuple[str, str, tuple[float, float] | None]] = []
    if chips:
        for s in signals:
            if s.get("sentinel1_scene_id") and s.get("target"):
                wanted.append((s["sentinel1_scene_id"], s["target"], (s["location"][1], s["location"][0])))
        for p in presence:
            xref = _json(root / "runs" / area_key / p["scene"] / "xref.json", {})
            for row in xref.get("matched", []) + xref.get("silent_suspects", []):
                if row.get("mmsi") == mmsi and row.get("target"):
                    wanted.append((p["scene"], row["target"], None))
        uniq: dict[tuple[str, str], tuple] = {}
        for w in wanted:
            uniq.setdefault(w[:2], w)
        wanted = list(uniq.values())

    return {
        "imo": imo, "name": me.get("name") or None, "mmsi": mmsi,
        "audit_window_days": days, "window": {"from": _iso(t_from), "to": _iso(t_to)},
        "data_mode": "DEMO_SCENARIO" if synthetic else "REAL",
        "risk_score": int(top["score"]) if top else 0,
        "risk_tier": top["level"] if top else "low",
        "coverage": {"sentinel1_passes_over_track": n_in,
                     "seen_on_radar": sum(p["on_radar"] for p in in_scene),
                     "ais_silent_at_pass": sum(p["silent"] for p in in_scene),
                     "coverage_confidence": _confidence(n_in)},
        "gnss_interference_context": _interference_context(events),
        "signals": signals,
        "alerts": alerts,
        "passes": presence,
        "radar_chips": _write_chips(area, root, wanted) if chips else [],
        "disclaimer": ev.DISCLAIMER,
    }


def build_report(area_key: str, imo: str, days: int = 90, now: datetime | None = None,
                 root: Path = ROOT, chips: bool = True) -> dict:
    imo = str(imo).upper().removeprefix("IMO").strip()
    mmsi = mmsi_for_imo(area_key, imo, root)
    if mmsi is None:
        raise KeyError(f"IMO {imo} is not in any AIS vessel table of area {area_key}")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return _assemble(area_key, imo, mmsi, days, now, root, chips)


def list_vessels(area_key: str, root: Path = ROOT, days: int = 90, now: datetime | None = None) -> list[dict]:
    """Every vessel with an IMO that appears in at least one processed pass, highest score first."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    seen: set[int] = set()
    for d in scene_dirs(area_key, root):
        x = _json(d / "xref.json", {})
        seen.update(p["mmsi"] for p in x.get("ais_positions", []))
        seen.update(r["mmsi"] for r in x.get("matched", []) + x.get("silent_suspects", []))
    table = vessel_table(area_key, root)
    out = []
    for m in seen:
        imo = table.get(m, {}).get("imo")
        if not imo:
            continue
        r = _assemble(area_key, imo, m, days, now, root, chips=False)
        out.append({"imo": imo, "name": r["name"], "mmsi": m, "risk_score": r["risk_score"],
                    "risk_tier": r["risk_tier"], "n_signals": len(r["signals"])})
    out.sort(key=lambda v: (-v["risk_score"], v["name"] or "", v["mmsi"]))
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", default="varna", choices=sorted(AREAS))
    p.add_argument("--list", action="store_true", help="list vessels with an IMO, highest risk first")
    p.add_argument("--imo")
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--json", type=Path)
    p.add_argument("--html", type=Path)
    a = p.parse_args(argv)
    if a.list:
        for v in list_vessels(a.area, days=a.days):
            print(f"{v['imo']}  {v['mmsi']}  {v['risk_score']:3d} {v['risk_tier']:<8} {v['n_signals']} signals  {v['name']}")
        return
    if not a.imo:
        p.error("give --list or --imo")
    report = build_report(a.area, a.imo, a.days)
    if a.json:
        a.json.write_text(json.dumps(report, indent=1), encoding="utf-8")
    if a.html:
        from .report_html import render_report_html
        a.html.write_text(render_report_html(report, root=ROOT), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
