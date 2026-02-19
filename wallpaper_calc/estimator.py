"""
Core wallpaper estimation algorithm.

For each WallSection, the estimator:
  1. Generates vertical strip columns of width `roll_width`.
  2. Clips the section polygon to each column using Sutherland-Hodgman.
  3. Computes the raw height (y-span) of the clipped polygon.
  4. Adds a pattern-phase offset so each strip starts at a pattern boundary.
  5. Applies greedy best-fit offcut reuse to reduce waste.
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
# Offcut reuse
# ---------------------------------------------------------------------------

_MIN_OFFCUT_DEFAULT = 2.0   # inches


def _apply_offcut_reuse(
    strips: List[Strip],
    min_offcut: float = _MIN_OFFCUT_DEFAULT,
    optimize: bool = False,
) -> None:
    """
    Apply greedy best-fit offcut reuse to a list of strips (modified in-place).

    If `optimize` is True, strips are processed in descending raw_height order
    (better bin-packing) and then re-sorted by column_index for display.

    A strip served from an offcut:
      - has served_from_offcut = True
      - has offcut_source = the column_index of the strip that produced the offcut
      - its rounded_height is set to raw_height (no new paper consumed)
      - may still produce a smaller offcut if the piece is larger than needed

    A strip NOT served from an offcut:
      - is cut from a fresh section of roll
      - if its offcut > min_offcut, the offcut enters the reuse pool
    """
    if optimize:
        processing_order = sorted(range(len(strips)), key=lambda i: -strips[i].raw_height)
    else:
        processing_order = list(range(len(strips)))

    pool: List[OffcutPiece] = []

    for idx in processing_order:
        strip = strips[idx]
        raw = strip.raw_height

        # Search pool for best fit: smallest piece that is still >= raw
        best_pool_idx: Optional[int] = None
        best_size = math.inf
        for j, piece in enumerate(pool):
            if piece.height >= raw and piece.height < best_size:
                best_pool_idx = j
                best_size = piece.height

        if best_pool_idx is not None:
            piece = pool.pop(best_pool_idx)
            strip.served_from_offcut = True
            strip.offcut_source = piece.source_strip_index
            strip.rounded_height = raw          # no new paper
            remainder = piece.height - raw
            if remainder >= min_offcut:
                pool.append(OffcutPiece(height=remainder, source_strip_index=strip.column_index))
            strip.offcut = 0.0
        else:
            # Fresh paper; may produce a reusable offcut
            if strip.offcut >= min_offcut:
                pool.append(OffcutPiece(height=strip.offcut, source_strip_index=strip.column_index))


# ---------------------------------------------------------------------------
# Strip generation
# ---------------------------------------------------------------------------

def _generate_strips(
    poly: list,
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
        y_top_strip = min(ys)
        raw_h = max(ys) - y_top_strip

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

        strips.append(Strip(
            column_index=col_idx,
            x0=x,
            x1=x1,
            y_top=y_top_strip,
            raw_height=raw_h,
            phase=phase,
            rounded_height=rounded_h,
            offcut=phase,
        ))

        x += roll_width
        col_idx += 1

    return strips


# ---------------------------------------------------------------------------
# Roll count
# ---------------------------------------------------------------------------

def _compute_roll_count(
    total_linear: float,
    roll_length: Optional[float],
) -> tuple[Optional[int], Optional[float]]:
    """Return (rolls_needed, waste_pct) given total linear inches needed."""
    if roll_length is None or roll_length <= 0:
        return None, None
    rolls = math.ceil(total_linear / roll_length) if total_linear > 0 else 0
    purchased = rolls * roll_length
    waste = (
        (purchased - total_linear) / purchased * 100.0
        if purchased > 0 else 0.0
    )
    return rolls, waste


# ---------------------------------------------------------------------------
# Single section estimation
# ---------------------------------------------------------------------------

def estimate_section(
    section: WallSection,
    roll_width: float,
    pattern_repeat: float,
    pattern_origin: Optional[PatternOrigin],
    roll_length: Optional[float] = None,
    min_offcut: float = _MIN_OFFCUT_DEFAULT,
    min_strip_fraction: float = 0.1,
    optimize_offcuts: bool = False,
) -> EstimationResult:
    """
    Estimate wallpaper needed for one WallSection.

    Args:
        section:            The wall section to process.
        roll_width:         Width of the wallpaper roll in inches.
        pattern_repeat:     Vertical pattern repeat in inches (0 = no repeat).
        pattern_origin:     Horizontal datum for pattern phase.  If None, the
                            top of the section's bounding box is used.
        roll_length:        Length of one roll in inches (optional; enables
                            roll count computation).
        min_offcut:         Minimum offcut height to track for reuse (inches).
        min_strip_fraction: Skip strips narrower than this fraction of roll_width.
        optimize_offcuts:   Sort strips by height before reuse calculation.

    Returns:
        EstimationResult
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
        poly, x_min, x_max, roll_width,
        pattern_repeat, origin_y, forced_phase,
        min_strip_fraction,
    )

    # Offcut reuse
    total_no_reuse = sum(s.rounded_height for s in strips)
    _apply_offcut_reuse(
        strips, min_offcut=min_offcut, optimize=optimize_offcuts,
    )
    total_new = sum(
        s.rounded_height for s in strips if not s.served_from_offcut
    )
    savings = total_no_reuse - total_new

    rolls_needed, waste_pct = _compute_roll_count(total_new, roll_length)

    return EstimationResult(
        wall_section=section,
        strips=strips,
        total_linear=total_new,
        total_linear_no_reuse=total_no_reuse,
        offcut_savings=savings,
        rolls_needed=rolls_needed,
        waste_pct=waste_pct,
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
) -> GlobalResult:
    """
    Estimate wallpaper for all wall sections and aggregate.

    Roll count is computed on the *global* total (rolls can be shared across
    sections — leftover from one section reused for the next).
    """
    results = [
        estimate_section(
            section=s,
            roll_width=roll_width,
            pattern_repeat=pattern_repeat,
            pattern_origin=pattern_origin,
            roll_length=None,           # compute globally below
            min_offcut=min_offcut,
            min_strip_fraction=min_strip_fraction,
            optimize_offcuts=optimize_offcuts,
        )
        for s in sections
    ]

    grand_total = sum(r.total_linear for r in results)
    grand_savings = sum(r.offcut_savings for r in results)

    grand_rolls, grand_waste = _compute_roll_count(grand_total, roll_length)

    return GlobalResult(
        section_results=results,
        grand_total_linear=grand_total,
        grand_rolls_needed=grand_rolls,
        grand_waste_pct=grand_waste,
        grand_offcut_savings=grand_savings,
    )
