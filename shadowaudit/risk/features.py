"""Per-vessel behaviour features at an as-of date, from Global Fishing Watch events.

No-future rule: a feature vector for as-of date T uses only events with ``end <= T`` and
``start >= T - window``. An event that straddles T is dropped entirely, because its duration
contains the future. ``build`` refuses (``FutureDataError``) any input event that ends after T
unless the caller passed the events through ``window_events`` first. Identity history counts
only records first seen on or before T.

Region rule: the in-region features use only events whose position lies in ``REGION_BBOX``
(Black Sea incl. Sea of Azov, a provisional box), identically for sanctioned vessels and
comparison vessels. A vessel needs >= 1 in-region event to be scored (``n_events_in_region``).

Worldwide features (``*_world*``) use every event of the same vessel in the same pre-cutoff
window, wherever it happened. Reason: GFW only flags AIS gaps of >= 12 h that start >= 50
nautical miles from shore, which the Black Sea box almost never allows, so the in-region gap
features are all zero on real data (probe of 20 listed vessels, 2026-11-28).

Radar features (``ais_no_radar_return`` from ``shadowaudit/xref.py``) are NOT included: there
are no real processed Sentinel-1 passes to attach. ``radar_passes`` is always 0 (hook).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable, Sequence

from .gfw import Event, Identity

# Provisional (no source): lon 27.0-42.0 E, lat 40.9-47.4 N. Covers the Black Sea and the Sea
# of Azov; it also clips a little of the Turkish and Bulgarian coast and the Bosphorus mouth.
REGION_BBOX = (27.0, 40.9, 42.0, 47.4)  # (lon_min, lat_min, lon_max, lat_max)
DEFAULT_WINDOW_DAYS = 180  # provisional
DEFAULT_MIN_AIS_DAYS = 30  # provisional
RU_FLAG = "RUS"
RATE_DAYS = 30.0  # counts are normalised per 30 AIS days

# Inputs of the model (log1p is applied in model.py to every name except the shares).
# Columns with zero variance on the TRAIN rows are dropped at fit time (train.py) and listed in
# the report. ``encounters_per30`` is computed but is not a model input: GFW returned no
# encounter for the listed vessels we sampled (see research/10-scor-ai.md).
MODEL_FEATURES = (
    "gaps_per30", "gap_hours_per30", "gaps_intentional_per30", "max_gap_hours",
    "loitering_per30", "loitering_hours_per30",
    "port_visits_per30", "port_visits_ru_per30", "share_port_visits_ru",
    "gaps_world_per30", "gap_hours_world_per30", "loitering_world_per30",
    "loitering_hours_world_per30", "port_visits_ru_world_per30",
    "n_identities", "n_flags", "n_names",
)
SHARE_FEATURES = ("share_port_visits_ru",)

# Named input sets, defined only here. Why ``no_region_volume`` is the default: comparison
# vessels were picked from vessels present in the Black Sea box in 4 sampled 7-day periods, so
# they are frequent Black Sea visitors by construction, while positives only need >= 1 in-region
# event. The in-region VOLUME inputs (how much they loiter / call at ports in the box) are
# therefore distorted by the control sampling itself. Caveat: the worldwide rates also contain
# the in-region events (``world`` = every event of the vessel), so this set reduces the
# distortion, it does not remove it.
REGION_VOLUME_FEATURES = ("loitering_per30", "loitering_hours_per30", "port_visits_per30",
                          "port_visits_ru_per30")
IDENTITY_FEATURES = ("n_identities", "n_flags", "n_names")
WORLD_FEATURES = ("gaps_world_per30", "gap_hours_world_per30", "loitering_world_per30",
                  "loitering_hours_world_per30", "port_visits_ru_world_per30")
FEATURE_SETS = {
    "all": MODEL_FEATURES,
    "no_region_volume": tuple(n for n in MODEL_FEATURES if n not in REGION_VOLUME_FEATURES),
    "identity_only": IDENTITY_FEATURES,
    "world_only": WORLD_FEATURES,
}
DEFAULT_FEATURE_SET = "no_region_volume"


def feature_names(feature_set: str = DEFAULT_FEATURE_SET,
                  exclude: Sequence[str] = ()) -> tuple:
    """Inputs of a named set minus ``exclude``; unknown names raise ``ValueError``."""
    if feature_set not in FEATURE_SETS:
        raise ValueError(f"unknown feature set {feature_set!r}; known: {sorted(FEATURE_SETS)}")
    bad = [n for n in exclude if n not in MODEL_FEATURES]
    if bad:
        raise ValueError(f"unknown feature(s) to exclude: {bad}")
    names = tuple(n for n in FEATURE_SETS[feature_set] if n not in set(exclude))
    if not names:
        raise ValueError("no model inputs left after the exclusions")
    return names
RAW_COUNTS = (
    "n_gaps", "gap_hours", "n_gaps_intentional", "max_gap_hours", "n_loitering",
    "loitering_hours", "n_encounters", "n_port_visits", "n_port_visits_ru",
    "share_port_visits_ru", "n_gaps_world", "gap_hours_world", "n_loitering_world",
    "loitering_hours_world", "n_port_visits_world", "n_port_visits_ru_world",
    "n_identities", "n_flags", "n_names",
)

STATUS_OK = "ok"
STATUS_INSUFFICIENT = "insufficient_data"  # "date insuficiente"
STATUS_NOT_FOUND = "not_found"
STATUS_NO_REGION = "not_in_region"


class FutureDataError(ValueError):
    """An event that ends after the as-of date reached ``build``."""


def as_instant(d: date | datetime | str) -> datetime:
    """A tz-aware UTC instant. A bare date means 00:00 UTC of that day (the conservative choice:
    nothing from the cutoff day itself is used)."""
    if isinstance(d, str):
        d = datetime.fromisoformat(d.replace("Z", "+00:00")) if "T" in d else date.fromisoformat(d)
    if isinstance(d, datetime):
        return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)
    return datetime.combine(d, time(0, 0), tzinfo=timezone.utc)


def in_region(ev: Event, bbox: Sequence[float] = REGION_BBOX) -> bool:
    if ev.lat is None or ev.lon is None:
        return False
    lon_min, lat_min, lon_max, lat_max = bbox
    return lon_min <= ev.lon <= lon_max and lat_min <= ev.lat <= lat_max


class WindowedEvents(tuple):
    """Events already cut to [asof - window, asof]; the only input ``build`` accepts as
    pre-filtered. Carries the as-of instant and window it was cut for."""

    asof: datetime
    window_days: int

    def __new__(cls, events: Iterable[Event], asof: datetime, window_days: int):
        obj = super().__new__(cls, events)
        obj.asof, obj.window_days = asof, window_days
        return obj


def window_events(events: Iterable[Event], asof: date | datetime | str,
                  window_days: int = DEFAULT_WINDOW_DAYS) -> WindowedEvents:
    """Keep events fully inside [asof - window, asof]. Straddling events are dropped whole."""
    t = as_instant(asof)
    lo = t - timedelta(days=window_days)
    return WindowedEvents((e for e in events if e.end <= t and e.start >= lo), t, window_days)


def ais_days(identities: Iterable[Identity], asof: date | datetime | str,
             window_days: int = DEFAULT_WINDOW_DAYS) -> float:
    """Days in the window covered by at least one identity's transmission range (union, not
    sum), clipped at the as-of date. A missing ``last_seen`` is read as "still transmitting"."""
    t = as_instant(asof)
    lo = t - timedelta(days=window_days)
    spans = []
    for idn in identities:
        if idn.first_seen is None or idn.first_seen > t:
            continue
        a = max(idn.first_seen, lo)
        b = min(idn.last_seen or t, t)
        if b > a:
            spans.append((a, b))
    spans.sort()
    total = 0.0
    cur_a = cur_b = None
    for a, b in spans:
        if cur_b is None or a > cur_b:
            if cur_b is not None:
                total += (cur_b - cur_a).total_seconds()
            cur_a, cur_b = a, b
        else:
            cur_b = max(cur_b, b)
    if cur_b is not None:
        total += (cur_b - cur_a).total_seconds()
    return total / 86400.0


@dataclass
class FeatureResult:
    asof: datetime
    window_days: int
    raw: dict  # raw counts / hours, for the explanation
    inputs: dict  # MODEL_FEATURES -> value (rates per 30 AIS days, before log1p)
    ais_days: float
    event_ids: list = field(default_factory=list)  # ids of every event used (region + world)
    n_events_in_region: int = 0
    event_days: int = 0  # distinct UTC days on which a used event starts or ends
    radar_passes: int = 0  # hook: radar features not included (no real passes)
    status: str = STATUS_OK


def build(events: Sequence[Event] | WindowedEvents, identities: Sequence[Identity],
          asof: date | datetime | str, window_days: int = DEFAULT_WINDOW_DAYS,
          min_ais_days: float = DEFAULT_MIN_AIS_DAYS,
          bbox: Sequence[float] = REGION_BBOX) -> FeatureResult:
    """Feature vector of one vessel at ``asof``.

    ``events`` must be either the output of ``window_events(events, asof, window_days)`` or a
    plain sequence with no event ending after ``asof`` (otherwise ``FutureDataError``).
    """
    t = as_instant(asof)
    if isinstance(events, WindowedEvents):
        if events.asof != t or events.window_days != window_days:
            raise FutureDataError(
                f"events were windowed for {events.asof:%Y-%m-%d}/{events.window_days} d, "
                f"not {t:%Y-%m-%d}/{window_days} d")
        win = events
    else:
        late = [e.id for e in events if e.end > t]
        if late:
            raise FutureDataError(
                f"{len(late)} event(s) end after the as-of date {t:%Y-%m-%d} "
                f"(first: {late[0]}); pass them through features.window_events first")
        win = window_events(events, t, window_days)
    for e in win:  # defensive: never let a future event through
        if e.end > t:
            raise FutureDataError(f"event {e.id} ends after {t:%Y-%m-%d}")

    world = list(win)
    used = [e for e in world if in_region(e, bbox)]
    gaps = [e for e in used if e.kind == "gap"]
    loit = [e for e in used if e.kind == "loitering"]
    enc = [e for e in used if e.kind == "encounter"]
    ports = [e for e in used if e.kind == "port_visit"]
    ports_ru = [e for e in ports if (e.port_flag or "").upper() == RU_FLAG]
    w_gaps = [e for e in world if e.kind == "gap"]
    w_loit = [e for e in world if e.kind == "loitering"]
    w_ports = [e for e in world if e.kind == "port_visit"]
    w_ports_ru = [e for e in w_ports if (e.port_flag or "").upper() == RU_FLAG]

    def hours(evs):
        return float(sum((e.duration_h if e.duration_h is not None
                          else (e.end - e.start).total_seconds() / 3600) for e in evs))

    known = [i for i in identities if i.first_seen is not None and i.first_seen <= t]
    raw = {
        "n_gaps": len(gaps),
        "gap_hours": hours(gaps),
        "n_gaps_intentional": sum(1 for e in gaps if e.intentional is True),
        "max_gap_hours": max((hours([e]) for e in gaps), default=0.0),
        "n_loitering": len(loit),
        "loitering_hours": hours(loit),
        "n_encounters": len(enc),
        "n_port_visits": len(ports),
        "n_port_visits_ru": len(ports_ru),
        "share_port_visits_ru": (len(ports_ru) / len(ports)) if ports else 0.0,
        "n_gaps_world": len(w_gaps),
        "gap_hours_world": hours(w_gaps),
        "n_loitering_world": len(w_loit),
        "loitering_hours_world": hours(w_loit),
        "n_port_visits_world": len(w_ports),
        "n_port_visits_ru_world": len(w_ports_ru),
        "n_identities": len({i.vessel_id for i in known}),
        "n_flags": len({i.flag for i in known if i.flag}),
        "n_names": len({(i.shipname or "").strip().upper() for i in known if i.shipname}),
    }
    days = ais_days(identities, t, window_days)
    scale = RATE_DAYS / max(days, 1.0)
    inputs = {
        "gaps_per30": raw["n_gaps"] * scale,
        "gap_hours_per30": raw["gap_hours"] * scale,
        "gaps_intentional_per30": raw["n_gaps_intentional"] * scale,
        "max_gap_hours": raw["max_gap_hours"],
        "loitering_per30": raw["n_loitering"] * scale,
        "loitering_hours_per30": raw["loitering_hours"] * scale,
        "encounters_per30": raw["n_encounters"] * scale,
        "port_visits_per30": raw["n_port_visits"] * scale,
        "port_visits_ru_per30": raw["n_port_visits_ru"] * scale,
        "share_port_visits_ru": raw["share_port_visits_ru"],
        "gaps_world_per30": raw["n_gaps_world"] * scale,
        "gap_hours_world_per30": raw["gap_hours_world"] * scale,
        "loitering_world_per30": raw["n_loitering_world"] * scale,
        "loitering_hours_world_per30": raw["loitering_hours_world"] * scale,
        "port_visits_ru_world_per30": raw["n_port_visits_ru_world"] * scale,
        "n_identities": float(raw["n_identities"]),
        "n_flags": float(raw["n_flags"]),
        "n_names": float(raw["n_names"]),
    }
    status = STATUS_OK if days >= min_ais_days else STATUS_INSUFFICIENT
    return FeatureResult(asof=t, window_days=window_days, raw=raw, inputs=inputs, ais_days=days,
                         event_ids=[e.id for e in world], n_events_in_region=len(used),
                         event_days=event_days(world), radar_passes=0, status=status)


def event_days(events: Iterable[Event]) -> int:
    """Distinct UTC days on which an event starts or ends. A second, honest coverage basis next
    to ``ais_days``: GFW only produces events where it had AIS, so these are days with evidence
    of transmission. It undercounts quiet days at sea (no event does not mean no AIS)."""
    days = set()
    for e in events:
        days.add(e.start.date())
        days.add(e.end.date())
    return len(days)


def vector(fr: FeatureResult, names: Sequence[str] = MODEL_FEATURES) -> list[float]:
    return [float(fr.inputs[n]) for n in names]
