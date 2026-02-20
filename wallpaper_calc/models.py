"""Data classes shared across all modules."""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


# A single (x, y) point in absolute inches (after SVG transforms and scale applied)
Point = Tuple[float, float]

# An ordered list of vertices; the polygon auto-closes (last vertex connects to first)
Polygon = List[Point]


@dataclass
class WallSection:
    """One closed polygon representing a wall area."""
    id: str
    label: str
    outer_polygon: Polygon
    holes: List[Polygon] = field(default_factory=list)
    # y-coordinate of the corner's top (inches) when this section is constrained
    # by an inner corner.  The estimator computes the forced phase from this value
    # and the pattern origin.  None means no corner constraint — use the global
    # pattern_origin to compute phase independently for each strip.
    corner_y_top: Optional[float] = None
    has_left_corner: bool = False   # first strip's x0 extends left by corner_wrap
    has_right_corner: bool = False  # last strip's x1 extends right by corner_wrap
    # Derived; populated by compute_bbox() and compute_area()
    x_min: float = 0.0
    x_max: float = 0.0
    y_min: float = 0.0
    y_max: float = 0.0
    area_sqin: float = 0.0


@dataclass
class PatternOrigin:
    """Horizontal reference line defining y=0 of the pattern cycle (in inches)."""
    y_inches: float


@dataclass
class CornerLine:
    """Vertical line in the SVG marking an inner corner between two wall sections."""
    id: str
    x_inches: float   # x position of the corner
    y_top: float      # topmost y of the line (inches)
    y_bottom: float   # bottommost y of the line (inches)


@dataclass
class Strip:
    """One vertical strip of wallpaper cut from a roll."""
    column_index: int
    x0: float               # left edge (inches)
    x1: float               # right edge (inches)
    y_top: float            # top of polygon intersection (inches)
    raw_height: float       # polygon span in this column
    phase: float            # inches into pattern repeat at y_top
    rounded_height: float   # raw_height + phase (cut length from roll)
    offcut: float           # leftover from last pattern repeat in visible height
    served_from_offcut: bool = False
    offcut_source: Optional[int] = None   # column_index of the producing strip
    roll_number: Optional[int] = None     # 1-based roll number (None if from offcut pool)
    seam_y: Optional[float] = None        # wall y of horizontal seam (None = no seam)


@dataclass
class OffcutPiece:
    """An available offcut piece in the reuse pool."""
    height: float
    source_strip_index: int


@dataclass
class EstimationResult:
    """Full estimation result for one WallSection."""
    wall_section: WallSection
    strips: List[Strip]
    total_linear: float             # new paper consumed (inches)
    total_linear_no_reuse: float    # hypothetical without offcut reuse
    offcut_savings: float           # = total_linear_no_reuse - total_linear
    rolls_needed: Optional[int]     # None if roll_length not provided
    waste_pct: Optional[float]      # percentage of purchased paper wasted


@dataclass
class GlobalResult:
    """Aggregated result across all wall sections."""
    section_results: List[EstimationResult]
    grand_total_linear: float
    grand_rolls_needed: Optional[int]
    grand_waste_pct: Optional[float]
    grand_offcut_savings: float
