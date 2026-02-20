"""
Generate an SVG 1.1 visualization of the wallpaper strip layout.

Shows wall outlines with strip rectangles overlaid, plus optional
pattern-origin and corner-line annotations.
"""

from __future__ import annotations

from typing import List, Optional
from xml.sax.saxutils import escape

from wallpaper_calc.models import (
    CornerLine,
    EstimationResult,
    GlobalResult,
    PatternOrigin,
    Strip,
    WallSection,
)

# Alternating strip colors: (rgb, opacity)
_STRIP_COLORS = [
    ("rgb(66,133,244)", "0.30"),    # blue
    ("rgb(52,168,83)", "0.30"),     # green
]
_OFFCUT_COLOR = ("rgb(251,188,4)", "0.40")  # amber for offcut-reused strips

_WALL_FILL = "#e8e8e8"
_WALL_STROKE = "#333333"
_HOLE_FILL = "#ffffff"
_HOLE_STROKE = "#666666"
_ORIGIN_COLOR = "#1a73e8"
_CORNER_COLOR = "#d93025"
_PATTERN_LINE_COLOR = "#999999"
_SEAM_COLOR = "#cc0000"
_LABEL_FONT_SIZE = 10
_LEGEND_FONT_SIZE = 11
_PADDING = 10  # inches of padding around the drawing


def _polygon_points(polygon: list) -> str:
    """Format polygon vertices as SVG points attribute."""
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in polygon)


def _fmt_inches(val: float) -> str:
    """Format a value in inches for display."""
    if val >= 12:
        return f"{val / 12:.1f} ft"
    return f"{val:.1f} in"


def _fill_attrs(color: tuple[str, str]) -> str:
    """Return SVG 1.1 fill and fill-opacity attributes."""
    return f'fill="{color[0]}" fill-opacity="{color[1]}"'


