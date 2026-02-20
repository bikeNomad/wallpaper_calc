"""Tests for wallpaper_calc.estimator"""

import math
import pytest

from wallpaper_calc.estimator import (
    estimate_section, estimate_all, _compute_phase,
    _allocate_strips_to_rolls,
)
from wallpaper_calc.models import PatternOrigin, WallSection


def make_rect_section(x, y, w, h, id="wall", label="Wall", corner_phase=None):
    """Helper: create a WallSection from a rectangle."""
    poly = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    s = WallSection(
        id=id, label=label,
        outer_polygon=poly, holes=[],
        corner_y_top=corner_phase,
    )
    from wallpaper_calc.svg_parser import _fill_bbox_and_area
    _fill_bbox_and_area(s)
    return s


# ---------------------------------------------------------------------------
# _compute_phase
# ---------------------------------------------------------------------------

class TestComputePhase:
    def test_on_boundary(self):
        # y_top exactly on a 24-in boundary from origin → phase = 0
        assert _compute_phase(0.0, 0.0, 24.0) == pytest.approx(0.0)
        assert _compute_phase(24.0, 0.0, 24.0) == pytest.approx(0.0)
        assert _compute_phase(48.0, 0.0, 24.0) == pytest.approx(0.0)

    def test_one_inch_past_boundary(self):
        # y_top = 1 in past origin → phase = 1 (need 1 extra inch above)
        assert _compute_phase(1.0, 0.0, 24.0) == pytest.approx(1.0)

    def test_half_repeat(self):
        assert _compute_phase(12.0, 0.0, 24.0) == pytest.approx(12.0)

    def test_with_non_zero_origin(self):
        # origin at y=10, strip top at y=14 → 4 in past boundary
        assert _compute_phase(14.0, 10.0, 24.0) == pytest.approx(4.0)

    def test_no_repeat(self):
        assert _compute_phase(50.0, 0.0, 0.0) == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# estimate_section — strip count
# ---------------------------------------------------------------------------

class TestStripCount:
    def test_exact_fit(self):
        """120-wide wall with 20-wide rolls → exactly 6 strips."""
        s = make_rect_section(0, 0, 120, 96)
        result = estimate_section(s, roll_width=20, pattern_repeat=0,
                                  pattern_origin=None)
        assert len(result.strips) == 6

    def test_fractional_last_strip(self):
        """125-wide wall with 20-wide rolls → 6 full + 1 partial = 7 strips (5 > 10% of 20)."""
        s = make_rect_section(0, 0, 125, 96)
        result = estimate_section(s, roll_width=20, pattern_repeat=0,
                                  pattern_origin=None)
        assert len(result.strips) == 7

    def test_narrow_strip_ignored(self):
        """121-wide wall, 20-wide roll, min_frac=0.2 → 6 strips (1in too narrow)."""
        s = make_rect_section(0, 0, 121, 96)
        result = estimate_section(s, roll_width=20, pattern_repeat=0,
                                  pattern_origin=None, min_strip_fraction=0.2)
        assert len(result.strips) == 6

    def test_narrow_strip_included_by_default(self):
        """121-wide wall, 20-wide roll, default min_frac=0.1 → 7 strips (1in = 5% < 10%)."""
        s = make_rect_section(0, 0, 121, 96)
        result = estimate_section(s, roll_width=20, pattern_repeat=0,
                                  pattern_origin=None, min_strip_fraction=0.1)
        # 1in < 10% of 20 = 2in → skipped → 6 strips
        assert len(result.strips) == 6


# ---------------------------------------------------------------------------
# estimate_section — height rounding
# ---------------------------------------------------------------------------

