"""
Local web-server GUI for wallpaper-calc.

Run with:
    wallpaper-calc-web
or:
    python -m wallpaper_calc.server
"""

from __future__ import annotations

import os
import tempfile
from typing import Optional

try:
    from flask import Flask, Response, jsonify, request
except ImportError:
    raise SystemExit(
        "Flask is required for the web GUI.\n"
        "Install it with:  pip install flask\n"
        "or:               pip install -e '.[web]'"
    )

from wallpaper_calc.cli import _format_global_result
from wallpaper_calc.estimator import estimate_all
from wallpaper_calc.svg_parser import parse_svg
from wallpaper_calc.visualize import generate_svg

app = Flask(__name__)


# ---------------------------------------------------------------------------
# HTML template (served as a plain HTML string — no Jinja2 processing)
# ---------------------------------------------------------------------------

_HTML = """\
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Wallpaper Calculator</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: system-ui, sans-serif; background: #f5f5f5; color: #222; }
    header {
      background: #2a5298; color: #fff; padding: 12px 20px;
      display: flex; align-items: center; gap: 10px;
    }
    header h1 { font-size: 1.2rem; font-weight: 600; }
    .layout { display: flex; height: calc(100vh - 48px); overflow: hidden; }

    /* Left panel */
    .sidebar {
      width: 320px; min-width: 280px; max-width: 380px;
      background: #fff; border-right: 1px solid #ddd;
      overflow-y: auto; padding: 16px;
      display: flex; flex-direction: column; gap: 14px;
    }
    fieldset { border: 1px solid #e0e0e0; border-radius: 6px; padding: 10px 12px; }
    legend {
      font-size: 0.78rem; font-weight: 600; color: #555;
      text-transform: uppercase; letter-spacing: .05em;
      padding: 0 4px;
    }
    label { display: block; font-size: 0.82rem; color: #444; margin-bottom: 2px; }
    input[type=text], input[type=number], select, textarea {
      width: 100%; padding: 5px 8px; font-size: 0.85rem;
      border: 1px solid #ccc; border-radius: 4px; margin-bottom: 8px;
    }
    textarea { resize: vertical; font-family: monospace; }
    textarea:not(:focus)::placeholder,
    input:not(:focus)::placeholder { color: transparent; }
    .cb-row { display: flex; align-items: center; gap: 6px; margin-bottom: 8px; }
    .cb-row input { width: auto; margin: 0; }
    .cb-row label { margin: 0; font-size: 0.85rem; }
    #file-name { font-size: 0.78rem; color: #666; margin-top: -6px; margin-bottom: 8px; }
    #submit-btn {
      width: 100%; padding: 10px; background: #2a5298; color: #fff;
      border: none; border-radius: 6px; font-size: 0.95rem; font-weight: 600;
      cursor: pointer;
    }
    #submit-btn:hover { background: #1e3c72; }
    #submit-btn:disabled { background: #aaa; cursor: default; }

    /* Right panel */
    .output-panel {
      flex: 1; overflow-y: auto; padding: 16px;
      display: flex; flex-direction: column; gap: 16px;
    }
    #error-box {
      background: #fdecea; border: 1px solid #f44336; border-radius: 6px;
      padding: 10px 14px; color: #c62828; font-size: 0.88rem;
      white-space: pre-wrap; display: none;
    }
    #spinner { font-size: 0.9rem; color: #555; display: none; }
    #text-output {
      background: #fff; border: 1px solid #ddd; border-radius: 6px;
      padding: 12px; display: none;
    }
    #text-output pre {
      font-family: 'Menlo', 'Consolas', monospace; font-size: 0.78rem;
      white-space: pre; overflow-x: auto; line-height: 1.5;
    }
    #svg-section {
      background: #fff; border: 1px solid #ddd; border-radius: 6px;
      padding: 12px; display: none;
    }
    #svg-section h3 { font-size: 0.9rem; margin-bottom: 8px; color: #333; }
    #svg-container svg { max-width: 100%; height: auto; border: 1px solid #eee; }
    #download-btn {
      display: none; margin-top: 8px; padding: 7px 14px;
      background: #388e3c; color: #fff; border: none; border-radius: 4px;
      font-size: 0.85rem; cursor: pointer; text-decoration: none;
    }
    #download-btn:hover { background: #2e7d32; }
  </style>
</head>
<body>
<header>
  <h1>Wallpaper Calculator</h1>
</header>

<div class="layout">
  <!-- Left: Parameters form -->
  <aside class="sidebar">
    <form id="calc-form" enctype="multipart/form-data">

      <fieldset>
        <legend>Input SVG</legend>
        <label for="svg_file">Wall geometry SVG</label>
        <input type="file" id="svg_file" name="svg_file" accept=".svg" required>
        <div id="file-name">No file selected</div>
      </fieldset>

      <fieldset>
        <legend>Roll</legend>
        <label for="roll_width">Roll width (inches) *</label>
        <input type="number" id="roll_width" name="roll_width" step="any"
               placeholder="e.g. 17.7165" required>
        <label for="roll_length">Roll length (inches, optional)</label>
        <input type="number" id="roll_length" name="roll_length" step="any"
               placeholder="e.g. 160">
      </fieldset>

      <fieldset>
        <legend>Pattern</legend>
        <label for="pattern_repeat">Pattern repeat (inches; 0 = none)</label>
        <input type="number" id="pattern_repeat" name="pattern_repeat"
               value="0" step="any">
        <label for="scale">SVG units per inch</label>
        <input type="number" id="scale" name="scale" value="25.4" step="any">
      </fieldset>

      <fieldset>
        <legend>Offcut &amp; strips</legend>
        <label for="min_offcut">Min offcut to reuse (inches)</label>
        <input type="number" id="min_offcut" name="min_offcut" value="2" step="any">
        <label for="min_strip_width">Min strip width (fraction of roll width)</label>
        <input type="number" id="min_strip_width" name="min_strip_width"
               value="0.1" step="any">
        <label for="corner_wrap">Corner wrap allowance (inches)</label>
        <input type="number" id="corner_wrap" name="corner_wrap" value="1" step="any">
        <div class="cb-row">
          <input type="checkbox" id="optimize_offcuts" name="optimize_offcuts" value="true">
          <label for="optimize_offcuts">Optimize offcut reuse</label>
        </div>
        <div class="cb-row">
          <input type="checkbox" id="allow_seams" name="allow_seams" value="true">
          <label for="allow_seams">Allow horizontal seams</label>
        </div>
      </fieldset>

      <fieldset>
        <legend>Output</legend>
        <label for="units">Display units</label>
        <select id="units" name="units">
          <option value="in" selected>Inches (in)</option>
          <option value="ft">Feet (ft)</option>
          <option value="cm">Centimetres (cm)</option>
        </select>
        <div class="cb-row">
          <input type="checkbox" id="verbose" name="verbose" value="true">
          <label for="verbose">Verbose (per-strip table)</label>
        </div>
        <div class="cb-row">
          <input type="checkbox" id="show_pattern_lines" name="show_pattern_lines"
                 value="true">
          <label for="show_pattern_lines">Show pattern lines in SVG</label>
        </div>
      </fieldset>

      <fieldset>
        <legend>Filters (optional)</legend>
        <label for="labels">Label overrides (one ID:Name per line)</label>
        <textarea id="labels" name="labels" rows="3"
                  placeholder="wall-left:Living Room Left"></textarea>
        <label for="section_ids">Only these section IDs (one per line)</label>
        <textarea id="section_ids" name="section_ids" rows="3"
                  placeholder="wall-left&#10;wall-right"></textarea>
      </fieldset>

      <button type="submit" id="submit-btn">Estimate</button>
    </form>
  </aside>

  <!-- Right: Output -->
  <main class="output-panel">
    <div id="spinner">&#9203; Running estimation&hellip;</div>
    <div id="error-box"></div>
    <div id="text-output">
      <pre id="report-text"></pre>
    </div>
    <div id="svg-section">
      <h3>Strip layout</h3>
      <div id="svg-container"></div>
      <a id="download-btn" download="wallpaper-layout.svg">Download SVG</a>
    </div>
  </main>
</div>

<script>
  const form        = document.getElementById('calc-form');
  const fileInput   = document.getElementById('svg_file');
  const fileName    = document.getElementById('file-name');
  const submitBtn   = document.getElementById('submit-btn');
  const spinner     = document.getElementById('spinner');
  const errorBox    = document.getElementById('error-box');
  const textOutput  = document.getElementById('text-output');
  const reportText  = document.getElementById('report-text');
  const svgSection  = document.getElementById('svg-section');
  const svgContainer= document.getElementById('svg-container');
  const downloadBtn = document.getElementById('download-btn');

  fileInput.addEventListener('change', () => {
    fileName.textContent = fileInput.files[0]
      ? fileInput.files[0].name
      : 'No file selected';
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    errorBox.style.display  = 'none';
    textOutput.style.display = 'none';
    svgSection.style.display = 'none';
    downloadBtn.style.display = 'none';
    spinner.style.display    = 'block';
    submitBtn.disabled       = true;

    const fd = new FormData(form);
    // Checkboxes that are unchecked are absent from FormData; add explicit "false"
    ['optimize_offcuts', 'allow_seams', 'verbose', 'show_pattern_lines'].forEach(n => {
      if (!fd.has(n)) fd.set(n, 'false');
    });

    try {
      const resp = await fetch('/estimate', { method: 'POST', body: fd });
      const data = await resp.json();
      spinner.style.display = 'none';
      submitBtn.disabled    = false;

      if (data.error) {
        errorBox.textContent  = 'Error: ' + data.error;
        errorBox.style.display = 'block';
        return;
      }
      if (data.text) {
        reportText.textContent   = data.text;
        textOutput.style.display = 'block';
      }
      if (data.svg) {
        svgContainer.innerHTML   = data.svg;
        svgSection.style.display = 'block';
        const blob = new Blob([data.svg], { type: 'image/svg+xml' });
        downloadBtn.href          = URL.createObjectURL(blob);
        downloadBtn.style.display = 'inline-block';
      }
    } catch (err) {
      spinner.style.display  = 'none';
      submitBtn.disabled     = false;
      errorBox.textContent   = 'Network error: ' + err.message;
      errorBox.style.display = 'block';
    }
  });
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@app.route("/")
def index() -> Response:
    return Response(_HTML, mimetype="text/html")


@app.route("/estimate", methods=["POST"])
def estimate():
    svg_file = request.files.get("svg_file")
    if not svg_file or not svg_file.filename:
        return jsonify({"error": "No SVG file uploaded.", "text": "", "svg": None}), 400

    # --- Parse form parameters ---
    def _float(name: str, default: float) -> float:
        val = request.form.get(name, "").strip()
        return float(val) if val else default

    def _optional_float(name: str) -> Optional[float]:
        val = request.form.get(name, "").strip()
        return float(val) if val else None

    def _bool(name: str) -> bool:
        return request.form.get(name, "false").lower() == "true"

    roll_width = _float("roll_width", 0.0)
    if roll_width <= 0:
        return jsonify({"error": "Roll width is required.", "text": "", "svg": None}), 400

    pattern_repeat   = _float("pattern_repeat", 0.0)
    scale            = _float("scale", 25.4)
    roll_length      = _optional_float("roll_length")
    min_offcut       = _float("min_offcut", 2.0)
    min_strip_width  = _float("min_strip_width", 0.1)
    corner_wrap      = _float("corner_wrap", 1.0)
    optimize_offcuts = _bool("optimize_offcuts")
    allow_seams      = _bool("allow_seams")
    units            = request.form.get("units", "in")
    verbose          = _bool("verbose")
    show_pattern_lines = _bool("show_pattern_lines")

    # Labels: one ID:Name per line
    label_map: dict[str, str] = {}
    for raw in request.form.get("labels", "").splitlines():
        line = raw.strip()
        if ":" in line:
            idx = line.index(":")
            label_map[line[:idx].strip()] = line[idx + 1:].strip()

    # Section ID filter: one ID per line
    section_ids = [s.strip() for s in request.form.get("section_ids", "").splitlines()
                   if s.strip()]

    svg_in_path: Optional[str] = None
    svg_out_path: Optional[str] = None

    try:
        # Save uploaded SVG to a temp file
        with tempfile.NamedTemporaryFile(suffix=".svg", delete=False) as tmp_in:
            svg_in_path = tmp_in.name
            svg_file.save(tmp_in)

        # Parse SVG
        sections, pattern_origin, corner_lines = parse_svg(
            svg_in_path, scale=scale, label_map=label_map
        )

        if section_ids:
            sections = [s for s in sections if s.id in section_ids]
            if not sections:
                return jsonify({
                    "error": f"No sections matched the specified IDs: {section_ids}",
                    "text": "",
                    "svg": None,
                }), 400

        # Estimate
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

        # Text report (reuse CLI formatter)
        text = _format_global_result(
            global_result=global_result,
            corner_lines=corner_lines,
            svg_path=svg_file.filename,
            roll_width=roll_width,
            roll_length=roll_length,
            pattern_repeat=pattern_repeat,
            scale=scale,
            units=units,
            verbose=verbose,
            corner_wrap=corner_wrap,
            show_ft=(units == "in"),
        )

        # SVG output
        with tempfile.NamedTemporaryFile(suffix=".svg", delete=False) as tmp_out:
            svg_out_path = tmp_out.name

        generate_svg(
            results=global_result,
            pattern_origin=pattern_origin,
            corner_lines=corner_lines,
            output_path=svg_out_path,
            pattern_repeat=pattern_repeat,
            show_pattern_lines=show_pattern_lines,
        )

        with open(svg_out_path, "r", encoding="utf-8") as f:
            svg_content = f.read()

        return jsonify({"text": text, "svg": svg_content, "error": None})

    except Exception as exc:
        return jsonify({"error": str(exc), "text": "", "svg": None}), 500

    finally:
        if svg_in_path and os.path.exists(svg_in_path):
            os.unlink(svg_in_path)
        if svg_out_path and os.path.exists(svg_out_path):
            os.unlink(svg_out_path)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="wallpaper-calc web GUI")
    parser.add_argument("--host", default="127.0.0.1",
                        help="Host to bind to (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5000,
                        help="Port to listen on (default: 5000)")
    parser.add_argument("--debug", action="store_true",
                        help="Enable Flask debug mode")
    args = parser.parse_args()

    print(f"Wallpaper Calculator GUI — open http://{args.host}:{args.port} in your browser")
    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()
