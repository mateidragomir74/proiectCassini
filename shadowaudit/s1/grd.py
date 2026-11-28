"""Read the VV band of a GRD scene onto an area's metric grid.

GRD images are in radar geometry and carry ground control points (GCPs) instead of a map transform.
We only fetch the part of the image that covers the area: the GCPs are inverted to find that pixel
window, the window is read at a reduced resolution close to the target pixel size, and then warped
onto the grid with the GCPs shifted to the window.
"""
from __future__ import annotations

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.control import GroundControlPoint
from rasterio.enums import Resampling
from rasterio.warp import reproject
from rasterio.windows import Window
from scipy.interpolate import LinearNDInterpolator

GRD_PIXEL_M = 10.0


def _area_window(gcps, area, margin_px: int = 200) -> Window:
    lonlat = np.array([[g.x, g.y] for g in gcps])
    rowcol = np.array([[g.row, g.col] for g in gcps])
    to_rc = LinearNDInterpolator(lonlat, rowcol)
    w, s, e, n = area.lonlat_box
    edge = np.linspace(0, 1, 9)
    pts = np.concatenate([
        np.c_[w + (e - w) * edge, np.full(9, s)], np.c_[w + (e - w) * edge, np.full(9, n)],
        np.c_[np.full(9, w), s + (n - s) * edge], np.c_[np.full(9, e), s + (n - s) * edge],
    ])
    rc = to_rc(pts)
    rc = rc[~np.isnan(rc).any(axis=1)]
    if len(rc) == 0:
        raise ValueError("the scene does not cover the area")
    r0, c0 = np.floor(rc.min(axis=0)).astype(int) - margin_px
    r1, c1 = np.ceil(rc.max(axis=0)).astype(int) + margin_px
    return Window(c0, r0, c1 - c0, r1 - r0)


def read_vv(scene, area) -> np.ndarray:
    """VV intensity (DN squared, float32) on the area grid; NaN where the scene has no data."""
    href = scene.item.assets["vv"].href
    transform, width, height = area.grid()
    with rasterio.open(href) as src:
        gcps, gcp_crs = src.gcps
        win = _area_window(gcps, area).intersection(Window(0, 0, src.width, src.height))
        factor = max(1, int(round(area.pixel_m / GRD_PIXEL_M)))
        out_h, out_w = int(win.height // factor), int(win.width // factor)
        dn = src.read(1, window=win, out_shape=(out_h, out_w), resampling=Resampling.average)
    sy, sx = win.height / out_h, win.width / out_w
    shifted = [
        GroundControlPoint(row=(g.row - win.row_off) / sy, col=(g.col - win.col_off) / sx, x=g.x, y=g.y, z=g.z)
        for g in gcps
    ]
    intensity = dn.astype(np.float32) ** 2
    intensity[dn == 0] = np.nan
    out = np.full((height, width), np.nan, dtype=np.float32)
    reproject(
        source=intensity, destination=out, gcps=shifted, src_crs=gcp_crs,
        dst_transform=transform, dst_crs=f"EPSG:{area.epsg}",
        src_nodata=np.nan, dst_nodata=np.nan, resampling=Resampling.bilinear,
    )
    return out


def pixel_to_lonlat(area, rows, cols):
    transform, _, _ = area.grid()
    xs, ys = rasterio.transform.xy(transform, rows, cols)
    inv = Transformer.from_crs(area.epsg, 4326, always_xy=True)
    return inv.transform(np.asarray(xs), np.asarray(ys))
