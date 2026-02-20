"""
SVG parser: extracts WallSection polygons, PatternOrigin, and CornerLine objects
from an SVG file.

Supported SVG elements:
  <line id="pattern_origin">   — horizontal datum for pattern phase
  <path id="pattern_origin">   — horizontal datum (as a path with M/L/H/V)
  <line id="corner_*">         — vertical inner-corner markers
  <path id="corner_*">         — vertical inner-corner markers (as a path)
  <rect>                       — wall section or hole
  <polygon>                    — wall section or hole
  <path d="...">               — wall section (first subpath) + optional holes
                                 (subsequent subpaths); only M/L/H/V/Z supported

All element coordinates are resolved through the ancestor transform chain and
then divided by `scale` (SVG units per inch) to produce values in inches.
"""

from __future__ import annotations

import math
import re
import sys
import warnings
from typing import List, Optional, Tuple

import numpy as np
from lxml import etree

from wallpaper_calc.geometry import (
    bbox, net_area, point_in_polygon, polygon_area, polygon_centroid
)
from wallpaper_calc.models import (
    CornerLine, PatternOrigin, Polygon, WallSection
)

SVG_NS = "http://www.w3.org/2000/svg"
INKSCAPE_NS = "http://www.inkscape.org/namespaces/inkscape"
_INKSCAPE_LABEL = f"{{{INKSCAPE_NS}}}label"

# IDs / classes that mark an element as a cutout (window/door/hole)
HOLE_ID_PREFIXES = ("hole", "window", "door", "cutout")
HOLE_CLASSES = {"hole", "window", "door", "cutout"}

# IDs that mark special line elements
PATTERN_ORIGIN_IDS = {"pattern_origin", "pattern-origin"}
CORNER_ID_PREFIX = "corner_"


# ---------------------------------------------------------------------------
# Transform matrix helpers
# ---------------------------------------------------------------------------

def _identity() -> np.ndarray:
    return np.eye(3, dtype=float)


def _parse_number_list(s: str) -> List[float]:
    """Parse a whitespace/comma separated list of floats."""
    return [float(x) for x in re.split(r"[\s,]+", s.strip()) if x]


def _parse_single_transform(token: str) -> np.ndarray:
    """
    Parse one SVG transform function and return a 3×3 matrix.
    Handles: matrix, translate, scale, rotate, skewX, skewY.
    """
    m = re.match(r"(\w+)\(([^)]*)\)", token.strip())
    if not m:
        return _identity()
    name = m.group(1).lower()
    args = _parse_number_list(m.group(2))

    M = _identity()
    if name == "matrix":
        # matrix(a,b,c,d,e,f)  — SVG column-major: a,b = col0; c,d = col1; e,f = translation
        if len(args) >= 6:
            a, b, c, d, e, f = args[:6]
            M = np.array([[a, c, e],
                          [b, d, f],
                          [0, 0, 1]], dtype=float)
    elif name == "translate":
        tx = args[0] if len(args) >= 1 else 0.0
        ty = args[1] if len(args) >= 2 else 0.0
        M[0, 2] = tx
        M[1, 2] = ty
    elif name == "scale":
        sx = args[0] if len(args) >= 1 else 1.0
        sy = args[1] if len(args) >= 2 else sx
        M[0, 0] = sx
        M[1, 1] = sy
    elif name == "rotate":
        angle_deg = args[0] if len(args) >= 1 else 0.0
        cx = args[1] if len(args) >= 2 else 0.0
        cy = args[2] if len(args) >= 3 else 0.0
        rad = math.radians(angle_deg)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        # Rotation about (cx, cy): translate to origin, rotate, translate back
        M = np.array([
            [cos_a, -sin_a, cx - cx * cos_a + cy * sin_a],
            [sin_a,  cos_a, cy - cx * sin_a - cy * cos_a],
            [0,      0,     1]
        ], dtype=float)
    elif name == "skewx":
        angle_deg = args[0] if args else 0.0
        M[0, 1] = math.tan(math.radians(angle_deg))
    elif name == "skewy":
        angle_deg = args[0] if args else 0.0
        M[1, 0] = math.tan(math.radians(angle_deg))

    return M


def _parse_transform_attr(transform_str: str) -> np.ndarray:
    """
    Parse an SVG transform attribute (may contain multiple functions) and
    return the composed 3×3 matrix.  Functions are composed left-to-right
    (each new function post-multiplies the accumulator).
    """
    tokens = re.findall(r"\w+\([^)]*\)", transform_str)
    M = _identity()
    for tok in tokens:
        M = M @ _parse_single_transform(tok)
    return M


