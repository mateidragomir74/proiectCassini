"""Small client for the Global Fishing Watch (GFW) API v3.

Used to fetch the historical behaviour (AIS gaps, loitering, port visits, encounters) of
vessels identified by IMO number.

LICENCE: GFW API data is CC BY-NC 4.0, NON-COMMERCIAL USE ONLY. Anything that shows or ships
this data must carry the attribution in ``ATTRIBUTION``.
https://globalfishingwatch.org/our-apis/documentation/docs/license-rate-limits

The token is read from ``GFW_API_TOKEN`` or ``.env.local`` and is only ever sent in the
``Authorization`` header. It is never logged, cached, or put in an error message or repr.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

import requests

ATTRIBUTION = "Powered by Global Fishing Watch"
BASE_URL = "https://gateway.api.globalfishingwatch.org/v3"
TOKEN_ENV = "GFW_API_TOKEN"
TOKEN_URL = "https://globalfishingwatch.org/our-apis/tokens"

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_DIR = REPO_ROOT / "data" / "gfw"
DEFAULT_ENV_FILE = REPO_ROOT / ".env.local"

IDENTITY_DATASET = "public-global-vessel-identity:latest"
PRESENCE_DATASET = "public-global-presence:latest"
EVENT_DATASETS = {
    "gap": "public-global-gaps-events:latest",
    "loitering": "public-global-loitering-events:latest",
    "port_visit": "public-global-port-visits-events:latest",
    "encounter": "public-global-encounters-events:latest",
}
ALL_KINDS = tuple(EVENT_DATASETS)
VESSELS_PER_CALL = 20
IDS_PER_IDENTITY_CALL = 50
PAGE_LIMIT = 1000  # GET /events accepted limit=1000 on 2026-11-28; nextOffset is still followed
MAX_TRIES = 5
# Classifier labels that say nothing about what the vessel is; shiptype_at skips them when a
# real type exists for a nearby year.
UNINFORMATIVE_TYPES = {"INACTIVE", "INSUFFICIENT_DATA"}
# Numeric fields that the real gap sub-object returns as strings (seen 2026-11-28).
GAP_NUMERIC = ("distanceKm", "durationHours", "impliedSpeedKnots", "positions12HoursBeforeSat",
               "positionsPerDaySatReception")


class GFWError(RuntimeError):
    """Any failure talking to GFW. Messages never contain the token."""


class MissingToken(GFWError):
    def __init__(self) -> None:
        super().__init__(
            f"No Global Fishing Watch token found. Create a free token at {TOKEN_URL} and put "
            f"{TOKEN_ENV}=<token> in .env.local at the repo root (or set it in the environment)."
        )


# ---------------------------------------------------------------- data classes

@dataclass(frozen=True)
class Identity:
    vessel_id: str
    ssvid: str | None
    shipname: str | None
    flag: str | None
    imo: str
    shiptype: str | None
    first_seen: datetime | None
    last_seen: datetime | None
    # GFW classifier types by year: ((name, year_from, year_to), ...); from combinedSourcesInfo
    shiptypes: tuple = ()

    def shiptype_at(self, year: int) -> str | None:
        """The GFW type valid in ``year``. A type whose range covers the year wins; INACTIVE and
        INSUFFICIENT_DATA lose to a real type of the nearest year (the earlier one on a tie);
        without ranges, ``shiptype``."""
        if not self.shiptypes:
            return self.shiptype

        def dist(t):
            _, a, b = t
            a = a if a is not None else -10**6
            b = b if b is not None else 10**6
            return 0 if a <= year <= b else min(abs(year - a), abs(year - b))

        def bad(t):
            return str(t[0]).upper() in UNINFORMATIVE_TYPES

        # equal distance: the earlier range wins (known before a cutoff in ``year``)
        return sorted(self.shiptypes, key=lambda t: (bad(t), dist(t), t[2] or 0))[0][0]


def vessel_type(identities: Sequence[Identity], year: int) -> str | None:
    """One GFW type per vessel for ``year``: the most common informative type among the
    identities whose type ranges cover ``year`` (all identities if none does; ties:
    alphabetical); an uninformative type only if nothing else exists."""
    def covers(i: Identity) -> bool:
        return any((a if a is not None else -10**6) <= year <= (b if b is not None else 10**6)
                   for _, a, b in i.shiptypes)

    voters = [i for i in identities if covers(i)] or list(identities)
    names = [str(n).upper() for n in (i.shiptype_at(year) for i in voters) if n]
    good = [n for n in names if n not in UNINFORMATIVE_TYPES] or names
    if not good:
        return None
    counts: dict[str, int] = {}
    for n in good:
        counts[n] = counts.get(n, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


@dataclass(frozen=True)
class PresenceRow:
    """One vessel in a 4Wings presence report (vessel present in the polygon in the period)."""
    vessel_id: str
    imo: str
    vessel_type: str | None
    flag: str | None
    ssvid: str | None
    shipname: str | None
    hours: float | None
    entry: datetime | None
    exit: datetime | None


@dataclass(frozen=True)
class Event:
    id: str
    kind: str  # gap | loitering | port_visit | encounter
    start: datetime
    end: datetime
    lat: float | None
    lon: float | None
    vessel_id: str | None
    distance_from_shore_km: float | None
    duration_h: float | None
    detail: dict = field(default_factory=dict)  # the type-specific sub-object, raw

    @property
    def intentional(self) -> bool | None:
        """Gap only: GFW's intentional-disabling flag, None if absent."""
        if self.kind != "gap":
            return None
        v = self.detail.get("intentionalDisabling")
        return None if v is None else bool(v)

    def _anchorage(self) -> dict:
        return (self.detail.get("startAnchorage") or {}) if self.kind == "port_visit" else {}

    @property
    def port_flag(self) -> str | None:
        return self._anchorage().get("flag")

    @property
    def port_name(self) -> str | None:
        return self._anchorage().get("name")

    @property
    def port_id(self) -> str | None:
        return self._anchorage().get("id")

    @property
    def encounter_type(self) -> str | None:
        return self.detail.get("type") if self.kind == "encounter" else None


