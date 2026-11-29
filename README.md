# ShadowAudit

Radar-checked vessel history: Sentinel-1 ship detections cross-referenced with AIS.

**Team server and database (deploy on push to `main`, PocketBase read/write): see [AGENTS.md](AGENTS.md).**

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

- **Indicators and score** (`rules.py`, `coverage.py`, `scoring.py`, `infra.py`): AIS gaps, speed
  inconsistency, position jumps and loitering on the AIS tracks; radar indicators from the
  cross-reference; AIS reception coverage and anchorages learned from the recording; offshore
  infrastructure from EMODnet. Indicators are grouped per vessel (or per unidentified radar target)
  into alerts with a 0-100 score, a level and a plain-language explanation. Points are in `events.py`.
- **Fixed structures** (`fixed.py`): radar returns at a known platform, or recurring at the same spot
  across passes, are set aside before AIS matching.
- **Vessel report** (`history.py`, `audit.py`, `report_html.py`): look-back over all processed passes
  for one IMO number: score, signals, radar crops, and in how many processed Sentinel-1 passes the
  vessel was present, by AIS, on radar or as a silent suspect (coverage confidence). JSON plus a printable HTML page (print to PDF from the browser).
- **GNSS interference zones** (`interference.py`): when several vessels show the same position or
  speed anomaly close together in space and time, it is treated as jamming or spoofing; those
  penalties are kept on record but waived (0 points) and the report says so.
- **Web page** (`site.py`, `public/`): static map of each pass (radar image, targets, AIS, suspect
  links, alerts) and the vessel lookup. `public/` is what the team server serves.

- **Experimental learned risk score** (`shadowaudit/risk/`): a logistic regression trained on the EU
  list of sanctioned vessels (Annex XLII, Reg. 833/2014) and Global Fishing Watch events, scored 0-100
  against comparison vessels. A prototype on a small test set (see `research/10-scor-ai.md` for numbers,
  limits and what it does not show); it does not replace the hand-set points in `events.py` and has no
  radar inputs. Needs a free `GFW_API_TOKEN` in `.env.local`. Data: Powered by Global Fishing Watch,
  CC BY-NC 4.0, **non-commercial use only**.

The demo (`python -m shadowaudit.build_demo`) uses four real Sentinel-1 passes over Varna with
**synthetic AIS**; the page says so on every pass. One invented vessel, SYNTH TANKER 99, is in the area for
all four passes (on radar in two); before the other two its AIS goes silent while an unidentified radar target appears within reach.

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

# cross-reference and score (add --synthetic to use the synthetic traffic)
python -m shadowaudit.match_pass --scene <SCENE_ID> --synthetic
python -m shadowaudit.score_pass --scene <SCENE_ID> --synthetic

# vessel report
python -m shadowaudit.audit --list
python -m shadowaudit.audit --imo <IMO> --html report.html

# experimental risk score (needs GFW_API_TOKEN; data is non-commercial, Powered by Global Fishing Watch)
python -m shadowaudit.risk.dataset --allowed-types OTHER_NON_FISHING,CARGO --controls-per-positive 5 --max-requests 15000
python -m shadowaudit.risk.train
python -m shadowaudit.risk.score --imo <IMO>

# whole demo, then the web page
python -m shadowaudit.build_demo
python -m http.server 8000 --directory public       # http://localhost:8000/ (landing), /app.html (map)
```

Results go to `runs/<area>/<scene>/` (`targets.geojson`, `xref.json`, images), downloads to `cache/`,
AIS to `data/` (none of these is committed).

## Data

- Sentinel-1 IW GRD: contains modified Copernicus Sentinel data, processed by ESA; accessed via the
  Microsoft Planetary Computer STAC API.
- Coastline: © OpenStreetMap contributors, ODbL.
