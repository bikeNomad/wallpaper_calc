"""
Click CLI entry point and output formatting for wallpaper-calc.
"""

from __future__ import annotations

import math
import sys
from typing import Dict, List, Optional

import click

from wallpaper_calc.estimator import estimate_all
from wallpaper_calc.models import (
    CornerLine,
    EstimationResult,
    GlobalResult,
    PatternOrigin,
    Strip,
    WallSection,
)
from wallpaper_calc.svg_parser import parse_svg
from wallpaper_calc.visualize import generate_svg


# ---------------------------------------------------------------------------
# Unit conversion helpers
# ---------------------------------------------------------------------------

_UNIT_FACTORS = {
    "in": 1.0,
    "ft": 1.0 / 12.0,
    "cm": 2.54,
}
_UNIT_LABELS = {
    "in": "in",
    "ft": "ft",
    "cm": "cm",
}
_AREA_UNIT_LABELS = {
    "in": "sq in",
    "ft": "sq ft",
    "cm": "sq cm",
}


def _to_display(value_inches: float, units: str) -> float:
    return value_inches * _UNIT_FACTORS[units]


def _fmt(value_inches: float, units: str, decimals: int = 1) -> str:
    return f"{_to_display(value_inches, units):.{decimals}f} {_UNIT_LABELS[units]}"


def _fmt_area(value_sqin: float, units: str, decimals: int = 1) -> str:
    factor = _UNIT_FACTORS[units] ** 2
    return f"{value_sqin * factor:.{decimals}f} {_AREA_UNIT_LABELS[units]}"


def _fmt2(value_inches: float, units: str, show_ft: bool = False, decimals: int = 1) -> str:
    """Like _fmt, but appends (X.X ft) when units=='in' and show_ft is True."""
    s = _fmt(value_inches, units, decimals)
    if show_ft and units == "in":
        s += f"  ({value_inches / 12:.1f} ft)"
    return s


def _fmt_area2(value_sqin: float, units: str, show_ft: bool = False, decimals: int = 1) -> str:
    """Like _fmt_area, but appends (X.X sq ft) when units=='in' and show_ft is True."""
    s = _fmt_area(value_sqin, units, decimals)
    if show_ft and units == "in":
        s += f"  ({value_sqin / 144:.1f} sq ft)"
    return s


# ---------------------------------------------------------------------------
# CLI option helpers
# ---------------------------------------------------------------------------

class LabelParamType(click.ParamType):
    """Parse ID:Name label pairs."""
    name = "ID:NAME"

    def convert(self, value, param, ctx):
        if ":" not in value:
            self.fail(f"Expected ID:NAME format, got {value!r}", param, ctx)
        idx = value.index(":")
        return value[:idx], value[idx + 1:]


# ---------------------------------------------------------------------------
# Output formatting
# ---------------------------------------------------------------------------

def _section_header(section: WallSection, units: str) -> str:
    return (
        f"\n---- {section.label} (id: {section.id or '—'}) ----\n"
        f"Net area: {_fmt_area(section.area_sqin, units)}   "
        f"Strips: {{}}"   # placeholder; filled after strips are known
    )


def _strip_table(strips: List[Strip], units: str) -> str:
    ul = _UNIT_LABELS[units]
    hdr = (
        f"  {'Strip':>5}  {'x-range':^20}  {'Raw Ht':>10}  "
        f"{'Cut Ht':>10}  {'Phase':>9}  {'Offcut':>9}  Source"
    )
    lines = [hdr]
    lines.append("  " + "-" * len(hdr.rstrip()))
    for s in strips:
        if s.served_from_offcut:
            if s.offcut_source is not None and s.offcut_source >= 0:
                src = f"offcut (strip {s.offcut_source + 1})"
            else:
                src = "roll end"
        elif s.roll_number is not None:
            src = f"roll {s.roll_number}"
            if s.seam_y is not None:
                seam_from_top = s.seam_y - s.y_top
                src += f" (seam@{_to_display(seam_from_top, units):.1f}{ul})"
        else:
            src = "roll"
        x0 = _to_display(s.x0, units)
        x1 = _to_display(s.x1, units)
        raw = _to_display(s.raw_height, units)
        cut = _to_display(s.rounded_height, units)
        phase = _to_display(s.phase, units)
        offcut = _to_display(s.offcut, units)
        x_range = f"{x0:>7.1f}–{x1:<7.1f} {ul}"
        lines.append(
            f"  {s.column_index + 1:>5}  "
            f"{x_range:>20}  "
            f"{raw:>7.1f} {ul}  "
            f"{cut:>7.1f} {ul}  "
            f"{phase:>6.1f} {ul}  "
            f"{offcut:>6.1f} {ul}  "
            f"{src}"
        )
    return "\n".join(lines)


