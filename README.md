# wallpaper-calc

A command-line tool for estimating wallpaper needed for oddly-shaped wall areas
(stairways, walls with windows/doors, multi-section corners). You describe the
wall geometry in an SVG file drawn to scale, and the tool computes strip counts,
linear footage, pattern waste, offcut reuse savings, and roll counts.

## Installation

Modern systems (macOS with Homebrew Python, recent Ubuntu/Debian) use an
"externally managed" Python that blocks system-wide `pip install`. Use a
virtual environment:

```bash
cd wallpaper-calc            # the directory containing pyproject.toml
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

This creates a virtual environment and installs the `wallpaper-calc`
command into it. You'll need to `source .venv/bin/activate` each time
you open a new terminal. You can also run via `python -m wallpaper_calc`.

Requires Python 3.10+.

## Quick start

Given a simple rectangular wall SVG:

```xml
<svg xmlns="http://www.w3.org/2000/svg" width="120" height="96">
  <rect id="wall1" x="0" y="0" width="120" height="96"/>
</svg>
```

Run:

```bash
wallpaper-calc wall.svg --roll-width 20.5 --pattern-repeat 24
```

For roll count and feet output:

```bash
wallpaper-calc wall.svg --roll-width 20.5 --pattern-repeat 24 \
    --roll-length 396 --units ft --verbose
```

## Workflows

There are several ways to create the SVG input file. Pick whichever fits
your situation.

### 1. Draw directly in Inkscape

Best for: one-off measurements where you already know the dimensions.

1. Open Inkscape, set document units to inches
   (File > Document Properties > Display units: in)
2. Draw the wall outline using the polygon/line tool or rectangle tool
3. Add annotations (pattern origin, corner lines, hole labels) as described
   in the [SVG conventions](#svg-conventions) section below
4. Save as **Plain SVG** (File > Save As > Plain SVG)
5. Run wallpaper-calc with `--scale 25.4` (the default for Inkscape files
   with display units set to inches)

### 2. Fusion 360 > DXF > Inkscape > SVG

Best for: complex or constrained geometry where you want parametric
dimensions. Fusion handles the constraints; Inkscape handles the
annotation.

**In Fusion 360:**

1. Create a sketch of the wall profile (use constraints to lock dimensions)
2. Make sure that wall outlines are closed shapes (should appear blue when hovered over)
3. Export the sketch: right-click the sketch in the Browser panel >
   Save As DXF
   - set units to whatever you measured in
   - uncheck "visible geometry/points"
   - uncheck "visible geometry/projected geometry"
   - uncheck "visible geometry/construction geometry"
4. The DXF will contain the raw geometry (polylines, lines) but no wallpaper-calc metadata

**In Inkscape:**

5. Import the DXF: File > Open > select the `.dxf` file
   - Inkscape's DXF import dialog may ask about scale; choose the option
     that preserves your Fusion dimensions (typically "Read from file", or use the default and adjust `--scale` later)
   - The import may bring in construction geometry or extra lines from
     Fusion; delete anything you don't need
6. Verify dimensions: use Inkscape's measure tool (M) to spot-check a
   known dimension. If it's off, adjust the `--scale` parameter when
   running wallpaper-calc
7. Clean up the geometry:
   - Fusion exports may use `<path>` elements with many short line segments;
     these work fine (only curves are rejected)
   - If shapes imported as groups, that's OK — transforms are resolved
     automatically
   - Make sure wall outlines are closed shapes (the last point connects
     back to the first)
8. Add annotations as described in the [SVG conventions](#svg-conventions)
   and [Inkscape tips](#inkscape-tips) sections below
9. Save as **Plain SVG** (not Inkscape SVG, which adds extra namespaces
   that won't cause problems but add clutter)

**Run:**

```bash
wallpaper-calc wall.svg --roll-width 20.5 --pattern-repeat 24
```

If your Fusion sketch was in millimeters and Inkscape preserved those units:

```bash
# 25.4 mm per inch
wallpaper-calc wall.svg --roll-width 20.5 --pattern-repeat 24 --scale 25.4
```

### 3. Hand-code the SVG

Best for: simple shapes where it's faster to type coordinates than draw.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="100" height="120">
  <!-- L-shaped stairway wall (all dimensions in inches, scale=1) -->
  <polygon id="stair_wall"
    points="0,0 60,0 60,40 100,40 100,120 0,120"/>

  <!-- Optional: pattern origin at ceiling line -->
  <line id="pattern_origin" x1="0" y1="0" x2="100" y2="0"/>
</svg>
```

