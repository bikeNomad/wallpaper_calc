"""
Core wallpaper estimation algorithm.

For each WallSection, the estimator:
  1. Generates vertical strip columns of width `roll_width`.
  2. Clips the section polygon to each column using Sutherland-Hodgman.
  3. Computes the raw height (y-span) of the clipped polygon.
  4. Adds a pattern-phase offset so each strip starts at a pattern boundary.
  5. Allocates strips to physical rolls (no horizontal seams), reusing
     roll-end offcuts and phase trims when possible.
  6. Aggregates all results into EstimationResult / GlobalResult.
"""

from __future__ import annotations

import math
from typing import List, Optional

from wallpaper_calc.geometry import bbox, clip_polygon_to_band
from wallpaper_calc.models import (
    EstimationResult,
    GlobalResult,
    OffcutPiece,
    PatternOrigin,
    Strip,
    WallSection,
)


# ---------------------------------------------------------------------------
# Phase calculation helpers
# ---------------------------------------------------------------------------

def _compute_phase(
    y_top: float,
    pattern_origin_y: float,
    pattern_repeat: float,
) -> float:
    """
    Return the distance (inches) from y_top down to the next pattern-boundary
    above or at y_top.

    In SVG coordinates y increases downward, so the "top" of a wall is the
    smaller y value.  The pattern starts at pattern_origin_y (ceiling line).
    The phase is how far we are into a repeat at y_top:
        raw_phase = (y_top - pattern_origin_y) % repeat
    We need to add (repeat - raw_phase) % repeat extra inches to get to the
    start of the next (or current, if exactly on a boundary) pattern repeat.

    Returns the additional length to prepend to the strip so it starts at a
    pattern boundary.  Returns 0 when y_top is already on a boundary.
    """
    if pattern_repeat <= 0:
        return 0.0
    raw_phase = (y_top - pattern_origin_y) % pattern_repeat
    # raw_phase is how far we are past the last boundary; we need to go
    # back that many inches, meaning the strip is cut raw_phase inches longer.
    return raw_phase % pattern_repeat   # 0 when on boundary


# ---------------------------------------------------------------------------
# Roll allocation and offcut reuse
# ---------------------------------------------------------------------------

_MIN_OFFCUT_DEFAULT = 2.0   # inches

# Sentinel value for offcut_source when the piece comes from a roll end
_ROLL_END_SOURCE = -1