def _format_section_result(
    result: EstimationResult,
    units: str,
    verbose: bool,
    roll_length: Optional[float],
    show_ft: bool = False,
) -> str:
    s = result.wall_section
    lines: List[str] = []

    n_strips = len(result.strips)
    lines.append(
        f"\n---- {s.label} (id: {s.id or '—'}) ----\n"
        f"Net area: {_fmt_area2(s.area_sqin, units, show_ft)}   Strips: {n_strips}"
    )

    if verbose and result.strips:
        lines.append(_strip_table(result.strips, units))

    lines.append(
        f"\nLinear needed:       {_fmt2(result.total_linear, units, show_ft)}"
    )
    if result.offcut_savings > 0.001:
        pct = (result.offcut_savings / result.total_linear_no_reuse * 100.0
               if result.total_linear_no_reuse > 0 else 0.0)
        lines.append(
            f"Without offcut reuse:{_fmt2(result.total_linear_no_reuse, units, show_ft)}"
        )
        lines.append(
            f"Offcut savings:      {_fmt2(result.offcut_savings, units, show_ft)} ({pct:.1f}%)"
        )

    return "\n".join(lines)


def _format_global_result(
    global_result: GlobalResult,
    corner_lines: List[CornerLine],
    svg_path: str,
    roll_width: float,
    roll_length: Optional[float],
    pattern_repeat: float,
    scale: float,
    units: str,
    verbose: bool,
    corner_wrap: float = 0.0,
    show_ft: bool = False,
) -> str:
    ul = _UNIT_LABELS[units]
    lines: List[str] = []

    # Header
    lines.append("Wallpaper Estimation Report")
    lines.append("=" * 45)
    lines.append(f"Input:   {svg_path}")
    lines.append(f"Scale:   {scale} SVG units per inch")

    roll_desc = f"{_fmt2(roll_width, units, show_ft)} wide"
    if roll_length:
        roll_desc += f" × {_fmt2(roll_length, units, show_ft)} long"
    lines.append(f"Roll:    {roll_desc}")

    if pattern_repeat > 0:
        lines.append(f"Repeat:  {_fmt2(pattern_repeat, units, show_ft)}")
    else:
        lines.append("Repeat:  none")

    # Corner info
    if corner_lines:
        lines.append("")
        for cl in corner_lines:
            lines.append(
                f"Corner:  {cl.id}  x={_to_display(cl.x_inches, units):.1f} {ul}"
            )

    # Per-section results
    for result in global_result.section_results:
        lines.append(
            _format_section_result(result, units, verbose, roll_length, show_ft)
        )

    # Grand total
    lines.append("\n" + "=" * 45)
    lines.append(f"TOTAL LINEAR FOOTAGE:  {_fmt2(global_result.grand_total_linear, units, show_ft)}")

    if global_result.grand_offcut_savings > 0.001:
        lines.append(
            f"Total offcut savings:  {_fmt2(global_result.grand_offcut_savings, units, show_ft)}"
        )

    if global_result.grand_rolls_needed is not None:
        rolls = global_result.grand_rolls_needed
        lines.append(f"Rolls needed:          {rolls}")
        if roll_length and global_result.grand_waste_pct is not None:
            purchased = rolls * roll_length
            lines.append(
                f"  Roll usage:  {_fmt2(global_result.grand_total_linear, units, show_ft)} "
                f"of {_fmt2(purchased, units, show_ft)}  "
                f"({100.0 - global_result.grand_waste_pct:.1f}% utilization)"
            )
            lines.append(
                f"  Waste:       {_fmt2(purchased - global_result.grand_total_linear, units, show_ft)} "
                f"({global_result.grand_waste_pct:.1f}%)"
            )

    lines.append("")
    any_wrapped = any(
        r.wall_section.has_left_corner or r.wall_section.has_right_corner
        for r in global_result.section_results
    )
    if any_wrapped and corner_wrap > 0:
        lines.append(
            f"Note: corner wrap allowances ({_fmt(corner_wrap, units)} per side)"
            " shown in strip x-ranges; linear footage unchanged."
        )
    else:
        lines.append("Note: corner wrap allowances not included.")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI command
# ---------------------------------------------------------------------------

@click.command()
@click.argument("svg_file", type=click.Path(exists=True, dir_okay=False))
@click.option("--roll-width", required=True, type=float,
              help="Wallpaper roll width in inches.")
@click.option("--pattern-repeat", default=0.0, show_default=True, type=float,
              help="Vertical pattern repeat in inches (0 = no repeat).")