# ---------------------------------------------------------------- pure parsing

def _dt(value: Any) -> datetime | None:
    if not value:
        return None
    d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)


def _num(value: Any) -> float | None:
    return None if value is None else float(value)


def _year(v: Any) -> int | None:
    try:
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None


def parse_identities(data: dict, imo: str | None = None) -> list[Identity]:
    """Every selfReportedInfo record (one per identity). If ``imo`` is given, records with a
    different IMO are dropped, so a free-text hit on another field cannot leak in. A record
    without a self-reported IMO takes the entry's registry IMO when the registry has exactly one
    (GFW's IMO search also matches ``registryInfo.imo``)."""
    want = None if imo is None else str(imo).strip()
    out: list[Identity] = []
    seen: set[str] = set()
    for entry in data.get("entries") or []:
        # The ship type is not on the AIS record: it sits in combinedSourcesInfo, per vessel id,
        # as ranges of years (not sorted; INACTIVE shows up for single years).
        ranges: dict[str, tuple] = {}
        for c in entry.get("combinedSourcesInfo") or []:
            rs = tuple((t["name"], _year(t.get("yearFrom")), _year(t.get("yearTo")))
                       for t in c.get("shiptypes") or [] if t.get("name"))
            if c.get("vesselId") and rs:
                ranges[c["vesselId"]] = rs
        reg_imos = {str(r.get("imo") or "").strip() for r in entry.get("registryInfo") or []}
        reg_imos.discard("")
        reg_imo = next(iter(reg_imos)) if len(reg_imos) == 1 else ""
        for rec in entry.get("selfReportedInfo") or []:
            rec_imo = str(rec.get("imo") or "").strip() or reg_imo
            if want is not None and rec_imo != want:
                continue
            if not rec.get("id") or not rec_imo or rec["id"] in seen:
                continue
            seen.add(rec["id"])  # the same identity can come back under two entries
            rs = ranges.get(rec["id"], ())
            latest = None
            if rs:  # most recent informative type, for display; models use shiptype_at(year)
                latest = max(rs, key=lambda t: (str(t[0]).upper() not in UNINFORMATIVE_TYPES,
                                                t[2] or 0))[0]
            out.append(Identity(
                vessel_id=rec["id"], ssvid=rec.get("ssvid"), shipname=rec.get("shipname"),
                flag=rec.get("flag"), imo=rec_imo,
                shiptype=rec.get("shiptype") or latest,
                first_seen=_dt(rec.get("transmissionDateFrom")),
                last_seen=_dt(rec.get("transmissionDateTo")),
                shiptypes=rs,
            ))
    return out


def _flt(v: Any) -> Any:
    try:
        return float(v)
    except (TypeError, ValueError):
        return v


