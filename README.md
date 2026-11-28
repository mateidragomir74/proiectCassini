# ShadowAudit

Radar-checked vessel history: Sentinel-1 ship detections cross-referenced with AIS.

**Team server and database (deploy on push to `main`, PocketBase read/write): see [AGENTS.md](AGENTS.md).**

Work in progress. What runs today:

- **Ship detection on one Sentinel-1 pass** (`shadowaudit/`): finds a GRD scene over the area on the
  Microsoft Planetary Computer, reads only the VV window that covers it, warps it onto a 20 m UTM grid,
  masks land with OpenStreetMap coastlines and runs a CFAR detector. Output: `targets.geojson`, an
  overview image and a sheet of radar crops.

## Run

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt        # Linux/macOS: .venv/bin/pip
python -m shadowaudit.detect_pass --list             # recent scenes over Varna
python -m shadowaudit.detect_pass --latest           # process the newest one
python -m pytest -q
```

Results go to `runs/<area>/<scene>/`, downloads are cached in `cache/` (neither is committed).

## Data

- Sentinel-1 IW GRD: contains modified Copernicus Sentinel data, processed by ESA; accessed via the
  Microsoft Planetary Computer STAC API.
- Coastline: © OpenStreetMap contributors, ODbL.
