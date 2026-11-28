"""Ship detection on Sentinel-1 VV intensity with a two-parameter CFAR test.

For every sea pixel, the clutter statistics come from a square window around it with a smaller
guard square cut out, so the ship itself does not inflate its own background. Land is excluded
from those statistics. A pixel is a candidate when it stands well above the clutter both in
standard deviations and in dB. Connected candidates form a target, which is kept when it has a
bright enough peak and a plausible ship length.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
from scipy import ndimage

ROD = float(np.sqrt(12.0))  # a uniform rod of length L has std L/sqrt(12) along its axis


@dataclass
class DetectorSettings:
    window_px: int = 51        # outer window (about 1 km at 20 m)
    guard_px: int = 15         # guard square excluded from the clutter estimate
    k_std: float = 5.0         # candidate if intensity > mean + k * std
    min_db: float = 5.0        # ... and at least this many dB above the mean
    peak_db: float = 11.0      # a target needs one pixel at least this far above the mean
    core_db: float = 8.0       # size is measured on pixels within this many dB of the peak
    min_len_m: float = 20.0
    max_len_m: float = 400.0
    shore_buffer_m: float = 1000.0  # ignore everything this close to land (piers, breakwaters, coast)
    edge_buffer_m: float = 1000.0   # ... or this close to the edge of the imaged area (no-data border)
    sidelobe_radius_m: float = 400.0  # a much weaker target this close to a bright one is its sidelobe
    sidelobe_db: float = 12.0         # ... when it is at least this many dB fainter


@dataclass
class Target:
    id: str
    row: float
    col: float
    lon: float
    lat: float
    length_m: float
    width_m: float
    heading_deg: float   # orientation of the long axis, 0-180 from grid north
    peak_db: float       # peak above local clutter
    pixels: int
    shore_km: float

    def as_dict(self):
        return asdict(self)


def _box_sum(a: np.ndarray, size: int) -> np.ndarray:
    return ndimage.uniform_filter(a, size=size, mode="constant") * (size * size)


def clutter_stats(img: np.ndarray, valid: np.ndarray, s: DetectorSettings):
    """Local mean and std of valid pixels in the outer window minus the guard window."""
    x = np.where(valid, img, 0.0).astype(np.float64)
    v = valid.astype(np.float64)
    n = _box_sum(v, s.window_px) - _box_sum(v, s.guard_px)
    s1 = _box_sum(x, s.window_px) - _box_sum(x, s.guard_px)
    s2 = _box_sum(x * x, s.window_px) - _box_sum(x * x, s.guard_px)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = s1 / n
        std = np.sqrt(np.maximum(s2 / n - mean * mean, 0.0))
    enough = n > 0.3 * (s.window_px ** 2 - s.guard_px ** 2)
    mean[~enough] = np.nan
    std[~enough] = np.nan
    return mean, std


def _shape(rows, cols, pixel_m):
    """Length, width and orientation of a blob from its second moments."""
    if len(rows) < 2:
        return pixel_m, pixel_m, 0.0
    cov = np.cov(np.vstack([cols, -rows]))
    evals, evecs = np.linalg.eigh(cov)
    major = evecs[:, 1]
    length = max(pixel_m, ROD * np.sqrt(max(evals[1], 0)) * pixel_m)
    width = max(pixel_m, ROD * np.sqrt(max(evals[0], 0)) * pixel_m)
    heading = (np.degrees(np.arctan2(major[0], major[1])) + 360) % 180
    return float(length), float(width), float(heading)


def detect(img: np.ndarray, sea: np.ndarray, shore_m: np.ndarray, pixel_m: float, to_lonlat,
           s: DetectorSettings | None = None) -> list[Target]:
    s = s or DetectorSettings()
    valid = sea & np.isfinite(img) & (img > 0)
    mean, std = clutter_stats(img, valid, s)
    imaged = np.isfinite(img) & (img > 0)
    edge_m = ndimage.distance_transform_edt(imaged) * pixel_m
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio_db = 10 * np.log10(img / mean)
        cand = (valid & (shore_m > s.shore_buffer_m) & (edge_m > s.edge_buffer_m)
                & (img > mean + s.k_std * std) & (ratio_db > s.min_db))
    labels, count = ndimage.label(cand, structure=np.ones((3, 3)))
    if count == 0:
        return []
    targets: list[Target] = []
    for i, sl in enumerate(ndimage.find_objects(labels), start=1):
        rr, cc = np.nonzero(labels[sl] == i)
        rr = rr + sl[0].start
        cc = cc + sl[1].start
        peak = float(np.nanmax(ratio_db[rr, cc]))
        if peak < s.peak_db:
            continue
        # Measure size on the bright core only: the sidelobe glare around a strong return
        # passes the CFAR test too and would make every ship look far too long.
        core = ratio_db[rr, cc] >= peak - s.core_db
        length, width, heading = _shape(rr[core].astype(float), cc[core].astype(float), pixel_m)
        if not (s.min_len_m <= length <= s.max_len_m):
            continue
        w = img[rr, cc]
        r, c = float(np.average(rr, weights=w)), float(np.average(cc, weights=w))
        lon, lat = to_lonlat(r, c)
        targets.append(Target(
            id="", row=r, col=c, lon=round(float(lon), 5), lat=round(float(lat), 5),
            length_m=round(length), width_m=round(width), heading_deg=round(heading),
            peak_db=round(peak, 1), pixels=len(rr),
            shore_km=round(float(shore_m[int(r), int(c)]) / 1000, 2),
        ))
    targets = _drop_sidelobes(targets, pixel_m, s)
    targets.sort(key=lambda t: (-t.lat, t.lon))
    for n, t in enumerate(targets, start=1):
        t.id = f"T{n:03d}"
    return targets


def _drop_sidelobes(targets: list[Target], pixel_m: float, s: DetectorSettings) -> list[Target]:
    """Remove faint targets sitting right next to a far brighter one (its sidelobes or ghost)."""
    keep = []
    r_px = s.sidelobe_radius_m / pixel_m
    for t in targets:
        shadowed = any(o is not t and o.peak_db - t.peak_db >= s.sidelobe_db
                       and np.hypot(o.row - t.row, o.col - t.col) <= r_px for o in targets)
        if not shadowed:
            keep.append(t)
    return keep