@click.option("--scale", default=25.4, show_default=True, type=float,
              help="SVG units per inch (25.4 for Inkscape files with display units set to inches).")
@click.option("--roll-length", default=None, type=float,
              help="Roll length in inches (enables roll count output).")
@click.option("--label", "labels", multiple=True, type=LabelParamType(),
              metavar="ID:NAME",
              help="Map SVG element id to display name (repeatable).")
@click.option("--min-offcut", default=2.0, show_default=True, type=float,
              help="Minimum offcut height to track for reuse (inches).")
@click.option("--min-strip-width", default=0.1, show_default=True, type=float,
              help="Ignore strips narrower than this fraction of roll width.")
@click.option("--section", "section_ids", multiple=True, metavar="ID",
              help="Process only this wall section id (repeatable).")
@click.option("--optimize-offcuts", is_flag=True, default=False,
              help="Sort strips by height before offcut reuse (may improve savings).")
@click.option("--units", default="in", show_default=True,
              type=click.Choice(["in", "ft", "cm"]),
              help="Display units for output.")
@click.option("--verbose", is_flag=True, default=False,
              help="Show per-strip breakdown table.")
@click.option("--output-svg", default=None, type=click.Path(dir_okay=False),
              metavar="PATH",
              help="Write a strip-layout SVG visualization to PATH.")
@click.option("--show-pattern-lines", is_flag=True, default=False,
              help="Draw pattern repeat boundaries in the SVG output.")
@click.option("--corner-wrap", default=1.0, show_default=True, type=float,
              help="Corner wrap allowance in inches per side (0 to disable).")
@click.option("--allow-seams", is_flag=True, default=False,
              help="Allow horizontal seams so roll-end remnants are fully used.")
@click.option("--show-ft", is_flag=True, default=False,
              help="When --units=in, also show summary values in feet / sq ft.")
def main(
    svg_file: str,
    roll_width: float,
    pattern_repeat: float,
    scale: float,
    roll_length: Optional[float],
    labels: tuple,
    min_offcut: float,
    min_strip_width: float,
    section_ids: tuple,
    optimize_offcuts: bool,
    units: str,
    verbose: bool,
    output_svg: Optional[str],
    show_pattern_lines: bool,
    corner_wrap: float,
    allow_seams: bool,
    show_ft: bool,
) -> None:
    """Estimate wallpaper needed for oddly-shaped wall areas described in SVG_FILE."""

    if roll_width <= 0:
        raise click.UsageError("--roll-width must be positive.")
    if scale <= 0:
        raise click.UsageError("--scale must be positive.")

    label_map: Dict[str, str] = dict(labels)

    # Parse SVG
    try:
        sections, pattern_origin, corner_lines = parse_svg(
            svg_file, scale=scale, label_map=label_map
        )
    except Exception as exc:
        click.echo(f"Error parsing SVG: {exc}", err=True)
        sys.exit(1)

    if not sections:
        click.echo(
            "No wall section polygons found in the SVG.\n"
            "Make sure your SVG contains <rect>, <polygon>, or <path> elements "
            "with straight-line segments.",
            err=True,
        )
        sys.exit(1)

    # Filter sections if requested
    if section_ids:
        sections = [s for s in sections if s.id in section_ids]
        if not sections:
            click.echo(
                f"No sections found matching ids: {', '.join(section_ids)}", err=True
            )
            sys.exit(1)

    # Run estimation
    global_result = estimate_all(
        sections=sections,
        roll_width=roll_width,
        pattern_repeat=pattern_repeat,
        pattern_origin=pattern_origin,
        roll_length=roll_length,
        min_offcut=min_offcut,
        min_strip_fraction=min_strip_width,
        optimize_offcuts=optimize_offcuts,
        corner_wrap=corner_wrap,
        allow_seams=allow_seams,
    )

    # Format and print
    output = _format_global_result(
        global_result=global_result,
        corner_lines=corner_lines,
        svg_path=svg_file,
        roll_width=roll_width,
        roll_length=roll_length,
        pattern_repeat=pattern_repeat,
        scale=scale,
        units=units,
        verbose=verbose,
        corner_wrap=corner_wrap,
        show_ft=show_ft,
    )
    click.echo(output)

    # Optional SVG visualization
    if output_svg:
        generate_svg(
            results=global_result,
            pattern_origin=pattern_origin,
            corner_lines=corner_lines,
            output_path=output_svg,
            pattern_repeat=pattern_repeat,
            show_pattern_lines=show_pattern_lines,
        )
        click.echo(f"\nStrip layout written to {output_svg}")
