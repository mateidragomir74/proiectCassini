"""Areas of interest. Each one fixes a lon/lat box, a metric grid and a point known to be open sea."""
from __future__ import annotations

from dataclasses import dataclass

from pyproj import Transformer
from rasterio.transform import from_origin


@dataclass(frozen=True)
class Area:
    key: str
    title: str
    west: float
    south: float
    east: float
    north: float
    epsg: int          # metric CRS used for the analysis grid
    sea_point: tuple[float, float]  # (lon, lat) in open water, used to tell sea from land
    pixel_m: float = 20.0

    @property
    def lonlat_box(self) -> tuple[float, float, float, float]:
        return (self.west, self.south, self.east, self.north)

    def grid(self):
        """Return (transform, width, height) of the analysis grid covering the box."""
        fwd = Transformer.from_crs(4326, self.epsg, always_xy=True)
        xs, ys = [], []
        for lon in (self.west, self.east):
            for lat in (self.south, self.north):
                x, y = fwd.transform(lon, lat)
                xs.append(x)
                ys.append(y)
        p = self.pixel_m
        x0, y1 = min(xs), max(ys)
        width = int((max(xs) - x0) // p) + 1
        height = int((y1 - min(ys)) // p) + 1
        return from_origin(x0, y1, p, p), width, height


AREAS = {
    "varna": Area(
        key="varna",
        title="Varna approaches, Bulgarian Black Sea",
        west=27.90, south=42.90, east=28.90, north=43.45,
        epsg=32635,
        sea_point=(28.60, 43.10),
    ),
}
