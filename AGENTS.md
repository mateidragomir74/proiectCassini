# proiectCassini: guide for agents and devs

ShadowAudit (CASSINI hackathon): Sentinel-1 ship detections cross-referenced with AIS. The team has a
**web server** that deploys `main` automatically and a **PocketBase database** anyone on the team can
read and write over HTTPS. This file is everything an agent needs to use both.

| | |
|---|---|
| Live site | https://cassini.andreidobrin.com |
| Database API | https://cassini-db.andreidobrin.com (PocketBase 0.40.6; health: `/api/health`) |
| Database admin UI (humans) | https://cassini-db.andreidobrin.com/_/ |
| Credentials, server settings, server logs | ask Andrei (privately, never in an issue or commit) |

## 1. Deploy: push to `main`, nothing else

The web server checks `main` every minute. When `main` has a new commit it builds and starts it.
It is usually live **1 to 3 minutes** after the push. Only `main` is deployed; other branches
(e.g. `hackathon-build`) and pull requests are never built or run.

What the server does with a new commit, in this order:

1. **Build** (in a separate folder, so a failure changes nothing):
   - `deploy/build.sh` if it exists, otherwise
   - `npm ci && npm run build --if-present` if there is a `package.json`.
2. **Install Python deps**: if `requirements.txt` exists, into a virtualenv at `.venv/` (kept between
   deploys; its `bin/` is on `PATH` when the app runs, so `python`, `pip`, `uvicorn`… are the venv's).
3. **Run** the first of these that applies, under pm2 (restarted on crash and on reboot):
   - `deploy/start.sh` if it exists (`bash deploy/start.sh`), otherwise
   - `npm start` if `package.json` has a `start` script, otherwise
   - a static file server for the first of `dist/`, `build/`, `public/`, `site/` that contains an
     `index.html`. Never the repo root: the app folder holds `.env.local` with the server's secrets,
     so a server you write in `deploy/start.sh` must not serve the app root either.
   - Nothing applies → the server shows a placeholder page. That is the state today: `main` holds
     the detection pipeline (a CLI), not a web app.

**The app must listen on `$HOST:$PORT`** (`127.0.0.1:3000`). nginx in front of it handles HTTPS,
WebSockets and uploads up to 25 MB. Examples for `deploy/start.sh`:

```bash
exec uvicorn shadowaudit.web:app --host "$HOST" --port "$PORT"          # FastAPI (add fastapi + uvicorn to requirements.txt)
exec python -m flask --app shadowaudit.web run --host "$HOST" --port "$PORT"
exec python -m http.server "$PORT" --bind "$HOST" --directory web       # plain static folder
```

Environment the app gets (values are set on the server, not in the repo; also written to
`.env.local` in the app folder):

| Name | What |
|---|---|
| `PORT`, `HOST` | where to listen (`3000`, `127.0.0.1`) |
| `PB_URL` | the database for **server code** (a private address; faster than the public URL) |
| `PUBLIC_PB_URL` | `https://cassini-db.andreidobrin.com`, for links or browser code |
| `SITE_URL` | `https://cassini.andreidobrin.com` |
| `PB_ADMIN_EMAIL`, `PB_ADMIN_PASSWORD` | the web app's own PocketBase superuser (server code only) |

Rules for deploying:

- **A failed build changes nothing**: the previous version keeps running and that commit is not
  retried; push a fix. If the build passes but the app never answers on the port within 60 s, the
  site is down until the next good push, so run it locally first.
- Server software: Debian 13, Python 3.13 (+ venv, build tools), Node 24, npm. No GDAL system
  package: rely on wheels (`rasterio`, `pyproj`, `shapely` ship their own).
- From the server the app can reach the database and the public internet (Planetary Computer,
  Copernicus, AIS feeds…). Every other address on the home network is blocked on purpose.
- **How to tell your commit is live**: open the site in a private window. Not there after 5 minutes →
  the build or start most likely failed; run the same steps locally, or ask Andrei for the log.
- Anyone who can push to `main` runs code on the server: treat `main` as production, no experiments,
  no secrets in commits.
- Keep heavy files out of git and out of the app folder (`cache/`, `runs/` are gitignored). The
  server disk is 16 GB in total.

## 2. Database: PocketBase

PocketBase stores records in **collections** (tables). Every record has an `id` (15 characters,
automatic). API rules on each collection decide who may list, view, create, update and delete:
`""` means anyone, `null` means superusers only, or a filter such as `@request.auth.id != ""`.

| | |
|---|---|
| API base | `https://cassini-db.andreidobrin.com` (server code: `$PB_URL`) |
| Credentials | a superuser email + password from Andrei. Put them in `.env.local` (gitignored), never in code |
| Rate limits per IP | 10 logins / 10 s, 20 anonymous creates / 5 s, 300 requests / 10 s → HTTP 429 above that; back off and retry |
| Wrong passwords | 5 wrong passwords for one account from one IP within 15 min lock that account + IP for 15 min (429 even with the right password) |
| Batch API (`/api/batch`) | off. For bulk loads, loop and stay under 300 requests / 10 s, or ask Andrei to enable it |
| Collections today | `notes`: a demo (anyone reads, superusers write). `vessels`: vessels with findings (anyone reads, superusers write; definition in `schema/vessels.json`). Holds one synthetic case, SYNTH TANKER 77 (IMO 9007777): clean AIS, but on the 2026-11-11 pass the radar shows nothing where AIS puts it and an unidentified 230 m ship 13.7 km away (rule `ais_position_contradicted`, score 65 high). The map (`public/app.js`) reads this collection and draws each case on its pass. Rebuild the record with `python -m shadowaudit.pb_spoof_case --upload`. Make your own (below) |

`.env.local` at the repo root (copy `.env.example`):

```
PB_URL=https://cassini-db.andreidobrin.com
PB_ADMIN_EMAIL=<from Andrei>
PB_ADMIN_PASSWORD=<from Andrei>
```

### Raw HTTP (any language)

```bash
set -a; . ./.env.local; set +a

# public read (collections whose listRule is "")
curl -s "$PB_URL/api/collections/notes/records?sort=-created&perPage=20"
curl -s -G "$PB_URL/api/collections/notes/records" --data-urlencode 'filter=title ~ "Hello"'

# superuser token; send it as the Authorization header, WITHOUT "Bearer"
TOKEN=$(curl -s -X POST "$PB_URL/api/collections/_superusers/auth-with-password" \
  -H 'Content-Type: application/json' \
  -d "{\"identity\":\"$PB_ADMIN_EMAIL\",\"password\":\"$PB_ADMIN_PASSWORD\"}" | jq -r .token)

curl -s -X POST "$PB_URL/api/collections/notes/records" -H "Authorization: $TOKEN" \
  -H 'Content-Type: application/json' -d '{"title":"x","body":"y"}'                 # create
curl -s -X PATCH "$PB_URL/api/collections/notes/records/<id>" -H "Authorization: $TOKEN" \
  -H 'Content-Type: application/json' -d '{"body":"changed"}'                        # update
curl -s -X DELETE "$PB_URL/api/collections/notes/records/<id>" -H "Authorization: $TOKEN"
curl -s "$PB_URL/api/collections" -H "Authorization: $TOKEN"                          # list collections + fields
curl -s -X POST "$PB_URL/api/collections" -H "Authorization: $TOKEN" \
  -H 'Content-Type: application/json' -d @schema/detections.json                      # new collection
```

A superuser token lasts 1 day; fetch one per run, not per request. List responses look like
`{"page":1,"perPage":20,"totalItems":N,"totalPages":N,"items":[...]}` (`perPage` max 1000).
Filter operators: `=`, `!=`, `>`, `>=`, `<`, `<=`, `~` (contains), `!~`, with `&&`, `||` and
parentheses; strings in double quotes, dates as `"2026-11-28 10:00:00"`. Without permission the API
answers 403, or an empty list for list rules. Reference: https://pocketbase.io/docs/api-records/

### Python (only `requests`, already in requirements.txt)

```python
import os, time, requests

PB = os.environ.get("PB_URL", "https://cassini-db.andreidobrin.com")

def pb_session() -> requests.Session:
    s = requests.Session()
    r = s.post(f"{PB}/api/collections/_superusers/auth-with-password",
               json={"identity": os.environ["PB_ADMIN_EMAIL"], "password": os.environ["PB_ADMIN_PASSWORD"]})
    r.raise_for_status()
    s.headers["Authorization"] = r.json()["token"]          # no "Bearer"
    return s

def pb(s, method, path, **kw):
    for attempt in range(5):                                 # rate limit: back off on 429
        r = s.request(method, f"{PB}{path}", **kw)
        if r.status_code != 429:
            r.raise_for_status()
            return r.json() if r.content else None
        time.sleep(2 * (attempt + 1))
    r.raise_for_status()

s = pb_session()
rec = pb(s, "POST", "/api/collections/detections/records",
         json={"scene_id": "S1A_IW_GRDH_...", "lon": 27.95, "lat": 43.19, "length_m": 180, "score": 0.91})
rows = pb(s, "GET", "/api/collections/detections/records",
          params={"filter": 'scene_id = "S1A_IW_GRDH_..."', "sort": "-score", "perPage": 500})["items"]
```

Load `.env.local` yourself (e.g. `python-dotenv`, or `set -a; . ./.env.local; set +a` in the shell).
On the server those variables are already in the environment.

### A collection definition

```json
{
  "name": "detections",
  "type": "base",
  "listRule": "", "viewRule": "", "createRule": null, "updateRule": null, "deleteRule": null,
  "fields": [
    { "name": "scene_id", "type": "text", "required": true },
    { "name": "acquired", "type": "date" },
    { "name": "position", "type": "geoPoint" },
    { "name": "length_m", "type": "number" },
    { "name": "score", "type": "number" },
    { "name": "dark", "type": "bool" },
    { "name": "props", "type": "json" },
    { "name": "created", "type": "autodate", "onCreate": true },
    { "name": "updated", "type": "autodate", "onCreate": true, "onUpdate": true }
  ],
  "indexes": ["CREATE INDEX idx_detections_scene ON detections (scene_id)"]
}
```

Field types: `text`, `editor` (rich text), `number`, `bool`, `email`, `url`, `date`, `autodate`,
`select` (`"values":[...]`, `"maxSelect":1`), `json`, `file` (images, GeoJSON…; max size per field),
`relation` (`"collectionId":"<id of the target collection>"`, `"maxSelect":1`; read linked records
with `?expand=<field>`), `password` (write-only), `geoPoint` (value `{"lon":27.95,"lat":43.19}`).

To add one field without touching the others, `GET /api/collections/<name>`, append to `fields`, and
`PATCH` the whole `fields` array back. **A `PATCH` with `fields` replaces all fields** and drops the
data in any field you leave out.

### From a web app on the server

- Only **server code** may use `PB_ADMIN_EMAIL` / `PB_ADMIN_PASSWORD`. Browser code must never see
  them; it may call `PUBLIC_PB_URL` directly only for collections whose rules allow it (public reads).
- Use `PB_URL` (not the public URL) from server code.
- If the app logs end users in through its own server, pass the visitor's IP to PocketBase as an
  `X-Real-IP` header on that request, otherwise every visitor shares one rate limit and one lockout.

## 3. Rules

- No secrets in the repo: `.env.local` and `.env` are gitignored; `.env.example` holds names only.
- No real personal data. Vessel data (AIS, MMSI, IMO, ship names) is fine; people's names, emails or
  phone numbers are not.
- Rasters and other large files stay on disk (`cache/`, `runs/`) or in a PocketBase `file` field, not
  in git.
- Schema changes (new collection, new field, changed rule) go in the commit or PR message, and if a
  definition lives in `schema/*.json`, commit it.
- Hackathon rule: code is written during the event. Public open-source libraries are fine.
- Ideas marked 💬 in `TODO.md` are **not decided**: do not implement them until the team agrees.
  Write them down in `TODO.md` and `research/09-idei-din-todo.md` and leave the code alone.

## 4. Research: every claim has a source

`research/` explains, for each module and each planned feature, **what it does, why it works and
which tool it uses**, with a source behind every factual claim. The README, the pitch, the deck and
the dossier only state things that `research/` backs. Start at `research/README.md`. The gaps that
need the team are in `research/intrebari-deschise.md`. The files are in Romanian; keep writing them
in Romanian.

Every statement in `research/` carries one of these marks:

| Mark | Meaning |
|---|---|
| ✅ | backed by a linked source (ESA/EUSPA/EMSA, ITU, EU Council, a peer-reviewed paper…) |
| 🧮 | computed by us from public figures; the calculation is written out so anyone can redo it |
| ⚠️ | sources disagree or only partly support it, and the text says how |
| ❓ | a gap: no source found, or a decision the team still has to make |

Practice for agents and devs:

- **No guessing.** If you cannot find a source, write ❓ and add the question to
  `research/intrebari-deschise.md`. Do not fill the gap with a plausible number. Ask the team.
- **Link the primary source**: the ESA/Copernicus page, the ITU recommendation, the EU press
  release or the paper, not a blog that quotes it. Vendor figures (Windward, Kpler…) are marked ⚠️
  as vendor claims.
- **State a parameter exactly as it is in the code** (`k_std = 5.0`, `gate_m = 800`, …) and name the
  file. When you change a parameter or add a module, update its `research/` file in the same commit.
- **Write limits next to strengths.** Example: Sentinel-1 detection drops sharply for small boats. The
  jury will ask, and an answer we wrote down beats one we improvise.
- **Dated facts carry their date** (sanctions totals, satellite status, quotas): they change.
- **Prefer the CASSINI tools list** (https://www.cassini.eu/hackathons/node/104): Copernicus Data
  Space Ecosystem, KINEIS, Galileo/OSNMA, FlyPix, APEx. When we use something else, say why in
  `research/08-tool-uri-cassini.md`.
- **Synthetic data stays synthetic**: `SYNTH` names, `synthetic=1`, MMSIs starting with 900 and IMO
  numbers that fail the check digit (`shadowaudit/ais/imo.py`). Never attach an anomaly or a risk
  score to a real, valid IMO in a demo. Check with `imo.is_valid()` first.
