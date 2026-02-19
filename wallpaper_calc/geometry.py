"""
2D polygon geometry: Sutherland-Hodgman clipping to a vertical band,
polygon area (shoelace formula), and bounding box.
"""

from __future__ import annotations
import logging
import math
from typing import List, Tuple, Optional

from wallpaper_calc.models import Polygon, Point

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Sutherland-Hodgman polygon clipping
# ---------------------------------------------------------------------------

def _is_inside(pt: Point, edge_start: Point, edge_end: Point) -> bool:
    """
    Return True if pt is on the left side of (or on) the directed edge
    from edge_start to edge_end.

    The cross product (edge_end - edge_start) × (pt - edge_start) >= 0
    means 'inside' for a left-side half-plane.
    """
    ex = edge_end[0] - edge_start[0]
    ey = edge_end[1] - edge_start[1]
    px = pt[0] - edge_start[0]
    py = pt[1] - edge_start[1]
    return ex * py - ey * px >= 0.0


def _intersect(a: Point, b: Point, edge_start: Point, edge_end: Point) -> Point:
    """
    Compute the intersection of segment a-b with the infinite line through
    edge_start-edge_end.
    """
    # Parametric form: a + t*(b-a) = edge_start + s*(edge_end-edge_start)
    dx_ab = b[0] - a[0]
    dy_ab = b[1] - a[1]
    dx_e = edge_end[0] - edge_start[0]
    dy_e = edge_end[1] - edge_start[1]

    denom = dx_ab * dy_e - dy_ab * dx_e
    if abs(denom) < 1e-12:
        logger.debug(
            "Nearly parallel lines in intersection: "
            "segment (%s, %s) vs edge (%s, %s); using midpoint fallback",
            a, b, edge_start, edge_end,
        )
        return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)

    dx_as = edge_start[0] - a[0]
    dy_as = edge_start[1] - a[1]
    t = (dx_as * dy_e - dy_as * dx_e) / denom
    return (a[0] + t * dx_ab, a[1] + t * dy_ab)


def _clip_by_halfplane(
    polygon: Polygon,
    edge_start: Point,
    edge_end: Point,
) -> Polygon:
    """
    Sutherland-Hodgman clip of polygon against one half-plane.
    The 'inside' half is to the left of the directed edge edge_start -> edge_end.
    """
    if not polygon:
        return []

    output: List[Point] = []
    n = len(polygon)

    for i in range(n):
        current = polygon[i]
        previous = polygon[(i - 1) % n]

        curr_in = _is_inside(current, edge_start, edge_end)
        prev_in = _is_inside(previous, edge_start, edge_end)

        if curr_in:
            if not prev_in:
                output.append(_intersect(previous, current, edge_start, edge_end))
            output.append(current)
        elif prev_in:
            output.append(_intersect(previous, current, edge_start, edge_end))

    return output


def clip_polygon_to_band(polygon: Polygon, x0: float, x1: float) -> Polygon:
    """
    Clip polygon to the vertical band x0 <= x <= x1 using Sutherland-Hodgman.

    Returns the clipped polygon (possibly empty if no intersection).

    Coordinate system: x increases rightward; y may increase in either direction
    (the algorithm is direction-agnostic for the y-axis).

    The two half-plane clips:
      Left  (x >= x0): edge directed from (x0, +INF) down to (x0, -INF).
                       'inside' = rightward = x >= x0
      Right (x <= x1): edge directed from (x1, -INF) up   to (x1, +INF).
                       'inside' = leftward  = x <= x1
    """
    BIG = 1e9
    # Clip against x >= x0
    clipped = _clip_by_halfplane(polygon, (x0, BIG), (x0, -BIG))
    if not clipped:
        return []
    # Clip against x <= x1
    clipped = _clip_by_halfplane(clipped, (x1, -BIG), (x1, BIG))
    return clipped


# ---------------------------------------------------------------------------
# Bounding box
# ---------------------------------------------------------------------------

def bbox(polygon: Polygon) -> Tuple[float, float, float, float]:
    """Return (x_min, x_max, y_min, y_max) for the polygon."""
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    return min(xs), max(xs), min(ys), max(ys)


# ---------------------------------------------------------------------------
# Polygon area (shoelace formula)
# ---------------------------------------------------------------------------

def signed_area(polygon: Polygon) -> float:
    """
    Signed area via the shoelace formula.
    Positive for counter-clockwise winding in standard math coords
    (y increases upward). In SVG coords (y increases downward) the sign
    is flipped, but we only use the absolute value for area and the sign
    for winding detection.
    """
    n = len(polygon)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x0, y0 = polygon[i]
        x1, y1 = polygon[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return s / 2.0


def polygon_area(polygon: Polygon) -> float:
    """Unsigned area of a simple polygon."""
    return abs(signed_area(polygon))


def net_area(outer: Polygon, holes: list[Polygon]) -> float:
    """Net area of outer polygon minus all holes."""
    return polygon_area(outer) - sum(polygon_area(h) for h in holes)


# ---------------------------------------------------------------------------
# Point-in-polygon (ray casting) — used for hole association
# ---------------------------------------------------------------------------

def point_in_polygon(pt: Point, polygon: Polygon) -> bool:
    """
    Return True if pt is strictly inside polygon using the ray-casting algorithm.
    """
    x, y = pt
    n = len(polygon)
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def polygon_centroid(polygon: Polygon) -> Point:
    """Centroid of a simple polygon (shoelace-based)."""
    n = len(polygon)
    if n == 0:
        return (0.0, 0.0)
    if n == 1:
        return polygon[0]
    if n == 2:
        return ((polygon[0][0] + polygon[1][0]) / 2.0,
                (polygon[0][1] + polygon[1][1]) / 2.0)

    area6 = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        x0, y0 = polygon[i]
        x1, y1 = polygon[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        area6 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross

    if abs(area6) < 1e-12:
        # Degenerate; fall back to vertex average
        return (sum(p[0] for p in polygon) / n,
                sum(p[1] for p in polygon) / n)

    cx /= 3.0 * area6
    cy /= 3.0 * area6
    return (cx, cy)