Remember that SVG coordinates have **y increasing downward** (0 is the top
of the document, larger values go toward the floor).

## SVG conventions

wallpaper-calc recognizes specific SVG elements and naming conventions.

For all naming conventions below, the element's SVG `id` attribute is checked
first. If `id` is absent, the Inkscape `inkscape:label` attribute is used as a
fallback, so you can set these names in either the **ID** or **Label** field of
Inkscape's Object Properties dialog.

### Wall sections

Any `<rect>`, `<polygon>`, or `<path>` element that isn't marked as a hole
(see below) is treated as a wall section. Each wall section becomes an
independent estimation unit with its own strips.

- **`<rect>`** — simple rectangular walls
- **`<polygon>`** — arbitrary straight-edged shapes (stairways, angled walls)
- **`<path>`** — must use only straight-line commands: `M`, `L`, `H`, `V`, `Z`
  (both absolute and relative). Curves (`C`, `S`, `Q`, `T`, `A`) trigger a
  warning and the element is skipped

Give each wall section a meaningful `id` attribute so you can identify it in
the output and use `--label` and `--section` options:

```xml
<polygon id="stair_wall" points="0,0 60,0 60,40 100,40 100,120 0,120"/>
```

### Pattern origin line

A horizontal `<line>` or `<path>` element with `id="pattern_origin"` (or
`id="pattern-origin"`) defines the y-coordinate where the wallpaper pattern
cycle begins. This is typically the ceiling line.

```xml
<line id="pattern_origin" x1="0" y1="0" x2="200" y2="0" stroke="blue"/>
<!-- or, as a path: -->
<path id="pattern_origin" d="M 0,0 H 200" stroke="blue" fill="none"/>
```

The tool uses the average y of the two endpoints. If omitted, each wall
section uses its own top edge as the pattern origin.

### Corner lines

A vertical `<line>` or `<path>` with an `id` starting with `corner_` marks
an inner corner between two wall sections. This forces pattern alignment: the
section to the right of the corner inherits the pattern phase from the left
section at the corner height.

```xml
<line id="corner_stair" x1="80" y1="0" x2="80" y2="100" stroke="red"/>
<!-- or, as a path: -->
<path id="corner_stair" d="M 80,0 V 100" stroke="red" fill="none"/>
```

The tool uses the average x of the endpoints for the corner position, and
the min/max y for the corner height range.

### Holes (windows, doors, cutouts)

There are two ways to define cutouts:

**Method 1: Named elements.** Give any shape element an `id` that starts
with `hole`, `window`, `door`, or `cutout` (or a `class` containing one of
those words). The tool associates the cutout with whichever wall section
contains its centroid.

```xml
<rect id="window1" x="30" y="20" width="20" height="30"/>
```

**Method 2: Path subpaths.** In a `<path>` element, the first subpath is
the wall outline and any subsequent subpaths are holes.

```xml
<path id="wall_with_window"
  d="M 0,0 L 100,0 L 100,96 L 0,96 Z
     M 30,20 L 50,20 L 50,50 L 30,50 Z"/>
```

### Transforms

Elements inside `<g transform="...">` groups are handled correctly. The
tool composes all ancestor transforms (translate, scale, rotate, matrix,
skewX, skewY) and applies them before converting to inches. You don't need
to flatten transforms before running the tool.

### Coordinate system

