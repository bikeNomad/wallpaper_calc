# Wallpaper Calculator — Project Summary

## What we covered

A complete CLI tool for estimating wallpaper for oddly-shaped wall areas (stairways, etc.),
built from scratch at `/Users/ned/src/wallpaper-calc/`.

---

## What we decided

**Input format:** SVG files drawn in any editor (Inkscape, etc.) to a known scale. Shapes are
`<rect>`, `<polygon>`, or straight-line `<path>` elements. No Bezier curve support — the tool
warns and skips those elements.

**Special SVG conventions:**
- `<line id="pattern_origin">` — horizontal datum for pattern phase (ceiling line)
- `<line id="corner_*">` — vertical inner corner between two wall sections
- Multi-subpath `<path>` → first subpath = outer wall, subsequent = holes (windows/doors)
- Elements with id/class prefixes `hole`, `window`, `door` → cutout shapes

**Algorithm:**
- Sutherland-Hodgman polygon clipper (pure Python, no Shapely)
- Strip heights include a **phase offset** so each strip starts at a pattern boundary:
  `rounded_height = raw_height + (y_top - origin_y) % repeat`
- **Corner matching:** the right-side section's strips use the phase at the corner's y_top,
  forcing pattern alignment across the inner corner
- **Offcut reuse:** greedy best-fit — smallest available offcut piece that fits the strip's raw height
- Left section is always the pattern reference; right section adjusts

**Output:** text report with per-section area, strip count, linear footage, offcut savings,
and (optionally) roll count and per-strip verbose table.

---

## Project structure

```
wallpaper_calc/
    __init__.py
    __main__.py        # python -m wallpaper_calc entry point
    cli.py             # Click CLI + output formatting
    svg_parser.py      # SVG parsing, transform resolution, polygon extraction
    geometry.py        # Sutherland-Hodgman clip, polygon area, bounding box
    estimator.py       # Strip generation, pattern rounding, offcut reuse
    models.py          # Dataclasses: WallSection, Strip, EstimationResult, etc.

tests/
    test_geometry.py
    test_svg_parser.py
    test_estimator.py
    test_cli.py
    fixtures/
        simple_rect.svg       # 120×96 in rectangle
        stairway.svg          # L-shaped stairway polygon
        with_window.svg       # Rectangle with door/window hole (multi-subpath path)
        multi_section.svg     # Two sections with pattern_origin + corner line
        transformed.svg       # Polygon inside nested <g transform="..."> groups
        offcut_case.svg       # Stepped polygon designed for verifiable offcut reuse
```

---

## Where we left off

- All **94 tests passing**
- Tool is installed and runnable as `wallpaper-calc`
- Smoke-tested against stairway SVG and multi-section SVG with corner line

### Install / run

```bash
cd /Users/ned/src/wallpaper-calc
pip install -e ".[dev]"

# Basic usage
wallpaper-calc mywall.svg --roll-width 20.5 --pattern-repeat 24

# With roll length, feet output, verbose strip table
wallpaper-calc mywall.svg --roll-width 20.5 --pattern-repeat 24 \
    --roll-length 396 --units ft --verbose

# Multi-section with named labels
wallpaper-calc walls.svg --roll-width 20.5 --pattern-repeat 24 \
    --label stair:"Stair Wall" --label landing:"Landing Wall"

# Run tests
pytest tests/ -v
```

---

## What's next

1. **Real-world SVG testing** — draw an actual stairway wall in Inkscape and run it through;
   the corner-matching logic is algorithmically correct but hasn't been tested against a
   hand-drawn SVG

2. **Diagonal/sloped wall edges** — the current approach takes `max(y) - min(y)` of the
   clipped polygon as strip height; for a sharply sloped stairway profile this is correct,
   but worth verifying visually with a real example

3. **Roll continuity across sections** — offcut reuse is currently per-section; leftover
   from one section's last strip could potentially feed another section's first strip

4. **README / usage docs** — practical Inkscape workflow: how to set the document scale,
   draw the `pattern_origin` line, name elements, draw corner lines

5. **Output format options** — CSV or JSON for import into a spreadsheet

6. **`--add-waste PCT` flag** — add a safety margin (e.g. 10%) to the final total