def generate_svg(
    results: GlobalResult,
    pattern_origin: Optional[PatternOrigin],
    corner_lines: List[CornerLine],
    output_path: str,
    pattern_repeat: float = 0.0,
    show_pattern_lines: bool = False,
) -> None:
    """
    Generate an SVG file showing wall outlines with strip rectangles overlaid.

    Args:
        results:            The full estimation result (all sections).
        pattern_origin:     Optional pattern origin line.
        corner_lines:       Corner line annotations.
        output_path:        Path to write the SVG file.
        pattern_repeat:     Vertical pattern repeat in inches.
        show_pattern_lines: Draw horizontal lines at pattern repeat
                            boundaries.
    """
    section_results = results.section_results
    if not section_results:
        return

    # Compute bounding box across all sections
    all_x_min = min(r.wall_section.x_min for r in section_results)
    all_x_max = max(r.wall_section.x_max for r in section_results)
    all_y_min = min(r.wall_section.y_min for r in section_results)
    all_y_max = max(r.wall_section.y_max for r in section_results)

    # Add padding and space for legend below
    legend_height = 20 + len(section_results) * 18
    pad = _PADDING
    vb_x = all_x_min - pad
    vb_y = all_y_min - pad
    vb_w = (all_x_max - all_x_min) + 2 * pad
    vb_h = (all_y_max - all_y_min) + 2 * pad + legend_height

    # SVG dimensions (1 unit = 1 inch in the drawing; scale for screen)
    px_per_inch = 4  # screen pixels per inch of wall
    svg_w = vb_w * px_per_inch
    svg_h = vb_h * px_per_inch

    parts: List[str] = []

    # SVG header
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'version="1.1" '
        f'width="{svg_w:.0f}" height="{svg_h:.0f}" '
        f'viewBox="{vb_x:.2f} {vb_y:.2f} {vb_w:.2f} {vb_h:.2f}">'
    )

    # Background
    parts.append(
        f'<rect x="{vb_x:.2f}" y="{vb_y:.2f}" '
        f'width="{vb_w:.2f}" height="{vb_h:.2f}" fill="white"/>'
    )

    # --- Wall outlines ---
    for result in section_results:
        section = result.wall_section
        pts = _polygon_points(section.outer_polygon)
        parts.append(
            f'<polygon points="{pts}" '
            f'fill="{_WALL_FILL}" stroke="{_WALL_STROKE}" '
            f'stroke-width="0.5"/>'
        )
        # Holes
        for hole in section.holes:
            hpts = _polygon_points(hole)
            parts.append(
                f'<polygon points="{hpts}" '
                f'fill="{_HOLE_FILL}" stroke="{_HOLE_STROKE}" '
                f'stroke-width="0.4" stroke-dasharray="2,2"/>'
            )

    # --- Strip rectangles ---
    for result in section_results:
        for strip in result.strips:
            if strip.served_from_offcut:
                color = _OFFCUT_COLOR
            else:
                color = _STRIP_COLORS[strip.column_index % len(_STRIP_COLORS)]

            x = strip.x0
            y = strip.y_top
            w = strip.x1 - strip.x0
            h = strip.raw_height

            parts.append(
                f'<rect x="{x:.2f}" y="{y:.2f}" '
                f'width="{w:.2f}" height="{h:.2f}" '
                f'{_fill_attrs(color)} stroke="#555555" stroke-width="0.3"/>'
            )

            # Strip number label
            cx = x + w / 2
            cy = y + h / 2
            parts.append(
                f'<text x="{cx:.2f}" y="{cy:.2f}" '
                f'text-anchor="middle" dominant-baseline="central" '
                f'font-family="sans-serif" font-size="{_LABEL_FONT_SIZE}" '
                f'fill="#333333">{strip.column_index + 1}</text>'
            )

            # Horizontal seam line
            if strip.seam_y is not None:
                sy = strip.seam_y
                parts.append(
                    f'<line x1="{x:.2f}" y1="{sy:.2f}" '
                    f'x2="{x + w:.2f}" y2="{sy:.2f}" '
                    f'stroke="{_SEAM_COLOR}" stroke-width="0.5" '
                    f'stroke-dasharray="2,1"/>'
                )

    # --- Pattern repeat lines ---
    if show_pattern_lines and pattern_repeat > 0:
        # Use explicit origin if provided; otherwise fall back to the
        # topmost y of all sections (same default the estimator uses).
        origin_y = (
            pattern_origin.y_inches
            if pattern_origin is not None
            else all_y_min
        )
        # Lines above the origin (toward smaller y)
        y = origin_y - pattern_repeat
        while y >= all_y_min - pad:
            parts.append(
                f'<line x1="{all_x_min - pad / 2:.2f}" '
                f'y1="{y:.2f}" '
                f'x2="{all_x_max + pad / 2:.2f}" '
                f'y2="{y:.2f}" '
                f'stroke="{_PATTERN_LINE_COLOR}" '
                f'stroke-width="0.3" '
                f'stroke-dasharray="1,3"/>'
            )
            y -= pattern_repeat
        # Lines below the origin (toward larger y)
        y = origin_y + pattern_repeat
        while y <= all_y_max + pad:
            parts.append(
                f'<line x1="{all_x_min - pad / 2:.2f}" '
                f'y1="{y:.2f}" '
                f'x2="{all_x_max + pad / 2:.2f}" '
                f'y2="{y:.2f}" '
                f'stroke="{_PATTERN_LINE_COLOR}" '
                f'stroke-width="0.3" '
                f'stroke-dasharray="1,3"/>'
            )
            y += pattern_repeat

    # --- Pattern origin line ---
    if pattern_origin is not None:
        oy = pattern_origin.y_inches
        parts.append(
            f'<line x1="{all_x_min - pad / 2:.2f}" y1="{oy:.2f}" '
            f'x2="{all_x_max + pad / 2:.2f}" y2="{oy:.2f}" '
            f'stroke="{_ORIGIN_COLOR}" stroke-width="0.5" '
            f'stroke-dasharray="3,2"/>'
        )
        parts.append(
            f'<text x="{all_x_max + pad / 2 + 1:.2f}" y="{oy:.2f}" '
            f'font-family="sans-serif" font-size="{_LABEL_FONT_SIZE - 1}" '
            f'fill="{_ORIGIN_COLOR}" dominant-baseline="central">'
            f'pattern origin</text>'
        )

    # --- Corner lines ---
    for cl in corner_lines:
        parts.append(
            f'<line x1="{cl.x_inches:.2f}" y1="{cl.y_top:.2f}" '
            f'x2="{cl.x_inches:.2f}" y2="{cl.y_bottom:.2f}" '
            f'stroke="{_CORNER_COLOR}" stroke-width="0.5" '
            f'stroke-dasharray="3,2"/>'
        )
        parts.append(
            f'<text x="{cl.x_inches:.2f}" y="{cl.y_top - 1.5:.2f}" '
            f'text-anchor="middle" '
            f'font-family="sans-serif" font-size="{_LABEL_FONT_SIZE - 1}" '
            f'fill="{_CORNER_COLOR}">{escape(cl.id)}</text>'
        )

    # --- Legend ---
    legend_y = all_y_max + pad + 5
    legend_x = all_x_min

    for i, result in enumerate(section_results):
        section = result.wall_section
        n_strips = len(result.strips)
        linear = _fmt_inches(result.total_linear)
        label = escape(section.label or section.id or f"Section {i + 1}")
        ty = legend_y + i * (_LEGEND_FONT_SIZE + 4)

        parts.append(
            f'<text x="{legend_x:.2f}" y="{ty:.2f}" '
            f'font-family="sans-serif" font-size="{_LEGEND_FONT_SIZE}" '
            f'fill="#333333">'
            f'{label}: {n_strips} strips, {linear} linear</text>'
        )

    # Color key
    key_y = legend_y + len(section_results) * (_LEGEND_FONT_SIZE + 4)
    parts.append(
        f'<rect x="{legend_x:.2f}" y="{key_y:.2f}" '
        f'width="8" height="8" {_fill_attrs(_STRIP_COLORS[0])} '
        f'stroke="#555" stroke-width="0.3"/>'
    )
    parts.append(
        f'<text x="{legend_x + 10:.2f}" y="{key_y + 6:.2f}" '
        f'font-family="sans-serif" font-size="{_LEGEND_FONT_SIZE - 1}" '
        f'fill="#555">new roll</text>'
    )
    parts.append(
        f'<rect x="{legend_x + 55:.2f}" y="{key_y:.2f}" '
        f'width="8" height="8" {_fill_attrs(_OFFCUT_COLOR)} '
        f'stroke="#555" stroke-width="0.3"/>'
    )
    parts.append(
        f'<text x="{legend_x + 65:.2f}" y="{key_y + 6:.2f}" '
        f'font-family="sans-serif" font-size="{_LEGEND_FONT_SIZE - 1}" '
        f'fill="#555">from offcut</text>'
    )

    parts.append("</svg>")

    svg_content = "\n".join(parts)
    with open(output_path, "w") as f:
        f.write(svg_content)