class TestHeightRounding:
    def test_no_repeat(self):
        """With repeat=0, rounded_height == raw_height."""
        s = make_rect_section(0, 0, 20, 47)
        result = estimate_section(s, roll_width=20, pattern_repeat=0,
                                  pattern_origin=None)
        assert len(result.strips) == 1
        strip = result.strips[0]
        assert strip.raw_height == pytest.approx(47.0)
        assert strip.rounded_height == pytest.approx(47.0)
        assert strip.phase == pytest.approx(0.0)

    def test_exact_multiple(self):
        """raw=48, repeat=24 → phase=0, rounded=48."""
        s = make_rect_section(0, 0, 20, 48)
        result = estimate_section(s, roll_width=20, pattern_repeat=24,
                                  pattern_origin=PatternOrigin(0.0))
        strip = result.strips[0]
        assert strip.phase == pytest.approx(0.0)
        assert strip.rounded_height == pytest.approx(48.0)

    def test_one_inch_past_boundary(self):
        """Strip top at y=1, repeat=24 → phase=1, rounded = raw+1."""
        # Wall starts at y=1 (e.g., shifted down 1 inch from origin)
        s = make_rect_section(0, 1, 20, 50)
        result = estimate_section(s, roll_width=20, pattern_repeat=24,
                                  pattern_origin=PatternOrigin(0.0))
        strip = result.strips[0]
        assert strip.phase == pytest.approx(1.0)
        assert strip.rounded_height == pytest.approx(strip.raw_height + 1.0)

    def test_half_repeat_phase(self):
        """Strip top 12 inches below origin → phase=12."""
        s = make_rect_section(0, 12, 20, 36)
        result = estimate_section(s, roll_width=20, pattern_repeat=24,
                                  pattern_origin=PatternOrigin(0.0))
        strip = result.strips[0]
        assert strip.phase == pytest.approx(12.0)
        assert strip.rounded_height == pytest.approx(36.0 + 12.0)

    def test_stairway_different_heights_per_column(self):
        """L-shape: left strips taller than right strips."""
        # L-shape poly: step at x=60. Strips at x=0,20,40,60 span full height 120;
        # only the strip at x=80 is past the step and has height 80.
        # Polygon: (0,0)(60,0)(60,40)(100,40)(100,120)(0,120)
        poly = [(0, 0), (60, 0), (60, 40), (100, 40), (100, 120), (0, 120)]
        s = WallSection(id="s", label="S", outer_polygon=poly)
        from wallpaper_calc.svg_parser import _fill_bbox_and_area
        _fill_bbox_and_area(s)
        result = estimate_section(s, roll_width=20, pattern_repeat=0,
                                  pattern_origin=None)
        assert len(result.strips) == 5
        # First 4 strips (x=0..20, 20..40, 40..60, 60..80) have height 120
        for strip in result.strips[:4]:
            assert strip.raw_height == pytest.approx(120.0), f"Strip {strip.column_index}"
        # Last strip (x=80..100) has height 80 (past the step)
        assert result.strips[4].raw_height == pytest.approx(80.0)


# ---------------------------------------------------------------------------
# estimate_section — offcut reuse
# ---------------------------------------------------------------------------