SVG uses a y-down coordinate system: y=0 is the top of the document
(ceiling), y increases toward the floor. All coordinates in the SVG are
divided by the `--scale` factor to convert to inches.

## CLI reference

```
wallpaper-calc [OPTIONS] SVG_FILE
```

### Required

| Option | Description |
|---|---|
| `SVG_FILE` | Path to the SVG file describing wall geometry |
| `--roll-width FLOAT` | Wallpaper roll width in inches |

### Optional

| Option | Default | Description |
|---|---|---|
| `--pattern-repeat FLOAT` | `0.0` | Vertical pattern repeat in inches (0 = no repeat) |
| `--scale FLOAT` | `25.4` | SVG units per inch (25.4 for Inkscape files with display units set to inches) |
| `--roll-length FLOAT` | — | Roll length in inches; enables roll count output |
| `--label ID:NAME` | — | Map element id to display name (repeatable) |
| `--min-offcut FLOAT` | `2.0` | Minimum offcut height (inches) to track for reuse |
| `--min-strip-width FLOAT` | `0.1` | Skip strips narrower than this fraction of roll width |
| `--section ID` | — | Process only this wall section id (repeatable) |
| `--optimize-offcuts` | off | Sort strips by height before offcut reuse (may improve savings) |
| `--units [in\|ft\|cm]` | `in` | Display units for output |
| `--verbose` | off | Show per-strip breakdown table |
| `--output-svg PATH` | — | Write a strip-layout SVG 1.1 visualization to PATH |
| `--show-pattern-lines` | off | Draw pattern-repeat boundary lines on the SVG visualization |
| `--corner-wrap FLOAT` | `1.0` | Corner wrap allowance in inches per side (0 to disable); adjusts displayed x-ranges of strips at inner corners |
| `--allow-seams` | off | Allow horizontal seams so roll-end remnants are used instead of wasted; reduces roll count at the cost of visible seams |
| `--show-ft` | off | When `--units=in`, also show each summary value in feet / sq ft (strip table unchanged) |

### Examples

```bash
# Basic rectangular wall, no pattern
wallpaper-calc wall.svg --roll-width 20.5

# With pattern repeat and roll count
wallpaper-calc wall.svg --roll-width 20.5 --pattern-repeat 24 --roll-length 396

# Output in feet, verbose strip table
wallpaper-calc wall.svg --roll-width 20.5 --pattern-repeat 24 \
    --roll-length 396 --units ft --verbose

# Multi-section wall with labels
wallpaper-calc walls.svg --roll-width 20.5 --pattern-repeat 24 \
    --label stair_wall:"Stair Wall" --label landing:"Landing"

# Process only one section
wallpaper-calc walls.svg --roll-width 20.5 --section stair_wall

# SVG drawn in millimeters
wallpaper-calc wall_mm.svg --roll-width 20.5 --pattern-repeat 24 --scale 25.4

# Optimize offcut reuse
wallpaper-calc wall.svg --roll-width 20.5 --pattern-repeat 24 --optimize-offcuts

# Generate a strip-layout visualization SVG with pattern lines
wallpaper-calc wall.svg --roll-width 20.5 --pattern-repeat 24 \
    --output-svg layout.svg --show-pattern-lines

# Allow horizontal seams to maximize roll utilization
wallpaper-calc wall.svg --roll-width 20.5 --pattern-repeat 24 \
    --roll-length 396 --allow-seams

# Disable corner wrap display (show exact polygon x-ranges)
wallpaper-calc wall.svg --roll-width 20.5 --corner-wrap 0
```

## Web GUI

wallpaper-calc includes an optional browser-based GUI that provides the same
capabilities as the CLI — upload an SVG, set all parameters, and see the text
report and strip-layout visualization — without touching the command line.

### Install

