"""Tests for wallpaper_calc.visualize"""

import os
import tempfile

import pytest
from lxml import etree

from wallpaper_calc.estimator import estimate_all
from wallpaper_calc.models import PatternOrigin
from wallpaper_calc.svg_parser import parse_svg
from wallpaper_calc.visualize import generate_svg

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
SVG_NS = {"svg": "http://www.w3.org/2000/svg"}


def fixture(name: str) -> str:
    return os.path.join(FIXTURES, name)


def _run_and_parse_svg(svg_fixture, roll_width=20, pattern_repeat=0, roll_length=None):
    """Parse fixture, run estimation, generate SVG, and return parsed XML."""
    sections, origin, corners = parse_svg(fixture(svg_fixture))
    result = estimate_all(
        sections, roll_width=roll_width, pattern_repeat=pattern_repeat,
        pattern_origin=origin, roll_length=roll_length,
    )
    with tempfile.NamedTemporaryFile(suffix=".svg", delete=False) as f:
        out_path = f.name
    try:
        generate_svg(result, origin, corners, out_path)
        tree = etree.parse(out_path)
        return tree, result
    finally:
        os.unlink(out_path)


class TestSimpleRect:
    def test_generates_valid_svg(self):
        tree, _ = _run_and_parse_svg("simple_rect.svg")
        root = tree.getroot()
        assert root.tag == "{http://www.w3.org/2000/svg}svg"

    def test_has_wall_polygon(self):
        tree, _ = _run_and_parse_svg("simple_rect.svg")
        polys = tree.xpath("//svg:polygon", namespaces=SVG_NS)
        assert len(polys) >= 1  # at least the wall outline

    def test_has_strip_rects(self):
        tree, result = _run_and_parse_svg("simple_rect.svg")
        n_strips = len(result.section_results[0].strips)
        # Rects include background + wall-fill rect + strip rects + legend rects
        rects = tree.xpath("//svg:rect", namespaces=SVG_NS)
        # At least as many rects as strips (plus background)
        assert len(rects) >= n_strips

    def test_has_strip_labels(self):
        tree, result = _run_and_parse_svg("simple_rect.svg")
        n_strips = len(result.section_results[0].strips)
        texts = tree.xpath("//svg:text", namespaces=SVG_NS)
        # At least one text per strip (the column number)
        assert len(texts) >= n_strips


class TestMultiSection:
    def test_has_corner_line(self):
        tree, _ = _run_and_parse_svg("multi_section.svg", pattern_repeat=24)
        lines = tree.xpath("//svg:line", namespaces=SVG_NS)
        # Should have at least the corner line and pattern origin
        assert len(lines) >= 2

    def test_has_pattern_origin_label(self):
        tree, _ = _run_and_parse_svg("multi_section.svg", pattern_repeat=24)
        texts = tree.xpath("//svg:text", namespaces=SVG_NS)
        text_contents = [t.text or "" for t in texts]
        assert any("pattern origin" in t for t in text_contents)

    def test_has_two_wall_polygons(self):
        tree, _ = _run_and_parse_svg("multi_section.svg", pattern_repeat=24)
        polys = tree.xpath("//svg:polygon", namespaces=SVG_NS)
        assert len(polys) >= 2  # two wall sections


class TestWithWindow:
    def test_has_hole_polygon(self):
        tree, _ = _run_and_parse_svg("with_window.svg")
        polys = tree.xpath("//svg:polygon", namespaces=SVG_NS)
        # Wall outline + hole = at least 2 polygons
        assert len(polys) >= 2

    def test_hole_has_dashed_stroke(self):
        tree, _ = _run_and_parse_svg("with_window.svg")
        polys = tree.xpath("//svg:polygon", namespaces=SVG_NS)
        dashed = [p for p in polys if p.get("stroke-dasharray")]
        assert len(dashed) >= 1


class TestStandaloneWindow:
    def test_has_hole_polygon(self):
        tree, _ = _run_and_parse_svg("standalone_window.svg")
        polys = tree.xpath("//svg:polygon", namespaces=SVG_NS)
        # Wall outline + hole = at least 2 polygons
        assert len(polys) >= 2

    def test_strips_with_hole_are_shorter(self):
        tree, result = _run_and_parse_svg("standalone_window.svg")
        strips = result.section_results[0].strips
        # Strips overlapping the window (x=40..80) should be shorter
        for s in strips:
            if 40 <= s.x0 < 80:
                assert s.raw_height < 96.0, f"Strip {s.column_index} should be shorter"
            else:
                assert s.raw_height == pytest.approx(96.0)


class TestStairway:
    def test_generates_svg(self):
        tree, _ = _run_and_parse_svg("stairway.svg", pattern_repeat=24)
        root = tree.getroot()
        assert root.tag == "{http://www.w3.org/2000/svg}svg"

    def test_strip_count_matches(self):
        tree, result = _run_and_parse_svg("stairway.svg")
        n_strips = len(result.section_results[0].strips)
        texts = tree.xpath("//svg:text", namespaces=SVG_NS)
        # Strip labels are numbers; count how many are numeric
        numeric_labels = [t for t in texts if (t.text or "").strip().isdigit()]
        assert len(numeric_labels) == n_strips