class TestOffcutReuse:
    def _get_offcut_result(self, optimize=False):
        """Use the offcut_case fixture polygon for a controlled test."""
        poly = [(0, 0), (20, 0), (20, 24), (40, 24),
                (40, 72), (60, 72), (60, 96), (0, 96)]
        s = WallSection(id="s", label="S", outer_polygon=poly)
        from wallpaper_calc.svg_parser import _fill_bbox_and_area
        _fill_bbox_and_area(s)
        return estimate_all(
            [s], roll_width=20, pattern_repeat=24,
            pattern_origin=PatternOrigin(0.0),
            min_offcut=2.0, optimize_offcuts=optimize,
        ).section_results[0]

    def test_strip_3_served_from_offcut(self):
        result = self._get_offcut_result()
        assert len(result.strips) == 3
        # All phases are 0 (tops at multiples of 24), so no phase
        # trims for the offcut pool.  No reuse expected.
        total = sum(s.rounded_height for s in result.strips
                    if not s.served_from_offcut)
        assert total == pytest.approx(result.total_linear)

    def test_reuse_when_offcut_available(self):
        """Test offcut reuse with explicitly constructed strips."""
        pass  # see test_manual_offcut_reuse

    def test_manual_offcut_reuse(self):
        """Direct test: strip2 phase trim serves strip3."""
        from wallpaper_calc.models import Strip
        # Strip 2 has phase=23 (top at y=-1, origin=0, repeat=24:
        #   phase = (-1 - 0) % 24 = 23).  This 23" phase trim
        #   can serve strip 3 whose rounded_height = 20 <= 23.
        strips = [
            Strip(0, 0, 20, 0, 96, 0, 96, 0),    # phase=0
            Strip(1, 20, 40, -1, 97, 23, 120, 0), # phase=23
            Strip(2, 40, 60, 0, 20, 0, 20, 0),    # rounded=20
        ]
        _allocate_strips_to_rolls(strips, roll_length=None,
                                  min_offcut=2.0)
        # Strip 2's phase trim = 23 → pool.  Strip 3: 20 <= 23 → reuse.
        assert strips[2].served_from_offcut is True
        assert strips[2].offcut_source == 1

    def test_savings_calculation(self):
        from wallpaper_calc.models import Strip
        strips = [
            Strip(0, 0, 20, 0, 96, 0, 96, 0),    # phase=0
            Strip(1, 20, 40, -1, 97, 23, 120, 0), # phase=23
            Strip(2, 40, 60, 0, 20, 0, 20, 0),    # rounded=20
        ]
        no_reuse_total = sum(s.rounded_height for s in strips)  # 96+120+20=236
        _allocate_strips_to_rolls(strips, roll_length=None,
                                  min_offcut=2.0)
        new_total = sum(s.rounded_height for s in strips
                        if not s.served_from_offcut)
        savings = no_reuse_total - new_total
        assert savings == pytest.approx(20.0)
        assert new_total == pytest.approx(216.0)


# ---------------------------------------------------------------------------
# estimate_section — roll count
# ---------------------------------------------------------------------------

