"""Where AIS is actually received, and where vessels habitually stop.

Both are learned from the AIS folder itself, so they describe the receiver network that produced
the data instead of an assumed footprint:

    coverage cells     0.05 deg; covered when >= 20 fixes from >= 2 distinct vessels fell in the cell
    anchorage cells    0.02 deg; an anchorage when >= 3 distinct vessels reported sog <= 0.5 kn there

A cell is the integer pair (i, j) = (floor(lon / size), floor(lat / size)).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

COVER_DEG = 0.05
COVER_MIN_FIXES = 20
COVER_MIN_VESSELS = 2
ANCHOR_DEG = 0.02
ANCHOR_MIN_VESSELS = 3
ANCHOR_MAX_SOG_KN = 0.5


def cell_of(lon: float, lat: float, size: float) -> tuple[int, int]:
    return (math.floor(lon / size), math.floor(lat / size))


def _tally(tracks: dict, size: float, sog_max: float | None = None) -> dict[tuple[int, int], dict[int, int]]:
    """cell -> {mmsi: number of fixes}, optionally only fixes slower than sog_max."""
    out: dict[tuple[int, int], dict[int, int]] = {}
    for m, tr in tracks.items():
        if len(tr.t) == 0:
            continue
        keep = np.ones(len(tr.t), bool) if sog_max is None else (np.nan_to_num(tr.sog, nan=99.0) <= sog_max)
        ci = np.floor(tr.lon[keep] / size).astype(int)
        cj = np.floor(tr.lat[keep] / size).astype(int)
        if len(ci) == 0:
            continue
        cells, counts = np.unique(np.stack([ci, cj], axis=1), axis=0, return_counts=True)
        for (i, j), n in zip(cells, counts):
            out.setdefault((int(i), int(j)), {})[m] = int(n)
    return out


def coverage_cells(tracks: dict, min_fixes: int = COVER_MIN_FIXES,
                   min_vessels: int = COVER_MIN_VESSELS) -> set[tuple[int, int]]:
    return {c for c, per in _tally(tracks, COVER_DEG).items()
            if sum(per.values()) >= min_fixes and len(per) >= min_vessels}


def anchorage_cells(tracks: dict, min_vessels: int = ANCHOR_MIN_VESSELS,
                    max_sog: float = ANCHOR_MAX_SOG_KN) -> set[tuple[int, int]]:
    return {c for c, per in _tally(tracks, ANCHOR_DEG, max_sog).items() if len(per) >= min_vessels}


def is_covered(lon: float, lat: float, cells: set, reach: int = 0) -> bool:
    """True when the cell, or any cell within `reach` cells of it, is a coverage cell.

    A shore station hears ships well beyond the 5 km cell where we happened to see other traffic,
    so callers pass reach > 0 (RuleSettings.coverage_reach_cells) to carry coverage outwards.
    """
    i, j = cell_of(lon, lat, COVER_DEG)
    return any((i + di, j + dj) in cells for di in range(-reach, reach + 1) for dj in range(-reach, reach + 1))


def in_anchorage(lon: float, lat: float, cells: set) -> bool:
    return cell_of(lon, lat, ANCHOR_DEG) in cells


def save_cells(path: Path, coverage: set, anchorages: set) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "coverage_deg": COVER_DEG, "anchorage_deg": ANCHOR_DEG,
        "coverage": sorted(map(list, coverage)), "anchorages": sorted(map(list, anchorages)),
    }))


def load_cells(path: Path) -> tuple[set, set]:
    d = json.loads(Path(path).read_text())
    return {tuple(c) for c in d["coverage"]}, {tuple(c) for c in d["anchorages"]}