def _get_cumulative_transform(element) -> np.ndarray:
    """
    Walk the lxml ancestor chain and compose all transform attributes.
    Root-most transforms are applied first (outer transforms wrap inner).
    """
    transforms: List[np.ndarray] = []
    el = element
    while el is not None:
        t_str = el.get("transform", "")
        if t_str.strip():
            transforms.append(_parse_transform_attr(t_str))
        el = el.getparent()

    # transforms[0] = element's own, transforms[-1] = outermost ancestor
    # Apply outermost first: result = transforms[-1] @ ... @ transforms[0]
    M = _identity()
    for t in reversed(transforms):
        M = M @ t
    return M


def _apply_transform(pts: List[Tuple[float, float]], M: np.ndarray) -> Polygon:
    """Apply a 3×3 homogeneous transform matrix to a list of (x, y) points."""
    result = []
    for x, y in pts:
        v = M @ np.array([x, y, 1.0])
        result.append((float(v[0]), float(v[1])))
    return result


# ---------------------------------------------------------------------------
# Path `d` parser (M/L/H/V/Z only; warns and skips on curves)
# ---------------------------------------------------------------------------

_PATH_TOKEN_RE = re.compile(
    r"([MLHVZmlhvzCSQTAcsqta])|"          # command letters
    r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)"  # numbers
)


def _parse_path_d(d: str, element_id: str = "") -> Optional[List[Polygon]]:
    """
    Parse an SVG path `d` attribute containing only straight-line commands.
    Returns a list of closed subpath polygons, or None if unsupported commands
    are encountered (a warning is printed and the element is skipped).

    The first subpath is the outer ring; subsequent subpaths are holes.
    """
    tokens = [m.group(0) for m in _PATH_TOKEN_RE.finditer(d)]

    subpaths: List[Polygon] = []
    current_subpath: List[Tuple[float, float]] = []
    current = [0.0, 0.0]
    start = [0.0, 0.0]
    cmd = "M"
    i = 0

    def consume_floats(n: int) -> Optional[List[float]]:
        nonlocal i
        result = []
        for _ in range(n):
            if i >= len(tokens):
                return None
            try:
                result.append(float(tokens[i]))
                i += 1
            except ValueError:
                return None
        return result

    while i < len(tokens):
        tok = tokens[i]
        i += 1

        if tok.isalpha() or tok in ("Z", "z"):
            cmd = tok
            if cmd in ("Z", "z"):
                current = list(start)
                if current_subpath:
                    subpaths.append(current_subpath)
                    current_subpath = []
            continue

        # tok is a number; put it back and parse args for current cmd
        i -= 1

        if cmd.upper() in ("C", "S", "Q", "T", "A"):
            id_info = f" (id={element_id!r})" if element_id else ""
            warnings.warn(
                f"Unsupported SVG path command '{cmd}'{id_info}: "
                "element contains curves and will be skipped. "
                "Use only straight-line segments (M/L/H/V/Z).",
                UserWarning, stacklevel=4
            )
            return None

        if cmd in ("M", "m"):
            args = consume_floats(2)
            if args is None:
                break
            if cmd == "M":
                current = [args[0], args[1]]
            else:
                current = [current[0] + args[0], current[1] + args[1]]
            start = list(current)
            if current_subpath:
                subpaths.append(current_subpath)
                current_subpath = []
            current_subpath.append((current[0], current[1]))
            cmd = "L" if cmd == "M" else "l"

        elif cmd in ("L", "l"):
            args = consume_floats(2)
            if args is None:
                break
            if cmd == "L":
                current = [args[0], args[1]]
            else:
                current = [current[0] + args[0], current[1] + args[1]]
            current_subpath.append((current[0], current[1]))

        elif cmd in ("H", "h"):
            args = consume_floats(1)
            if args is None:
                break
            current[0] = args[0] if cmd == "H" else current[0] + args[0]
            current_subpath.append((current[0], current[1]))

        elif cmd in ("V", "v"):
            args = consume_floats(1)
            if args is None:
                break
            current[1] = args[0] if cmd == "V" else current[1] + args[0]
            current_subpath.append((current[0], current[1]))

        else:
            # Unknown command; skip one token
            i += 1

    if current_subpath:
        subpaths.append(current_subpath)

    return subpaths if subpaths else None


