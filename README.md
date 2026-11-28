# ShadowAudit

Radar-checked vessel history: Sentinel-1 ship detections cross-referenced with AIS.

Work in progress. What runs today:

- **Ship detection on one Sentinel-1 pass** (`shadowaudit/`): finds a GRD scene over the area on the
  Microsoft Planetary Computer, reads only the VV window that covers it, warps it onto a 20 m UTM grid,
  masks land with OpenStreetMap coastlines and runs a CFAR detector. Output: `targets.geojson`, an
  overview image and a sheet of radar crops.
- **AIS** (`shadowaudit/ais/`): a recorder for the aisstream.io live feed (needs a free key in
  `AISSTREAM_API_KEY`), daily CSV storage, and a generator of **synthetic** traffic for a processed pass.
  Synthetic vessels are named `SYNTH ...`, use MMSIs starting with 900 and IMO numbers that fail the
  check digit, so they cannot be confused with real ships.
- **AIS-radar cross-reference** (`shadowaudit/xref.py`): AIS position at image time (interpolated or
  dead-reckoned), corrected for the along-track shift that moving ships show in SAR, paired one-to-one
  with radar targets. Reports matched ships, dark targets (radar, no AIS), vessels whose AIS went silent
  and that could have reached a dark target, and large vessels with no radar return at their reported
  position.

## Run

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt        # Linux/macOS: .venv/bin/pip
python -m pytest -q

# radar
python -m shadowaudit.detect_pass --list             # recent scenes over Varna
python -m shadowaudit.detect_pass --scene <SCENE_ID>

# AIS: record live ...
python -m shadowaudit.ais.recorder --minutes 5
# ... or generate synthetic traffic for a processed scene
python -m shadowaudit.ais.synthetic --scene <SCENE_ID>

# cross-reference (add --synthetic to use the synthetic traffic)
python -m shadowaudit.match_pass --scene <SCENE_ID> --synthetic
```

Results go to `runs/<area>/<scene>/` (`targets.geojson`, `xref.json`, images), downloads to `cache/`,
AIS to `data/` (none of these is committed).

## Data

- Sentinel-1 IW GRD: contains modified Copernicus Sentinel data, processed by ESA; accessed via the
  Microsoft Planetary Computer STAC API.
- Coastline: © OpenStreetMap contributors, ODbL.