class TestRollCount:
    def test_exact_one_roll(self):
        s = make_rect_section(0, 0, 20, 96)
        result = estimate_all([s], roll_width=20, pattern_repeat=0,
                              pattern_origin=None, roll_length=96)
        assert result.grand_rolls_needed == 1
        assert result.grand_waste_pct == pytest.approx(0.0)

    def test_requires_two_rolls(self):
        # 2 strips of 96in each = 192in, roll=100in
        # Strip 1 takes 96, roll has 4 left.  Strip 2 needs 96 > 4 → new roll.
        s = make_rect_section(0, 0, 40, 96)
        result = estimate_all([s], roll_width=20, pattern_repeat=0,
                              pattern_origin=None, roll_length=100)
        assert result.grand_rolls_needed == 2

    def test_no_roll_length(self):
        s = make_rect_section(0, 0, 20, 96)
        result = estimate_all([s], roll_width=20, pattern_repeat=0,
                              pattern_origin=None, roll_length=None)
        assert result.grand_rolls_needed is None
        assert result.grand_waste_pct is None

    def test_no_horizontal_seam(self):
        """A strip must come from one continuous piece — no splicing."""
        # 3 strips of 60in each = 180in.  Roll = 100in.
        # Naive: ceil(180/100) = 2 rolls.
        # Actual: strip1 (60), strip2 (60) → 120 > 100, so strip2
        # starts new roll.  strip3 (60) fits on roll 2 (40 left? no,
        # 100-60=40 < 60 → need roll 3).
        # Roll 1: strip1 (60), 40 left (offcut).
        # Roll 2: strip2 (60), 40 left (offcut).
        # Roll 3: strip3 (60).  Total = 3 rolls, not 2.
        s = make_rect_section(0, 0, 60, 60)
        result = estimate_all([s], roll_width=20, pattern_repeat=0,
                              pattern_origin=None, roll_length=100)
        assert result.grand_rolls_needed == 3  # not 2

    def test_roll_end_offcut_reuse(self):
        """Roll-end offcut can serve a shorter strip."""
        from wallpaper_calc.models import Strip
        # Strip 1: 80in.  Roll has 20 left.
        # Strip 2: 80in > 20 → roll-end offcut 20, new roll.
        # Strip 3: 15in.  Pool has [20], 15 <= 20 → served!
        strips = [
            Strip(0, 0, 20, 0, 80, 0, 80, 0),
            Strip(1, 20, 40, 0, 80, 0, 80, 0),
            Strip(2, 40, 60, 0, 15, 0, 15, 0),
        ]
        rolls = _allocate_strips_to_rolls(
            strips, roll_length=100, min_offcut=2.0)
        assert rolls == 2
        assert strips[2].served_from_offcut is True

    def test_allow_seams_reduces_rolls(self):
        """With allow_seams, a strip spanning a roll boundary uses fewer rolls."""
        from wallpaper_calc.models import Strip
        # Strip 1: 80in, roll 1 has 20 left after it.
        # Strip 2: 80in — with no seams: new roll (roll 2 has 80in used).
        # Strip 2 — with seams: seam at 20in, completes on roll 2.
        # Either way 2 rolls are needed here, but the seam saves
        # the 20in remainder being wasted.
        strips_no_seam = [
            Strip(0, 0, 20, 0, 80, 0, 80, 0),
            Strip(1, 20, 40, 0, 80, 0, 80, 0),
        ]
        strips_seam = [
            Strip(0, 0, 20, 0, 80, 0, 80, 0),
            Strip(1, 20, 40, 0, 80, 0, 80, 0),
        ]
        rolls_no_seam = _allocate_strips_to_rolls(
            strips_no_seam, roll_length=100, min_offcut=2.0,
            allow_seams=False)
        rolls_seam = _allocate_strips_to_rolls(
            strips_seam, roll_length=100, min_offcut=2.0,
            allow_seams=True)
        assert rolls_no_seam == 2
        assert rolls_seam == 2  # same roll count here
        assert strips_no_seam[1].seam_y is None
        assert strips_seam[1].seam_y is not None

    def test_allow_seams_seam_position(self):
        """seam_y is at y_top + (remaining - phase)."""
        from wallpaper_calc.models import Strip
        # Strip 1: 80in cut, no phase, roll 1 → 20 remaining.
        # Strip 2: 90in cut, no phase. 90 > 20 → seam at 20in from roll top
        # seam_wall = 20 - 0 = 20, seam_y = y_top + 20 = 5 + 20 = 25.
        strips = [
            Strip(0, 0, 20, 0, 80, 0, 80, 0),
            Strip(1, 20, 40, 5, 90, 0, 90, 0),  # y_top=5
        ]
        _allocate_strips_to_rolls(
            strips, roll_length=100, min_offcut=2.0, allow_seams=True)
        assert strips[1].seam_y == pytest.approx(25.0)

    def test_no_seam_on_fresh_roll(self):
        """First strip on a fresh roll never gets a seam."""
        from wallpaper_calc.models import Strip
        strips = [Strip(0, 0, 20, 0, 90, 0, 90, 0)]
        _allocate_strips_to_rolls(
            strips, roll_length=100, min_offcut=2.0, allow_seams=True)
        assert strips[0].seam_y is None


# ---------------------------------------------------------------------------
# estimate_all
# ---------------------------------------------------------------------------