Flask is required. Install it into the same virtual environment you created
during [Installation](#installation):

```bash
source .venv/bin/activate          # if not already active
pip install -e ".[web]"            # adds Flask to the existing install
```

If you haven't set up the venv yet, create one that includes both the dev
and web extras in one step:

```bash
cd wallpaper-calc            # the directory containing pyproject.toml
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,web]"
```

If you see `error: externally-managed-environment` you are running pip
against the system Python instead of the venv. Activate the venv first
(see above), or use `pipx` to install into an automatically isolated
environment:

```bash
pipx install ".[web]" --spec .     # installs wallpaper-calc-web via pipx
```

### Launch

```bash
wallpaper-calc-web
```

Then open **http://127.0.0.1:5000** in your browser.

Options:

```
wallpaper-calc-web [--host HOST] [--port PORT] [--debug]
```

| Option | Default | Description |
|---|---|---|
| `--host` | `127.0.0.1` | Address to listen on (use `0.0.0.0` to allow remote access) |
| `--port` | `5000` | Port to listen on |
| `--debug` | off | Enable Flask auto-reload (for development) |

You can also run it as a module:

```bash
python -m wallpaper_calc.server --port 8080
```

### Usage

1. Click **Choose File** and select the wall geometry SVG
2. Fill in the parameters (roll width is required; everything else has sensible defaults)
3. Click **Estimate**
4. The right panel shows:
   - The text estimation report (same as CLI output)
   - The strip-layout SVG displayed inline
   - A **Download SVG** button to save the visualization

All CLI options are available in the form, including verbose strip table,
pattern lines, corner wrap, horizontal seams, and label/section filters.

## Inkscape tips

These tips cover the annotation step — adding the metadata that
wallpaper-calc needs after you've drawn or imported the wall geometry.

### Setting document scale

Inkscape saves SVG coordinates in its native user units. When you set
Display units to **in** in File > Document Properties, Inkscape reports
the scale as **0.039370 in per user unit** — meaning each user unit is
1/25.4 of an inch. Use `--scale 25.4` (the default):

```bash
wallpaper-calc wall.svg --roll-width 20.5 --pattern-repeat 24
# no --scale needed; 25.4 is the default for Inkscape files
```

For other coordinate systems use the appropriate scale:

| Coordinate system | `--scale` value |
|---|---|
| Inkscape (display units: in) | `25.4` ← default |
| Inkscape (display units: mm) | `25.4` |
| Inkscape (display units: px, 96 dpi) | `96` |
| Raw millimeters | `25.4` |
| Raw centimeters | `2.54` |
| Raw inches (e.g. hand-coded SVG with `--scale 1`) | `1` |

### Naming elements (setting IDs)

wallpaper-calc uses element `id` attributes to identify wall sections,
holes, and special lines.

**Method 1: Object Properties dialog**
1. Select the element
2. Object > Object Properties (or Shift+Ctrl+O on Linux, Shift+Cmd+O on Mac)
3. Type the ID in the Label or ID field

**Method 2: XML Editor**
1. Select the element
2. Edit > XML Editor (Shift+Ctrl+X / Shift+Cmd+X)
3. Find or add the `id` attribute and set its value

### Drawing the pattern origin line

1. Select the line tool (L) or pen tool (B)
2. Draw a horizontal line across the top of the wall at the ceiling height
3. Set its `id` to `pattern_origin` (see above for how to set IDs)
4. The exact x-coordinates don't matter — only the y-position is used

The pattern origin can also be a `<path>` with a horizontal segment
(e.g., `d="M 0,0 H 200"`). This is what Inkscape produces if you draw
with the pen tool.

### Drawing corner lines

1. Draw a vertical line at the inner corner between two wall sections
2. Set its `id` to something starting with `corner_` (e.g., `corner_stair`)
3. The line should span the full height of the corner (y_top to y_bottom)
4. The x-position of the line should be at the boundary between the two
   wall sections

Corner lines can also be `<path>` elements with a vertical segment
(e.g., `d="M 80,0 V 100"`). Corner lines only affect pattern alignment
when there are **separate** wall section elements on each side — a corner
inside a single polygon has no effect on phase calculation.

### Marking holes

For windows, doors, or other cutouts:

1. Draw the cutout shape as a `<rect>` or `<polygon>` on top of the wall
2. Set its `id` to start with `window`, `door`, `hole`, or `cutout`
   (e.g., `window_left`, `door1`)
3. Make sure the cutout is geometrically inside the wall section — the tool
   uses the cutout's centroid to figure out which section it belongs to

Alternatively, if you drew the wall as a `<path>`, you can add cutouts as
additional subpaths in the same `d` attribute (the first subpath is the
wall, subsequent subpaths are holes).

### Saving

Always save as **Plain SVG** (File > Save As, choose "Plain SVG" from the
format dropdown). Inkscape SVG works too but adds extra namespace
attributes. Avoid saving as "Optimized SVG" as it may strip IDs.

## Troubleshooting

### "No wall section polygons found"

- Make sure your SVG contains `<rect>`, `<polygon>`, or `<path>` elements
  (not just `<line>` or `<circle>`)
- Check that shapes aren't accidentally marked as holes (id starting with
  `hole`, `window`, `door`, or `cutout`)
