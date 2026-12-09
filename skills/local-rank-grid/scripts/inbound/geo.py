"""Map math for the local rank grid: points laid out on the ground in miles around a center, the
distance between two points, and the map zoom a maps search should use.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

Why miles on the ground: a grid laid out in degrees squeezes east to west as the latitude rises, so
a "7 by 7 grid, 1 mile apart" would be 0.8 miles apart in Tennessee and 0.6 in Minnesota. Every offset
here is converted at the point's own latitude.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

EARTH_RADIUS_MI = 3958.7613
MI_PER_DEG_LAT = EARTH_RADIUS_MI * math.pi / 180.0   # about 69.09 miles


@dataclass(frozen=True)
class Point:
    row: int          # 0 is the north row
    col: int          # 0 is the west column
    lat: float
    lng: float
    north_mi: float   # offset from the center, miles (negative is south)
    east_mi: float    # offset from the center, miles (negative is west)

    @property
    def label(self) -> str:
        return "r%dc%d" % (self.row, self.col)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["label"] = self.label
        return d


def haversine_mi(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(a)))


def offset(lat: float, lng: float, north_mi: float, east_mi: float) -> tuple[float, float]:
    """The point a given number of miles north and east of (lat, lng), on the ground."""
    dlat = north_mi / MI_PER_DEG_LAT
    cos_lat = math.cos(math.radians(lat + dlat / 2)) or 1e-9
    dlng = east_mi / (MI_PER_DEG_LAT * cos_lat)
    return round(lat + dlat, 6), round(lng + dlng, 6)


def square_grid(lat: float, lng: float, size: int = 7, spacing_mi: float = 1.0) -> list[Point]:
    """A size by size grid centered on (lat, lng), spacing_mi apart. Size is made odd so the center
    point is the business's own spot (the convention every geogrid tool uses)."""
    size = max(1, int(size))
    if size % 2 == 0:
        size += 1
    half = size // 2
    pts: list[Point] = []
    for r in range(size):
        for c in range(size):
            north = (half - r) * spacing_mi
            east = (c - half) * spacing_mi
            plat, plng = offset(lat, lng, north, east)
            pts.append(Point(r, c, plat, plng, round(north, 4), round(east, 4)))
    return pts


def circle_grid(lat: float, lng: float, radius_mi: float, spacing_mi: float = 1.0) -> list[Point]:
    """The square grid's points that fall inside a circle: a service radius rather than a square."""
    size = int(2 * math.floor(radius_mi / spacing_mi) + 1)
    return [p for p in square_grid(lat, lng, size, spacing_mi)
            if math.hypot(p.north_mi, p.east_mi) <= radius_mi + 1e-9]


def point_in_polygon(lat: float, lng: float, polygon: list[tuple[float, float]]) -> bool:
    """Ray casting on (lat, lng) pairs. Good enough for a county outline at grid spacing."""
    inside = False
    n = len(polygon)
    for i in range(n):
        y1, x1 = polygon[i]
        y2, x2 = polygon[(i + 1) % n]
        if (y1 > lat) != (y2 > lat):
            x = x1 + (lat - y1) * (x2 - x1) / ((y2 - y1) or 1e-12)
            if lng < x:
                inside = not inside
    return inside


def polygon_grid(polygon: list[tuple[float, float]], spacing_mi: float = 2.0) -> list[Point]:
    """Points spacing_mi apart covering a service area outline (a county, a set of ZIPs)."""
    lats = [p[0] for p in polygon]
    lngs = [p[1] for p in polygon]
    clat, clng = (min(lats) + max(lats)) / 2, (min(lngs) + max(lngs)) / 2
    height = haversine_mi(min(lats), clng, max(lats), clng)
    width = haversine_mi(clat, min(lngs), clat, max(lngs))
    size = int(math.ceil(max(height, width) / spacing_mi)) + 1
    return [p for p in square_grid(clat, clng, size, spacing_mi) if point_in_polygon(p.lat, p.lng, polygon)]


def zoom_for_spacing(spacing_mi: float) -> int:
    """A maps zoom that keeps each point's search local to its own neighborhood. 13 is the common
    default for a one-mile grid in a metro; tighter grids look closer, rural grids wider."""
    if spacing_mi <= 0.35:
        return 16
    if spacing_mi <= 0.75:
        return 15
    if spacing_mi <= 1.5:
        return 14 if spacing_mi < 1.0 else 13
    if spacing_mi <= 3.0:
        return 12
    return 11


def ll_param(lat: float, lng: float, zoom: int) -> str:
    """SerpApi's google_maps 'll' parameter: '@lat,lng,13z'."""
    return "@%.6f,%.6f,%dz" % (lat, lng, int(zoom))


def bounds(points: list[Point]) -> tuple[float, float, float, float]:
    """(south, west, north, east) of a set of points."""
    return (min(p.lat for p in points), min(p.lng for p in points),
            max(p.lat for p in points), max(p.lng for p in points))
