"""Rebuild the demo end to end: detect -> synthetic AIS -> cross-reference -> score -> site.

    python -m shadowaudit.build_demo            # the demo passes below
    python -m shadowaudit.build_demo --site     # only re-export the site

The demo uses real Sentinel-1 passes over Varna with SYNTHETIC AIS. One synthetic vessel,
SYNTH TANKER 99 (IMO fails the check digit), recurs on every pass: matched normally on some,
switching its AIS off before the pass on others. The 2026-11-23 pass also has a planted GNSS interference
episode (--jamming): five vessels, SYNTH TANKER 99 among them, report displaced positions for 20 minutes.
"""
from __future__ import annotations

import argparse
import subprocess
import sys

JAMMED = {"20261123T041309"}   # scenes with a planted GNSS interference episode (SYNTH TANKER 99 is under way there)

DEMO = [  # (scene, role of the persistent vessel)
    ("S1C_IW_GRDH_1SDV_20261111T041309_20261111T041334_010284_014898", "normal"),
    ("S1D_IW_GRDH_1SDV_20261117T041322_20261117T041347_005502_00A84B", "dark"),
    ("S1C_IW_GRDH_1SDV_20261123T041309_20261123T041334_010459_014E74", "normal"),
    ("S1C_IW_GRDH_1SDV_20261124T155932_20261124T155957_010481_014F2A", "dark"),
]


def _run(*args):
    print("$ python -m", " ".join(args), flush=True)
    subprocess.run([sys.executable, "-m", *args], check=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--site", action="store_true", help="only re-export the site")
    a = p.parse_args(argv)
    if not a.site:
        for scene, _ in DEMO:                      # all detections first: fixed structures compare passes
            _run("shadowaudit.detect_pass", "--scene", scene)
        for scene, role in DEMO:
            jam = ["--jamming"] if any(k in scene for k in JAMMED) else []
            _run("shadowaudit.ais.synthetic", "--scene", scene, "--persistent-role", role, *jam)
            _run("shadowaudit.match_pass", "--scene", scene, "--synthetic")
            _run("shadowaudit.score_pass", "--scene", scene, "--synthetic")
    _run("shadowaudit.site")


if __name__ == "__main__":
    main()