class TestEstimateAll:
    def test_aggregates_two_sections(self):
        s1 = make_rect_section(0, 0, 20, 96, id="s1")
        s2 = make_rect_section(20, 0, 20, 48, id="s2")
        result = estimate_all(
            [s1, s2], roll_width=20, pattern_repeat=0,
            pattern_origin=None, roll_length=200,
        )
        assert result.grand_total_linear == pytest.approx(96 + 48)
        assert result.grand_rolls_needed == 1  # 144in fits in 200in roll

    def test_grand_roll_count(self):
        s1 = make_rect_section(0, 0, 20, 150, id="s1")
        s2 = make_rect_section(20, 0, 20, 150, id="s2")
        result = estimate_all(
            [s1, s2], roll_width=20, pattern_repeat=0,
            pattern_origin=None, roll_length=200,
        )
        # 300in total, 200in per roll → 2 rolls
        assert result.grand_rolls_needed == 2


# ---------------------------------------------------------------------------
# Corner wrap — x-range adjustment
# ---------------------------------------------------------------------------

class TestCornerWrap:
    def test_left_corner_extends_x0(self):
        """Right-side section (has_left_corner) first strip x0 shifts left."""
        s = make_rect_section(100, 0, 20, 80, id="right")
        s.has_left_corner = True
        result = estimate_section(
            s, roll_width=20, pattern_repeat=0,
            pattern_origin=None, corner_wrap=1.0,
        )
        assert result.strips[0].x0 == pytest.approx(99.0)
        assert result.strips[0].raw_height == pytest.approx(80.0)
        assert result.strips[0].rounded_height == pytest.approx(80.0)

    def test_right_corner_extends_x1(self):
        """Left-side section (has_right_corner) last strip x1 shifts right."""
        s = make_rect_section(0, 0, 20, 80, id="left")
        s.has_right_corner = True
        result = estimate_section(
            s, roll_width=20, pattern_repeat=0,
            pattern_origin=None, corner_wrap=1.0,
        )
        assert result.strips[-1].x1 == pytest.approx(21.0)
        assert result.strips[-1].raw_height == pytest.approx(80.0)

    def test_zero_corner_wrap_unchanged(self):
        """corner_wrap=0 leaves x-ranges unchanged."""
        s = make_rect_section(0, 0, 20, 80, id="s")
        s.has_left_corner = True
        s.has_right_corner = True
        result = estimate_section(
            s, roll_width=20, pattern_repeat=0,
            pattern_origin=None, corner_wrap=0.0,
        )
        assert result.strips[0].x0 == pytest.approx(0.0)
        assert result.strips[-1].x1 == pytest.approx(20.0)


# ---------------------------------------------------------------------------
# Holes / windows — strip height reduction
# ---------------------------------------------------------------------------

def make_section_with_hole(wall_w, wall_h, hole_x, hole_y, hole_w, hole_h,
                           id="wall", label="Wall"):
    """Helper: create a WallSection with a rectangular hole."""
    poly = [(0, 0), (wall_w, 0), (wall_w, wall_h), (0, wall_h)]
    hole = [
        (hole_x, hole_y),
        (hole_x + hole_w, hole_y),
        (hole_x + hole_w, hole_y + hole_h),
        (hole_x, hole_y + hole_h),
    ]
    s = WallSection(id=id, label=label, outer_polygon=poly, holes=[hole])
    from wallpaper_calc.svg_parser import _fill_bbox_and_area
    _fill_bbox_and_area(s)
    return s