def parse_presence(data: dict) -> list[PresenceRow]:
    """Rows of a 4Wings report grouped by vessel id. Real shape (2026-11-28):
    ``entries[0]["public-global-presence:v5.0"] = [{vesselId, imo, vesselType, hours, ...}]``."""
    out: list[PresenceRow] = []
    for entry in data.get("entries") or []:
        for rows in entry.values():
            for r in rows or []:
                vid = r.get("vesselId") or r.get("vessel_id")
                if not vid:
                    continue
                out.append(PresenceRow(
                    vessel_id=vid, imo=str(r.get("imo") or "").strip(),
                    vessel_type=(r.get("vesselType") or r.get("vessel_type") or None),
                    flag=r.get("flag") or None, ssvid=r.get("mmsi") or None,
                    shipname=r.get("shipName") or None, hours=_num(r.get("hours")),
                    entry=_dt(r.get("entryTimestamp")), exit=_dt(r.get("exitTimestamp"))))
    return out


def parse_events(data: dict) -> list[Event]:
    out: list[Event] = []
    for e in data.get("entries") or []:
        kind = e.get("type")
        start, end = _dt(e.get("start")), _dt(e.get("end"))
        if kind is None or start is None or end is None:
            continue
        detail = e.get(kind)
        detail = dict(detail) if isinstance(detail, dict) else {}
        if kind == "gap":
            for k in GAP_NUMERIC:
                if k in detail:
                    detail[k] = _flt(detail[k])
        if kind == "port_visit":
            dur = detail.get("durationHrs")
        elif kind == "loitering":
            dur = detail.get("totalTimeHours")
        elif kind == "gap":
            dur = detail.get("durationHours")  # real field (2026-11-28), a float
        else:
            dur = None
        if dur is None:
            dur = (end - start).total_seconds() / 3600
        pos = e.get("position") or {}
        out.append(Event(
            id=e.get("id"), kind=kind, start=start, end=end,
            lat=_num(pos.get("lat")), lon=_num(pos.get("lon")),
            vessel_id=(e.get("vessel") or {}).get("id"),
            distance_from_shore_km=_num((e.get("distances") or {}).get("startDistanceFromShoreKm")),
            duration_h=float(dur), detail=detail,
        ))
    return out


# ---------------------------------------------------------------- token

def load_token(env_file: Path | str | None = None) -> str:
    tok = os.environ.get(TOKEN_ENV, "").strip()
    if tok:
        return tok
    path = Path(env_file) if env_file is not None else DEFAULT_ENV_FILE
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            if key.strip().removeprefix("export ").strip() == TOKEN_ENV:
                val = val.strip().strip("'\"")
                if val:
                    return val
    raise MissingToken()


# ---------------------------------------------------------------- client

def _day(d: date | datetime | str) -> str:
    return d.strftime("%Y-%m-%d") if isinstance(d, (date, datetime)) else str(d)[:10]


