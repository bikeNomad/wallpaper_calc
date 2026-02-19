"""Tests for wallpaper_calc.geometry"""

import math
import pytest
from wallpaper_calc.geometry import (
    bbox,
    clip_polygon_to_band,
    net_area,
    point_in_polygon,
    polygon_area,
    polygon_centroid,
    signed_area,
)


# ---------------------------------------------------------------------------
# clip_polygon_to_band
# ---------------------------------------------------------------------------

def rect(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


class TestClipPolygonToBand:
    def test_band_contains_rect_entirely(self):
        """Band wider than rect → result equals original rect."""
        poly = rect(10, 5, 30, 20)
        clipped = clip_polygon_to_band(poly, 0, 100)
        assert len(clipped) >= 4
        xs = [p[0] for p in clipped]
        ys = [p[1] for p in clipped]
        assert min(xs) == pytest.approx(10)
        assert max(xs) == pytest.approx(40)
        assert min(ys) == pytest.approx(5)
        assert max(ys) == pytest.approx(25)

    def test_band_clips_left_half(self):
        """Band clips right half of rect → result is left half."""
        poly = rect(0, 0, 100, 50)
        clipped = clip_polygon_to_band(poly, 0, 50)
        xs = [p[0] for p in clipped]
        ys = [p[1] for p in clipped]
        assert min(xs) == pytest.approx(0)
        assert max(xs) == pytest.approx(50)
        assert min(ys) == pytest.approx(0)
        assert max(ys) == pytest.approx(50)

    def test_band_clips_right_half(self):
        poly = rect(0, 0, 100, 50)
        clipped = clip_polygon_to_band(poly, 50, 100)
        xs = [p[0] for p in clipped]
        assert min(xs) == pytest.approx(50)
        assert max(xs) == pytest.approx(100)

    def test_band_misses_polygon(self):
        poly = rect(50, 0, 30, 20)
        clipped = clip_polygon_to_band(poly, 0, 10)
        assert clipped == []

    def test_band_clips_l_shape_left_column(self):
        """L-shape: left column should give a tall rectangle."""
        # L-shape: full height on left, shorter on right
        # (0,0)(60,0)(60,40)(100,40)(100,120)(0,120)
        poly = [(0, 0), (60, 0), (60, 40), (100, 40), (100, 120), (0, 120)]
        clipped = clip_polygon_to_band(poly, 0, 20)
        ys = [p[1] for p in clipped]
        assert max(ys) - min(ys) == pytest.approx(120)

    def test_band_clips_l_shape_right_column(self):
        """L-shape: strip fully past the step (x=80..100) gives the shorter section.
        Note: x=60..80 still touches the step edge at x=60 so spans full height;
        only x>60 strictly is the shortened area.
        """
        poly = [(0, 0), (60, 0), (60, 40), (100, 40), (100, 120), (0, 120)]
        clipped = clip_polygon_to_band(poly, 80, 100)
        ys = [p[1] for p in clipped]
        assert min(ys) == pytest.approx(40)
        assert max(ys) == pytest.approx(120)
        assert max(ys) - min(ys) == pytest.approx(80)

    def test_band_exactly_on_edge(self):
        """Band boundary exactly on polygon edge: no zero-area artefacts."""
        poly = rect(0, 0, 60, 100)
        clipped = clip_polygon_to_band(poly, 0, 60)
        assert len(clipped) >= 4
        xs = [p[0] for p in clipped]
        assert max(xs) - min(xs) == pytest.approx(60)

    def test_empty_polygon(self):
        assert clip_polygon_to_band([], 0, 10) == []


# ---------------------------------------------------------------------------
# polygon_area / signed_area / net_area
# ---------------------------------------------------------------------------

class TestPolygonArea:
    def test_unit_square(self):
        poly = [(0, 0), (1, 0), (1, 1), (0, 1)]
        assert polygon_area(poly) == pytest.approx(1.0)

    def test_rectangle(self):
        poly = rect(0, 0, 100, 200)
        assert polygon_area(poly) == pytest.approx(20000.0)

    def test_l_shape(self):
        # 60x120 minus 40x80 corner = 7200 - 3200 = 4000
        # Easier to verify: L = (60*120) - (40*80) = 7200-3200=4000? No.
        # L: (0,0)(60,0)(60,40)(100,40)(100,120)(0,120)
        # Area = 60*120 - (100-60)*(120-40) = 7200 - 40*80 = 7200-3200 = 4000
        poly = [(0, 0), (60, 0), (60, 40), (100, 40), (100, 120), (0, 120)]
        # width=100, full_height=120, missing top-right: 40w × 40h = 1600
        # area = 100*120 - 40*40 = 12000 - 1600 = 10400
        assert polygon_area(poly) == pytest.approx(100 * 120 - 40 * 40)

    def test_degenerate_line(self):
        assert polygon_area([(0, 0), (10, 0)]) == pytest.approx(0.0)

    def test_net_area_with_hole(self):
        outer = rect(0, 0, 100, 96)
        hole = rect(30, 20, 20, 30)
        assert net_area(outer, [hole]) == pytest.approx(100 * 96 - 20 * 30)

    def test_net_area_no_holes(self):
        outer = rect(0, 0, 50, 50)
        assert net_area(outer, []) == pytest.approx(2500.0)


# ---------------------------------------------------------------------------
# bbox
# ---------------------------------------------------------------------------

class TestBbox:
    def test_rect_bbox(self):
        poly = rect(10, 5, 30, 20)
        x_min, x_max, y_min, y_max = bbox(poly)
        assert x_min == pytest.approx(10)
        assert x_max == pytest.approx(40)
        assert y_min == pytest.approx(5)
        assert y_max == pytest.approx(25)


# ---------------------------------------------------------------------------
# point_in_polygon
# ---------------------------------------------------------------------------

class TestPointInPolygon:
    def test_inside(self):
        poly = rect(0, 0, 100, 100)
        assert point_in_polygon((50, 50), poly) is True

    def test_outside(self):
        poly = rect(0, 0, 100, 100)
        assert point_in_polygon((150, 50), poly) is False

    def test_on_boundary(self):
        # Boundary behavior is implementation-defined; just check it doesn't crash
        poly = rect(0, 0, 100, 100)
        point_in_polygon((100, 50), poly)  # no assertion, just no crash

    def test_centroid_in_l_shape(self):
        poly = [(0, 0), (60, 0), (60, 40), (100, 40), (100, 120), (0, 120)]
        # Centroid should be inside
        cx, cy = polygon_centroid(poly)
        assert point_in_polygon((cx, cy), poly) is True


# ---------------------------------------------------------------------------
# polygon_centroid
# ---------------------------------------------------------------------------

class TestPolygonCentroid:
    def test_unit_square_centroid(self):
        poly = [(0, 0), (2, 0), (2, 2), (0, 2)]
        cx, cy = polygon_centroid(poly)
        assert cx == pytest.approx(1.0)
        assert cy == pytest.approx(1.0)

    def test_rectangle_centroid(self):
        poly = rect(10, 20, 60, 40)
        cx, cy = polygon_centroid(poly)
        assert cx == pytest.approx(40.0)
        assert cy == pytest.approx(40.0)