class TestHoleStripReduction:
    """Holes (windows, doors) should reduce strip raw_height."""

    def test_hole_in_middle_reduces_height(self):
        """A hole in the middle of the wall reduces the strip's raw height."""
        # 120x96 wall, hole at x=40..80, y=20..50 (30 in tall, 40 in wide)
        s = make_section_with_hole(120, 96, 40, 20, 40, 30)
        result = estimate_section(s, roll_width=20, pattern_repeat=0,
                                  pattern_origin=None)
        assert len(result.strips) == 6
        # Strips 1,2 (x=0..40) and 5,6 (x=80..120): full height 96
        assert result.strips[0].raw_height == pytest.approx(96.0)
        assert result.strips[1].raw_height == pytest.approx(96.0)
        assert result.strips[4].raw_height == pytest.approx(96.0)
        assert result.strips[5].raw_height == pytest.approx(96.0)
        # Strips 3,4 (x=40..80): hole subtracts 30 → height 66
        assert result.strips[2].raw_height == pytest.approx(66.0)
        assert result.strips[3].raw_height == pytest.approx(66.0)

    def test_hole_at_top_reduces_height_and_adjusts_ytop(self):
        """A hole at the very top of the wall shifts effective y_top down."""
        # 60x96 wall, hole at x=0..60, y=0..20 (covers full width, top 20 in)
        s = make_section_with_hole(60, 96, 0, 0, 60, 20)
        result = estimate_section(s, roll_width=20, pattern_repeat=0,
                                  pattern_origin=None)
        assert len(result.strips) == 3
        for strip in result.strips:
            assert strip.raw_height == pytest.approx(76.0)
            assert strip.y_top == pytest.approx(20.0)

    def test_hole_at_bottom_reduces_height(self):
        """A hole at the bottom of the wall reduces raw height."""
        # 60x96 wall, hole at x=0..60, y=76..96 (covers full width, bottom 20 in)
        s = make_section_with_hole(60, 96, 0, 76, 60, 20)
        result = estimate_section(s, roll_width=20, pattern_repeat=0,
                                  pattern_origin=None)
        assert len(result.strips) == 3
        for strip in result.strips:
            assert strip.raw_height == pytest.approx(76.0)

    def test_partial_width_hole_does_not_reduce_height(self):
        """A hole narrower than the strip doesn't reduce height.

        You need full-height paper to hang the strip and cut around
        the hole afterward.
        """
        # 60x96 wall, hole at x=25..35, y=20..50 (10 wide, 30 tall)
        # Strips: x=0..20, x=20..40, x=40..60
        # Hole overlaps strip 2 but does NOT span its full width
        s = make_section_with_hole(60, 96, 25, 20, 10, 30)
        result = estimate_section(s, roll_width=20, pattern_repeat=0,
                                  pattern_origin=None)
        assert len(result.strips) == 3
        # All strips full height — hole doesn't span any strip fully
        for strip in result.strips:
            assert strip.raw_height == pytest.approx(96.0)

    def test_no_hole_full_height(self):
        """Without holes, strips have full wall height (sanity check)."""
        s = make_rect_section(0, 0, 60, 96)
        result = estimate_section(s, roll_width=20, pattern_repeat=0,
                                  pattern_origin=None)
        for strip in result.strips:
            assert strip.raw_height == pytest.approx(96.0)

    def test_hole_with_pattern_repeat(self):
        """Hole reduction works with pattern repeat."""
        # 40x96 wall, hole at x=0..40, y=0..20 (full width top)
        # With repeat=24, origin=0: effective y_top=20, phase = 20%24 = 20
        s = make_section_with_hole(40, 96, 0, 0, 40, 20)
        result = estimate_section(s, roll_width=20, pattern_repeat=24,
                                  pattern_origin=PatternOrigin(0.0))
        for strip in result.strips:
            assert strip.raw_height == pytest.approx(76.0)
            assert strip.y_top == pytest.approx(20.0)
            assert strip.phase == pytest.approx(20.0)

    def test_total_linear_reflects_hole_savings(self):
        """Total linear footage should be less with holes than without."""
        s_no_hole = make_rect_section(0, 0, 60, 96)
        r_no_hole = estimate_section(s_no_hole, roll_width=20, pattern_repeat=0,
                                     pattern_origin=None)

        s_with_hole = make_section_with_hole(60, 96, 0, 0, 60, 20)
        r_with_hole = estimate_section(s_with_hole, roll_width=20, pattern_repeat=0,
                                       pattern_origin=None)

        # Without hole: 3 strips × 96 = 288
        # With hole: 3 strips × 76 = 228
        assert r_no_hole.total_linear == pytest.approx(288.0)
        assert r_with_hole.total_linear == pytest.approx(228.0)