# ---------------------------------------------------------------------------
# Element → polygon(s) conversion
# ---------------------------------------------------------------------------

def _local_name(tag: str) -> str:
    """Strip namespace from a lxml tag string."""
    if tag and tag.startswith("{"):
        return tag.split("}", 1)[1]
    return tag


def _el_name(el) -> str:
    """Return the element's inkscape:label, falling back to id if absent."""
    return el.get(_INKSCAPE_LABEL) or el.get("id") or ""


def _is_hole_element(el) -> bool:
    """Determine whether an element is marked as a cutout (hole)."""
    el_id = _el_name(el).lower()
    el_class = (el.get("class") or "").lower().split()
    if any(el_id.startswith(p) for p in HOLE_ID_PREFIXES):
        return True
    if any(c in HOLE_CLASSES for c in el_class):
        return True
    return False


def _element_to_polygons(
    el,
    scale: float,
) -> Tuple[Optional[Polygon], List[Polygon]]:
    """
    Convert a single SVG element to (outer_polygon, holes).
    Returns (None, []) if the element cannot be converted.
    Coordinates are transformed to absolute inches.
    """
    tag = _local_name(el.tag)
    M = _get_cumulative_transform(el)
    el_id = el.get("id", "")

    raw_pts: Optional[List[Tuple[float, float]]] = None
    extra_holes: List[Polygon] = []

    if tag == "rect":
        try:
            x = float(el.get("x") or 0)
            y = float(el.get("y") or 0)
            w = float(el.get("width") or 0)
            h = float(el.get("height") or 0)
        except ValueError:
            return None, []
        if w <= 0 or h <= 0:
            return None, []
        raw_pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]

    elif tag == "polygon":
        pts_attr = el.get("points", "")
        nums = _parse_number_list(pts_attr)
        if len(nums) < 6 or len(nums) % 2 != 0:
            return None, []
        raw_pts = [(nums[k], nums[k + 1]) for k in range(0, len(nums), 2)]

    elif tag == "path":
        d = el.get("d", "")
        subpaths = _parse_path_d(d, el_id)
        if not subpaths:
            return None, []
        raw_pts = subpaths[0]
        for sp in subpaths[1:]:
            transformed = _apply_transform(sp, M)
            scaled = [(x / scale, y / scale) for x, y in transformed]
            extra_holes.append(scaled)
    else:
        return None, []

    if raw_pts is None:
        return None, []

    transformed = _apply_transform(raw_pts, M)
    scaled: Polygon = [(x / scale, y / scale) for x, y in transformed]

    return scaled, extra_holes


# ---------------------------------------------------------------------------
# Main parser entry point
# ---------------------------------------------------------------------------

