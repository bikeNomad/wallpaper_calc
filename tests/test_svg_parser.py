"""Tests for wallpaper_calc.svg_parser"""

import os
import math
import warnings
import pytest

from wallpaper_calc.svg_parser import parse_svg, _parse_path_d, _parse_transform_attr
from wallpaper_calc.models import WallSection, PatternOrigin, CornerLine

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def fixture(name):
    return os.path.join(FIXTURES, name)


# ---------------------------------------------------------------------------
# simple_rect.svg
# ---------------------------------------------------------------------------

class TestSimpleRect:
    def test_one_section_found(self):
        sections, _, _ = parse_svg(fixture("simple_rect.svg"))
        assert len(sections) == 1

    def test_section_id(self):
        sections, _, _ = parse_svg(fixture("simple_rect.svg"))
        assert sections[0].id == "wall1"

    def test_bbox(self):
        sections, _, _ = parse_svg(fixture("simple_rect.svg"))
        s = sections[0]
        assert s.x_min == pytest.approx(0)
        assert s.x_max == pytest.approx(120)
        assert s.y_min == pytest.approx(0)
        assert s.y_max == pytest.approx(96)

    def test_area(self):
        sections, _, _ = parse_svg(fixture("simple_rect.svg"))
        assert sections[0].area_sqin == pytest.approx(120 * 96)

    def test_no_holes(self):
        sections, _, _ = parse_svg(fixture("simple_rect.svg"))
        assert sections[0].holes == []

    def test_label_map(self):
        sections, _, _ = parse_svg(
            fixture("simple_rect.svg"), label_map={"wall1": "My Wall"}
        )
        assert sections[0].label == "My Wall"


# ---------------------------------------------------------------------------
# stairway.svg
# ---------------------------------------------------------------------------

class TestStairway:
    def test_one_section(self):
        sections, _, _ = parse_svg(fixture("stairway.svg"))
        assert len(sections) == 1

    def test_bbox(self):
        sections, _, _ = parse_svg(fixture("stairway.svg"))
        s = sections[0]
        assert s.x_min == pytest.approx(0)
        assert s.x_max == pytest.approx(100)
        assert s.y_min == pytest.approx(0)
        assert s.y_max == pytest.approx(120)

    def test_area_l_shape(self):
        sections, _, _ = parse_svg(fixture("stairway.svg"))
        # Area = 100*120 - 40*40 = 12000 - 1600 = 10400
        assert sections[0].area_sqin == pytest.approx(100 * 120 - 40 * 40)


# ---------------------------------------------------------------------------
# with_window.svg
# ---------------------------------------------------------------------------

class TestWithWindow:
    def test_one_section(self):
        sections, _, _ = parse_svg(fixture("with_window.svg"))
        assert len(sections) == 1

    def test_has_one_hole(self):
        sections, _, _ = parse_svg(fixture("with_window.svg"))
        assert len(sections[0].holes) == 1

    def test_net_area(self):
        sections, _, _ = parse_svg(fixture("with_window.svg"))
        expected = 100 * 96 - 20 * 30   # 9600 - 600 = 9000
        assert sections[0].area_sqin == pytest.approx(expected)


# ---------------------------------------------------------------------------
# multi_section.svg (pattern_origin + corner line)
# ---------------------------------------------------------------------------

class TestMultiSection:
    def test_two_sections(self):
        sections, _, _ = parse_svg(fixture("multi_section.svg"))
        assert len(sections) == 2

    def test_section_ids(self):
        sections, _, _ = parse_svg(fixture("multi_section.svg"))
        ids = {s.id for s in sections}
        assert "left_wall" in ids
        assert "right_wall" in ids

    def test_pattern_origin_found(self):
        _, pattern_origin, _ = parse_svg(fixture("multi_section.svg"))
        assert pattern_origin is not None
        assert pattern_origin.y_inches == pytest.approx(0.0)

    def test_corner_line_found(self):
        _, _, corner_lines = parse_svg(fixture("multi_section.svg"))
        assert len(corner_lines) == 1
        assert corner_lines[0].id == "corner_stair"
        assert corner_lines[0].x_inches == pytest.approx(80.0)

    def test_right_section_has_corner_phase(self):
        sections, _, _ = parse_svg(fixture("multi_section.svg"))
        right = next(s for s in sections if s.id == "right_wall")
        # corner_y_top should be set (the raw corner y_top)
        assert right.corner_y_top is not None


# ---------------------------------------------------------------------------
# transformed.svg
# ---------------------------------------------------------------------------