def _allocate_strips_to_rolls(
    strips: List[Strip],
    roll_length: Optional[float],
    min_offcut: float = _MIN_OFFCUT_DEFAULT,
    optimize: bool = False,
    allow_seams: bool = False,
) -> Optional[int]:
    """
    Allocate strips to physical rolls and manage offcut reuse (in-place).

    Simulates sequential cutting from rolls.  For each strip:
      1. Check the offcut pool for a piece >= rounded_height (best fit).
      2. If no pool match, cut from the current roll.
         - If the strip doesn't fit, the roll remainder enters the pool
           and a new roll is started (no horizontal seams).
      3. Phase trims (top alignment waste) also enter the pool.

    A strip served from an offcut:
      - has served_from_offcut = True
      - has offcut_source = column_index of the producing strip, or
        _ROLL_END_SOURCE (-1) for a roll-end offcut

    Returns the number of rolls used, or None if roll_length is not set.
    """
    if optimize:
        processing_order = sorted(
            range(len(strips)),
            key=lambda i: -strips[i].raw_height,
        )
    else:
        processing_order = list(range(len(strips)))

    pool: List[OffcutPiece] = []
    has_rolls = roll_length is not None and roll_length > 0
    rolls_used = 0
    remaining = 0.0   # remaining on current roll (0 forces first roll)

    for idx in processing_order:
        strip = strips[idx]
        cut = strip.rounded_height

        # 1. Check offcut pool for best fit (>= cut length)
        best_pool_idx: Optional[int] = None
        best_size = math.inf
        for j, piece in enumerate(pool):
            if piece.height >= cut and piece.height < best_size:
                best_pool_idx = j
                best_size = piece.height

        if best_pool_idx is not None:
            piece = pool.pop(best_pool_idx)
            strip.served_from_offcut = True
            strip.offcut_source = piece.source_strip_index
            leftover = piece.height - cut
            if leftover >= min_offcut:
                pool.append(OffcutPiece(
                    height=leftover,
                    source_strip_index=strip.column_index,
                ))
            continue

        # 2. Cut from the current roll
        if has_rolls:
            if cut > remaining:
                if allow_seams and remaining > 0:
                    # Span the roll boundary: use all of remaining roll,
                    # then continue onto a new roll — no wasted remainder.
                    seam_cut_pos = remaining  # inches consumed from current roll
                    # Phase trim (top of strip, on current roll) → pool
                    if strip.phase >= min_offcut:
                        pool.append(OffcutPiece(
                            height=strip.phase,
                            source_strip_index=strip.column_index,
                        ))
                    rolls_used += 1
                    remaining = roll_length - (cut - seam_cut_pos)
                    strip.roll_number = rolls_used
                    # Seam wall-y: only record if visible (below trim zone)
                    seam_wall = seam_cut_pos - strip.phase
                    if seam_wall > 0:
                        strip.seam_y = strip.y_top + seam_wall
                    continue  # phase trim already added above
                else:
                    # Roll-end offcut (only when not using seams, so remainder
                    # isn't wasted)
                    if not allow_seams and remaining >= min_offcut:
                        pool.append(OffcutPiece(
                            height=remaining,
                            source_strip_index=_ROLL_END_SOURCE,
                        ))
                    # Start a new roll
                    rolls_used += 1
                    remaining = roll_length
            remaining -= cut
            strip.roll_number = rolls_used

        # 3. Phase trim enters the pool (physical top waste)
        if strip.phase >= min_offcut:
            pool.append(OffcutPiece(
                height=strip.phase,
                source_strip_index=strip.column_index,
            ))

    return rolls_used if has_rolls else None


# ---------------------------------------------------------------------------
# Strip generation
# ---------------------------------------------------------------------------

_MERGE_TOL = 0.5  # inches; merge holes within this gap


def _subtract_holes_from_span(
    wall_y_top: float,
    wall_y_bot: float,
    hole_intervals: List[tuple[float, float]],
) -> tuple[float, float]:
    """
    Given the wall's y-span [wall_y_top, wall_y_bot] and a list of hole
    intervals [(y_top, y_bot), ...], compute the effective y_top and
    raw_height of wall material remaining.

    Returns (effective_y_top, effective_raw_height).

    The effective y_top is the topmost point where wall material exists
    (important for pattern phase calculation).  The raw_height is the
    total height of wall material (full span minus hole coverage).
    """
    if not hole_intervals:
        return wall_y_top, wall_y_bot - wall_y_top

    # Merge overlapping/adjacent hole intervals, clipped to wall span
    clipped: List[tuple[float, float]] = []
    for h_top, h_bot in hole_intervals:
        ct = max(h_top, wall_y_top)
        cb = min(h_bot, wall_y_bot)
        if cb > ct + 1e-9:
            clipped.append((ct, cb))

    if not clipped:
        return wall_y_top, wall_y_bot - wall_y_top

    clipped.sort()
    merged: List[tuple[float, float]] = [clipped[0]]
    for ct, cb in clipped[1:]:
        if ct <= merged[-1][1] + _MERGE_TOL:
            merged[-1] = (merged[-1][0], max(merged[-1][1], cb))
        else:
            merged.append((ct, cb))

    # Total hole coverage
    hole_total = sum(b - t for t, b in merged)
    raw_h = (wall_y_bot - wall_y_top) - hole_total

    # Effective y_top: advance past all holes contiguous with top
    eff_y_top = wall_y_top
    for ht, hb in merged:
        if ht <= eff_y_top + _MERGE_TOL:
            eff_y_top = max(eff_y_top, hb)
        else:
            break

    return eff_y_top, max(raw_h, 0.0)