def parse_svg(
    path: str,
    scale: float = 1.0,
    label_map: Optional[dict] = None,
) -> Tuple[List[WallSection], Optional[PatternOrigin], List[CornerLine]]:
    """
    Parse an SVG file and extract:
      - WallSection list (outer polygons with associated holes)
      - PatternOrigin (optional)
      - CornerLine list

    Args:
        path:      Path to the SVG file.
        scale:     SVG units per inch.
        label_map: Dict mapping SVG element id → display label.

    Returns:
        (sections, pattern_origin, corner_lines)
    """
    if label_map is None:
        label_map = {}

    tree = etree.parse(path)
    root = tree.getroot()

    pattern_origin: Optional[PatternOrigin] = None
    corner_lines: List[CornerLine] = []
    wall_sections: List[WallSection] = []
    hole_elements: List[Tuple[Polygon, str]] = []  # (polygon, source_el_id)

    # Collect all candidate elements (depth-first, any depth)
    for el in root.iter():
        # Skip non-element nodes (comments, PIs) whose .tag is a callable
        if not isinstance(el.tag, str):
            continue
        tag = _local_name(el.tag)
        el_id = _el_name(el)
        el_id_lower = el_id.lower()

        # ---- Special line elements ----------------------------------------
        if tag == "line":
            M = _get_cumulative_transform(el)
            try:
                x1 = float(el.get("x1") or 0)
                y1 = float(el.get("y1") or 0)
                x2 = float(el.get("x2") or 0)
                y2 = float(el.get("y2") or 0)
            except ValueError:
                continue

            # Apply transform and scale
            p1 = _apply_transform([(x1, y1)], M)[0]
            p2 = _apply_transform([(x2, y2)], M)[0]
            px1, py1 = p1[0] / scale, p1[1] / scale
            px2, py2 = p2[0] / scale, p2[1] / scale

            if el_id_lower in PATTERN_ORIGIN_IDS:
                # Horizontal datum: use average y
                pattern_origin = PatternOrigin(y_inches=(py1 + py2) / 2.0)
            elif el_id_lower.startswith(CORNER_ID_PREFIX):
                # Vertical corner line
                corner_lines.append(CornerLine(
                    id=el_id,
                    x_inches=(px1 + px2) / 2.0,
                    y_top=min(py1, py2),
                    y_bottom=max(py1, py2),
                ))
            continue

        # ---- Path elements used as special lines (pattern_origin, corner) --
        if tag == "path" and (
            el_id_lower in PATTERN_ORIGIN_IDS
            or el_id_lower.startswith(CORNER_ID_PREFIX)
        ):
            d = el.get("d", "")
            subpaths = _parse_path_d(d, el_id)
            if subpaths and len(subpaths[0]) >= 2:
                M = _get_cumulative_transform(el)
                pts = _apply_transform(subpaths[0], M)
                px1, py1 = pts[0][0] / scale, pts[0][1] / scale
                px2, py2 = pts[-1][0] / scale, pts[-1][1] / scale

                if el_id_lower in PATTERN_ORIGIN_IDS:
                    pattern_origin = PatternOrigin(
                        y_inches=(py1 + py2) / 2.0
                    )
                elif el_id_lower.startswith(CORNER_ID_PREFIX):
                    corner_lines.append(CornerLine(
                        id=el_id,
                        x_inches=(px1 + px2) / 2.0,
                        y_top=min(py1, py2),
                        y_bottom=max(py1, py2),
                    ))
            continue

        # ---- Shape elements (rect / polygon / path) -----------------------
        if tag not in ("rect", "polygon", "path"):
            continue

        outer, extra_holes = _element_to_polygons(el, scale)
        if outer is None or len(outer) < 3:
            continue

        if _is_hole_element(el):
            hole_elements.append((outer, el_id))
            continue

        # Build WallSection
        label = label_map.get(el_id, el_id or f"wall_{len(wall_sections) + 1}")
        section = WallSection(
            id=el_id,
            label=label,
            outer_polygon=outer,
            holes=list(extra_holes),
        )
        _fill_bbox_and_area(section)
        wall_sections.append(section)

    # Associate free-standing hole elements with their enclosing wall sections
    for hole_poly, _ in hole_elements:
        centroid = polygon_centroid(hole_poly)
        for section in wall_sections:
            if point_in_polygon(centroid, section.outer_polygon):
                section.holes.append(hole_poly)
                _fill_bbox_and_area(section)  # recompute area
                break

    # Apply corner constraints: the section to the right of each corner line
    # inherits the pattern phase at the corner height from the left section.
    _apply_corner_constraints(wall_sections, corner_lines)

    return wall_sections, pattern_origin, corner_lines


def _fill_bbox_and_area(section: WallSection) -> None:
    """Populate bounding box and area fields on a WallSection."""
    if not section.outer_polygon:
        return
    x_min, x_max, y_min, y_max = bbox(section.outer_polygon)
    section.x_min = x_min
    section.x_max = x_max
    section.y_min = y_min
    section.y_max = y_max
    section.area_sqin = net_area(section.outer_polygon, section.holes)


def _apply_corner_constraints(
    sections: List[WallSection],
    corner_lines: List[CornerLine],
) -> None:
    """
    For each corner line, find the sections immediately left and right of it.
    Mark the right-side section with corner_y_top so the estimator can
    align its strips' pattern phase to the left section.
    """
    for corner in corner_lines:
        x = corner.x_inches

        # Sections that end at or before the corner (left side)
        left_candidates = [s for s in sections if s.x_max <= x + 1e-6]
        # Sections that start at or after the corner (right side)
        right_candidates = [s for s in sections if s.x_min >= x - 1e-6]

        if not left_candidates or not right_candidates:
            continue

        # Closest section on each side
        ref_section = max(left_candidates, key=lambda s: s.x_max)
        dep_section = min(right_candidates, key=lambda s: s.x_min)

        if ref_section is dep_section:
            continue

        # Store the corner y_top so the estimator can compute the forced phase:
        #   phase = (corner.y_top - pattern_origin_y) % repeat
        dep_section.corner_y_top = corner.y_top
        dep_section.has_left_corner = True
        ref_section.has_right_corner = True