class TestTransformed:
    def test_one_section(self):
        sections, _, _ = parse_svg(fixture("transformed.svg"))
        assert len(sections) == 1

    def test_transforms_applied(self):
        sections, _, _ = parse_svg(fixture("transformed.svg"))
        s = sections[0]
        # translate(20,5) + rect at (10,10) = absolute (30,15) to (130,95)
        assert s.x_min == pytest.approx(30.0)
        assert s.x_max == pytest.approx(130.0)
        assert s.y_min == pytest.approx(15.0)
        assert s.y_max == pytest.approx(95.0)

    def test_area_unchanged_by_translate(self):
        sections, _, _ = parse_svg(fixture("transformed.svg"))
        # 100 × 80
        assert sections[0].area_sqin == pytest.approx(100.0 * 80.0)


# ---------------------------------------------------------------------------
# _parse_path_d  (unit tests for the path parser directly)
# ---------------------------------------------------------------------------

class TestParsePathD:
    def test_simple_rect_path(self):
        d = "M 0,0 L 100,0 L 100,50 L 0,50 Z"
        subpaths = _parse_path_d(d)
        assert subpaths is not None
        assert len(subpaths) == 1
        pts = subpaths[0]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        assert min(xs) == pytest.approx(0)
        assert max(xs) == pytest.approx(100)
        assert min(ys) == pytest.approx(0)
        assert max(ys) == pytest.approx(50)

    def test_hv_commands(self):
        d = "M 0,0 H 50 V 30 H 0 Z"
        subpaths = _parse_path_d(d)
        assert subpaths is not None
        pts = subpaths[0]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        assert max(xs) == pytest.approx(50)
        assert max(ys) == pytest.approx(30)

    def test_relative_commands(self):
        d = "m 10,10 l 40,0 l 0,20 l -40,0 z"
        subpaths = _parse_path_d(d)
        assert subpaths is not None
        pts = subpaths[0]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        assert min(xs) == pytest.approx(10)
        assert max(xs) == pytest.approx(50)
        assert min(ys) == pytest.approx(10)
        assert max(ys) == pytest.approx(30)

    def test_two_subpaths(self):
        d = "M 0,0 L 100,0 L 100,96 L 0,96 Z  M 30,20 L 50,20 L 50,50 L 30,50 Z"
        subpaths = _parse_path_d(d)
        assert subpaths is not None
        assert len(subpaths) == 2

    def test_curve_command_returns_none_with_warning(self):
        d = "M 0,0 C 10,0 20,10 30,0 Z"
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            result = _parse_path_d(d)
            assert result is None
            assert len(w) == 1
            assert "Unsupported" in str(w[0].message)

    def test_empty_d(self):
        subpaths = _parse_path_d("")
        assert subpaths is None or subpaths == []


# ---------------------------------------------------------------------------
# _parse_transform_attr
# ---------------------------------------------------------------------------

class TestParseTransformAttr:
    def test_translate(self):
        M = _parse_transform_attr("translate(10, 20)")
        import numpy as np
        pt = M @ np.array([0, 0, 1])
        assert pt[0] == pytest.approx(10)
        assert pt[1] == pytest.approx(20)

    def test_scale(self):
        M = _parse_transform_attr("scale(2, 3)")
        import numpy as np
        pt = M @ np.array([5, 4, 1])
        assert pt[0] == pytest.approx(10)
        assert pt[1] == pytest.approx(12)

    def test_matrix(self):
        # matrix(1,0,0,1,5,10) = translate(5,10)
        M = _parse_transform_attr("matrix(1,0,0,1,5,10)")
        import numpy as np
        pt = M @ np.array([0, 0, 1])
        assert pt[0] == pytest.approx(5)
        assert pt[1] == pytest.approx(10)

    def test_rotate_90(self):
        M = _parse_transform_attr("rotate(90)")
        import numpy as np
        pt = M @ np.array([10, 0, 1])
        assert pt[0] == pytest.approx(0, abs=1e-9)
        assert pt[1] == pytest.approx(10, abs=1e-9)

    def test_composed_translate_scale(self):
        M = _parse_transform_attr("translate(10,0) scale(2,1)")
        import numpy as np
        pt = M @ np.array([5, 3, 1])
        assert pt[0] == pytest.approx(10 + 2 * 5)
        assert pt[1] == pytest.approx(3)

    def test_empty_transform(self):
        import numpy as np
        M = _parse_transform_attr("")
        pt = M @ np.array([7, 8, 1])
        assert pt[0] == pytest.approx(7)
        assert pt[1] == pytest.approx(8)