class GFW:
    def __init__(
        self,
        token: str | None = None,
        *,
        cache_dir: Path | str | None = None,
        session: Any = None,
        sleep: Callable[[float], None] = time.sleep,
        pause: float = 0.2,
        env_file: Path | str | None = None,
        timeout: float = 60.0,
    ) -> None:
        self._token = token
        self._env_file = env_file
        self.cache_dir = Path(cache_dir) if cache_dir is not None else DEFAULT_CACHE_DIR
        self.session = session if session is not None else requests.Session()
        self._sleep = sleep
        self.pause = pause
        self.timeout = timeout
        self.requests_made = 0  # network calls, retries included
        self.cache_hits = 0

    def __repr__(self) -> str:
        return f"GFW(cache_dir={str(self.cache_dir)!r}, requests_made={self.requests_made})"

    __str__ = __repr__

    # -- low level
    @staticmethod
    def _key(path: str, params: Sequence[tuple[str, str]], method: str = "GET",
             body: dict | None = None) -> str:
        canon = method + "\n" + path + "\n" + "&".join(f"{k}={v}" for k, v in sorted(params))
        if method != "GET":  # GET keys keep their original form, so old cache files still hit
            canon += "\n" + json.dumps(body, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canon.encode("utf-8")).hexdigest()

    def _get(self, path: str, params: Sequence[tuple[str, str]]) -> dict:
        return self._request("GET", path, params)

    def _post(self, path: str, params: Sequence[tuple[str, str]], body: dict) -> dict:
        return self._request("POST", path, params, body)

    def _request(self, method: str, path: str, params: Sequence[tuple[str, str]],
                 body: dict | None = None) -> dict:
        key = self._key(path, params, method, body)
        cache_file = self.cache_dir / f"{key}.json"
        if cache_file.is_file():
            self.cache_hits += 1
            return json.loads(cache_file.read_text(encoding="utf-8"))
        if self._token is None:
            self._token = load_token(self._env_file)
        if self.requests_made:
            self._sleep(self.pause)
        data = self._fetch(path, params, method, body)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = cache_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(cache_file)
        return data

    def _fetch(self, path: str, params: Sequence[tuple[str, str]], method: str = "GET",
               body: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self._token}"}
        url = BASE_URL + path
        for attempt in range(1, MAX_TRIES + 1):
            self.requests_made += 1
            try:
                if method == "GET":
                    resp = self.session.get(url, params=list(params), headers=headers,
                                            timeout=self.timeout)
                else:
                    resp = self.session.post(url, params=list(params), headers=headers,
                                             json=body, timeout=self.timeout)
            except requests.RequestException as exc:
                retry_after = None
                reason = type(exc).__name__
            else:
                status = resp.status_code
                retry_after = (getattr(resp, "headers", None) or {}).get("Retry-After")
                reason = f"HTTP {status}"
                if status in (200, 201):  # POST /v3/events answers 201
                    return resp.json()
                if status in (401, 403):
                    raise GFWError(f"GFW rejected the token ({reason}) for {path}")
                if status != 429 and status < 500:
                    raise GFWError(f"GFW request failed ({reason}) for {path}")
            if attempt == MAX_TRIES:
                raise GFWError(f"GFW request failed after {MAX_TRIES} tries ({reason}) for {path}")
            try:
                wait = float(retry_after) if retry_after is not None else 2.0 ** (attempt - 1)
            except ValueError:
                wait = 2.0 ** (attempt - 1)
            self._sleep(wait)
        raise AssertionError("unreachable")

    # -- API
    def search_imo(self, imo: str | int) -> list[Identity]:
        imo = str(imo).strip()
        params = [("datasets[0]", IDENTITY_DATASET), ("where", f'imo="{imo}"'), ("limit", "50")]
        return parse_identities(self._get("/vessels/search", params), imo=imo)

    def identities_by_vessel_id(self, vessel_ids: Iterable[str]) -> list[Identity]:
        """``GET /v3/vessels?ids[...]``: every identity of the vessels behind these GFW ids
        (an entry carries all selfReportedInfo records of its vessel), batched and cached."""
        ids = list(dict.fromkeys(vessel_ids))
        out: list[Identity] = []
        seen: set[str] = set()
        for i in range(0, len(ids), IDS_PER_IDENTITY_CALL):
            chunk = ids[i:i + IDS_PER_IDENTITY_CALL]
            params = [("datasets[0]", IDENTITY_DATASET)]
            params += [(f"ids[{j}]", v) for j, v in enumerate(chunk)]
            for idn in parse_identities(self._get("/vessels", params)):
                if idn.vessel_id not in seen:
                    seen.add(idn.vessel_id)
                    out.append(idn)
        return out

    def presence_report(self, geometry: dict, start: date | datetime | str,
                        end: date | datetime | str) -> list[PresenceRow]:
        """Vessels present in ``geometry`` between ``start`` and ``end`` (4Wings report on
        ``public-global-presence``, grouped by vessel id: one row per vessel id). GFW runs one
        report per user at a time and times out after 100 s, so keep periods short (7 days over
        the Black Sea box took ~2 s on 2026-11-28)."""
        params = [("datasets[0]", PRESENCE_DATASET), ("group-by", "VESSEL_ID"),
                  ("date-range", f"{_day(start)},{_day(end)}"),
                  ("temporal-resolution", "ENTIRE"), ("spatial-resolution", "LOW"),
                  ("spatial-aggregation", "true"), ("format", "JSON")]
        return parse_presence(self._post("/4wings/report", params, {"geojson": geometry}))

    def events(
        self,
        vessel_ids: Iterable[str],
        start: date | datetime | str,
        end: date | datetime | str,
        kinds: Sequence[str] = ALL_KINDS,
    ) -> list[Event]:
        ids = list(dict.fromkeys(vessel_ids))
        out: list[Event] = []
        for kind in kinds:
            dataset = EVENT_DATASETS[kind]
            for i in range(0, len(ids), VESSELS_PER_CALL):
                chunk = ids[i:i + VESSELS_PER_CALL]
                offset: int | None = 0
                while offset is not None:
                    params = [("datasets[0]", dataset), ("start-date", _day(start)),
                              ("end-date", _day(end)), ("limit", str(PAGE_LIMIT)),
                              ("offset", str(offset))]
                    params += [(f"vessels[{j}]", v) for j, v in enumerate(chunk)]
                    data = self._get("/events", params)
                    out.extend(parse_events(data))
                    offset = data.get("nextOffset")
        return out