- If using Inkscape SVG format, elements might be wrapped in layers with
  unusual namespaces — try saving as Plain SVG

### "Unsupported SVG path command... element contains curves"

The tool only handles straight-line path commands (M/L/H/V/Z). If your SVG
has curves (arcs, Beziers), you need to convert them to straight-line
approximations:

**In Inkscape:**
1. Select the path with curves
2. Extensions > Generate from Path > Flatten Beziers (set a small max
   distance, like 0.5)
3. Or: Path > Object to Path, then manually edit nodes to remove curves

**From Fusion DXF imports:** Fusion sketch arcs export as arc entities. When
Inkscape imports the DXF it may convert these to SVG arcs (`A` commands).
If this happens, use Inkscape's "Flatten Beziers" extension to approximate
arcs as line segments.

### Dimensions look wrong

- Check your `--scale` value. If the SVG is in mm but you used `--scale 1`,
  all dimensions will be 25.4x too large
- Use Inkscape's measure tool (M) to verify a known dimension in the SVG
- Fusion exports may use mm by default — use `--scale 25.4`

### Holes not subtracted from area

- Verify the hole element's `id` starts with `hole`, `window`, `door`, or
  `cutout`
- Make sure the hole shape is geometrically inside the wall section (the
  centroid of the hole must be inside the wall polygon)
- Check that the hole isn't in a separate SVG layer that's hidden or
  outside the main document area

### Corner pattern alignment not working

- Corner line `id` must start with `corner_` (with underscore)
- The corner line must be between two separate wall section elements (not
  two parts of the same polygon)
- Both wall sections must exist: one ending at or before the corner x, one
  starting at or after it

### Strips look too wide or too narrow

- `--roll-width` is in inches, not the display units. A 20.5-inch roll is
  always `--roll-width 20.5` regardless of `--units`
- Use `--verbose` to see the per-strip breakdown and verify x-ranges

## How it works

For each wall section, the estimator:

1. Divides the wall horizontally into columns of `--roll-width` inches
2. Clips the wall polygon to each column using the Sutherland-Hodgman
   algorithm
3. Measures the height (y-span) of the clipped polygon in each column,
   subtracting holes that span the full column width
4. Adds a pattern-phase offset so each strip starts at a pattern repeat
   boundary (based on `--pattern-repeat` and the pattern origin line);
   sections to the right of a `corner_*` line share the phase from the
   left section at the corner height
5. Allocates strips to physical rolls globally across all sections:
   - A strip that doesn't fit on the remaining roll either starts a new
     roll (default) or spans the boundary with a horizontal seam
     (`--allow-seams`)
   - Roll-end remainders and phase trims enter an offcut pool; shorter
     strips are served from the pool (best-fit) instead of new roll
   - Each strip is assigned a roll number and, if seamed, a seam position
6. Totals up linear footage consumed, roll count, waste percentage, and
   offcut savings

## License

MIT