def _generate_strips(
    poly: list,
    holes: List[list],
    x_min: float,
    x_max: float,
    roll_width: float,
    pattern_repeat: float,
    origin_y: float,
    forced_phase: Optional[float],
    min_strip_fraction: float,
) -> List[Strip]:
    """
    Divide the wall polygon into vertical strip columns and compute
    the raw height, phase, and rounded height for each strip.

    Holes (windows, doors) are clipped to each strip band and their
    y-spans are subtracted from the strip's raw height.
    """
    strips: List[Strip] = []
    x = x_min
    col_idx = 0

    while x < x_max - 1e-9:
        x1 = min(x + roll_width, x_max)
        strip_w = x1 - x

        if strip_w < roll_width * min_strip_fraction:
            x += roll_width
            continue

        clipped = clip_polygon_to_band(poly, x, x1)
        if not clipped:
            x += roll_width
            col_idx += 1
            continue

        ys = [p[1] for p in clipped]
        wall_y_top = min(ys)
        wall_y_bot = max(ys)

        if wall_y_bot - wall_y_top < 1e-9:
            x += roll_width
            col_idx += 1
            continue

        # Clip each hole to this strip band and collect y-intervals.
        # A hole only reduces strip height if it spans the full width
        # of the strip — otherwise you need continuous paper and cut
        # around the hole after hanging.
        hole_intervals: List[tuple[float, float]] = []
        for hole in holes:
            h_clipped = clip_polygon_to_band(hole, x, x1)
            if h_clipped:
                h_xs = [p[0] for p in h_clipped]
                h_x_min, h_x_max = min(h_xs), max(h_xs)
                # Only count if hole spans full strip width
                if (h_x_min <= x + 1e-6
                        and h_x_max >= x1 - 1e-6):
                    h_ys = [p[1] for p in h_clipped]
                    hole_intervals.append(
                        (min(h_ys), max(h_ys)))


        y_top_strip, raw_h = _subtract_holes_from_span(
            wall_y_top, wall_y_bot, hole_intervals,
        )

        if raw_h < 1e-9:
            x += roll_width
            col_idx += 1
            continue

        if forced_phase is not None:
            phase = forced_phase
        else:
            phase = _compute_phase(
                y_top_strip, origin_y, pattern_repeat,
            )

        rounded_h = raw_h + phase

        # Offcut = unused portion of the last pattern repeat in the
        # visible (raw) height.  E.g. raw=27, repeat=17.5 → 27 mod 17.5
        # = 9.5 used, offcut = 17.5 − 9.5 = 8.0.
        if pattern_repeat > 0:
            remainder = raw_h % pattern_repeat
            strip_offcut = (pattern_repeat - remainder) % pattern_repeat
        else:
            strip_offcut = 0.0

        strips.append(Strip(
            column_index=col_idx,
            x0=x,
            x1=x1,
            y_top=y_top_strip,
            raw_height=raw_h,
            phase=phase,
            rounded_height=rounded_h,
            offcut=strip_offcut,
        ))

        x += roll_width
        col_idx += 1

    return strips


# ---------------------------------------------------------------------------
# Single section estimation
# ---------------------------------------------------------------------------

