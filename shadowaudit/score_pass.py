"""Score one cross-referenced pass.

    python -m shadowaudit.score_pass --scene <SCENE_ID>                 # recorded AIS (data/ais/<area>)
    python -m shadowaudit.score_pass --scene <SCENE_ID> --synthetic     # synthetic AIS for that scene

Needs match_pass to have run. Writes runs/<area>/<scene>/events.json, alerts.json and interference.json (GNSS interference zones).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .aoi import AREAS
from .events import ALERT_MIN, DISCLAIMER
from .infra import load_infrastructure
from .interference import find_zones
from .scoring import build_alerts, events_for_pass, split_alerts

ROOT = Path(__file__).resolve().parent.parent


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--area", default="varna", choices=sorted(AREAS))
    p.add_argument("--scene", required=True)
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--ais", type=Path, help="AIS folder (overrides the default)")
    a = p.parse_args(argv)
    area = AREAS[a.area]
    run = ROOT / "runs" / area.key / a.scene
    ais = a.ais or (ROOT / "data" / ("synthetic_ais" if a.synthetic else "ais") / area.key /
                    (a.scene if a.synthetic else ""))
    if not (run / "xref.json").exists():
        raise SystemExit(f"{run / 'xref.json'} missing; run match_pass first")

    events = events_for_pass(run, ais, area)
    alerts = build_alerts(events, load_infrastructure())
    shown, below = split_alerts(alerts)
    mode = events[0]["data_mode"] if events else ("SYNTHETIC_AIS" if a.synthetic else "REAL")

    (run / "events.json").write_text(json.dumps({"scene": a.scene, "data_mode": mode, "events": events}, indent=1))
    zones = find_zones(events)
    (run / "interference.json").write_text(json.dumps({"scene": a.scene, "zones": zones}, indent=1))
    (run / "alerts.json").write_text(json.dumps({
        "scene": a.scene, "area": area.key, "data_mode": mode, "alert_min": ALERT_MIN, "disclaimer": DISCLAIMER,
        "alerts": shown, "below_threshold": below}, indent=1))

    print(f"{len(events)} events -> {len(shown)} alerts (>= {ALERT_MIN}), {len(below)} below threshold   [{mode}]")
    for z in zones:
        print(f"GNSS interference zone {z['id']}: {len(z['vessels'])} vessels, {z['start']} to {z['end']}, "
              f"centre {z['centre']}, radius {z['radius_km']} km")
    print(f"{'subject':<16}{'name':<18}{'score':>5}  {'level':<9}factors")
    for al in alerts:
        mark = "" if al["score"] >= ALERT_MIN else "  (below threshold)"
        facs = " + ".join(f"{f['type']}({f['points']}{', waived' if f.get('waived') else ''})" for f in al["factors"])
        subj = al["subject"] if al["layer"] == "vessel" else "target:" + al["subject"].rsplit(":", 1)[1]
        print(f"{subj:<16}{(al['name'] or '-'):<18}{al['score']:>5}  {al['level']:<9}{facs}{mark}")


if __name__ == "__main__":
    main()