def estimate_section(
    section: WallSection,
    roll_width: float,
    pattern_repeat: float,
    pattern_origin: Optional[PatternOrigin],
    min_strip_fraction: float = 0.1,
    corner_wrap: float = 0.0,
) -> EstimationResult:
    """
    Estimate wallpaper needed for one WallSection.

    Generates strips and computes per-strip metrics.  Offcut reuse and
    roll allocation are deferred to ``estimate_all`` so they can operate
    across all sections globally.

    Args:
        section:            The wall section to process.
        roll_width:         Width of the wallpaper roll in inches.
        pattern_repeat:     Vertical pattern repeat in inches (0 = no repeat).
        pattern_origin:     Horizontal datum for pattern phase.  If None, the
                            top of the section's bounding box is used.
        min_strip_fraction: Skip strips narrower than this fraction of
                            roll_width.

    Returns:
        EstimationResult (with totals before offcut reuse)
    """
    poly = section.outer_polygon
    if not poly:
        return EstimationResult(
            wall_section=section,
            strips=[],
            total_linear=0.0,
            total_linear_no_reuse=0.0,
            offcut_savings=0.0,
            rolls_needed=None,
            waste_pct=None,
        )

    x_min, x_max, _y_min, _y_max = bbox(poly)

    # Determine pattern origin y (in inches)
    origin_y = (
        pattern_origin.y_inches
        if pattern_origin is not None
        else _y_min
    )

    # If this section is constrained by an inner corner, compute the forced
    # phase from the corner's y_top so all strips in this section share the
    # same pattern alignment as the adjacent section at the corner.
    forced_phase: Optional[float] = None
    if section.corner_y_top is not None and pattern_repeat > 0:
        forced_phase = _compute_phase(
            section.corner_y_top, origin_y, pattern_repeat,
        )

    strips = _generate_strips(
        poly, section.holes, x_min, x_max, roll_width,
        pattern_repeat, origin_y, forced_phase,
        min_strip_fraction,
    )

    # Extend x-ranges of corner strips for wrap allowance (display only;
    # heights and footage totals are unchanged).
    if corner_wrap > 0:
        if section.has_left_corner and strips:
            strips[0].x0 -= corner_wrap
        if section.has_right_corner and strips:
            strips[-1].x1 += corner_wrap

    total_no_reuse = sum(s.rounded_height for s in strips)

    return EstimationResult(
        wall_section=section,
        strips=strips,
        total_linear=total_no_reuse,
        total_linear_no_reuse=total_no_reuse,
        offcut_savings=0.0,
        rolls_needed=None,
        waste_pct=None,
    )


# ---------------------------------------------------------------------------
# Multi-section aggregation
# ---------------------------------------------------------------------------

def estimate_all(
    sections: List[WallSection],
    roll_width: float,
    pattern_repeat: float,
    pattern_origin: Optional[PatternOrigin],
    roll_length: Optional[float] = None,
    min_offcut: float = _MIN_OFFCUT_DEFAULT,
    min_strip_fraction: float = 0.1,
    optimize_offcuts: bool = False,
    corner_wrap: float = 0.0,
    allow_seams: bool = False,
) -> GlobalResult:
    """
    Estimate wallpaper for all wall sections and aggregate.

    Strips from all sections are collected and allocated to physical rolls
    globally (rolls can be shared across sections, and roll-end offcuts
    can serve shorter strips from any section).
    """
    results = [
        estimate_section(
            section=s,
            roll_width=roll_width,
            pattern_repeat=pattern_repeat,
            pattern_origin=pattern_origin,
            min_strip_fraction=min_strip_fraction,
            corner_wrap=corner_wrap,
        )
        for s in sections
    ]

    # Collect all strips across sections for global roll allocation
    all_strips: List[Strip] = []
    for r in results:
        all_strips.extend(r.strips)

    # Allocate strips to rolls, handling offcut reuse globally
    grand_rolls = _allocate_strips_to_rolls(
        all_strips,
        roll_length=roll_length,
        min_offcut=min_offcut,
        optimize=optimize_offcuts,
        allow_seams=allow_seams,
    )

    # Recompute per-section totals (some strips may now be served
    # from offcuts after global allocation)
    for r in results:
        total_new = sum(
            s.rounded_height for s in r.strips
            if not s.served_from_offcut
        )
        r.offcut_savings = r.total_linear_no_reuse - total_new
        r.total_linear = total_new

    grand_total = sum(r.total_linear for r in results)
    grand_savings = sum(r.offcut_savings for r in results)

    # Waste percentage based on rolls purchased
    grand_waste: Optional[float] = None
    if grand_rolls is not None and grand_rolls > 0 and roll_length:
        purchased = grand_rolls * roll_length
        grand_waste = (
            (purchased - grand_total) / purchased * 100.0
            if purchased > 0 else 0.0
        )

    return GlobalResult(
        section_results=results,
        grand_total_linear=grand_total,
        grand_rolls_needed=grand_rolls,
        grand_waste_pct=grand_waste,
        grand_offcut_savings=grand_savings,
    )
