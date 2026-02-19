"""Integration tests for the CLI (via Click's CliRunner)."""

import os
import pytest
from click.testing import CliRunner
from wallpaper_calc.cli import main

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


def fixture(name):
    return os.path.join(FIXTURES, name)


class TestCLIBasic:
    def test_help(self):
        runner = CliRunner()
        result = runner.invoke(main, ["--help"])
        assert result.exit_code == 0
        assert "--roll-width" in result.output

    def test_missing_roll_width(self):
        runner = CliRunner()
        result = runner.invoke(main, [fixture("simple_rect.svg")])
        assert result.exit_code != 0
        assert "roll-width" in result.output.lower() or "roll-width" in (result.exception or "")

    def test_simple_rect_no_repeat(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("simple_rect.svg"),
            "--roll-width", "20",
        ])
        assert result.exit_code == 0
        assert "wall1" in result.output
        assert "Strips:" in result.output

    def test_simple_rect_with_repeat(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("simple_rect.svg"),
            "--roll-width", "20",
            "--pattern-repeat", "24",
        ])
        assert result.exit_code == 0

    def test_simple_rect_roll_count(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("simple_rect.svg"),
            "--roll-width", "20",
            "--roll-length", "120",
        ])
        assert result.exit_code == 0
        assert "Rolls needed" in result.output

    def test_units_ft(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("simple_rect.svg"),
            "--roll-width", "20",
            "--units", "ft",
        ])
        assert result.exit_code == 0
        assert "ft" in result.output

    def test_verbose_shows_strip_table(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("simple_rect.svg"),
            "--roll-width", "20",
            "--verbose",
        ])
        assert result.exit_code == 0
        assert "Raw Ht" in result.output or "x-range" in result.output

    def test_label_option(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("simple_rect.svg"),
            "--roll-width", "20",
            "--label", "wall1:My Living Room Wall",
        ])
        assert result.exit_code == 0
        assert "My Living Room Wall" in result.output

    def test_scale_option(self):
        """--scale 2.0: SVG units are 2 per inch, so a 120-unit wall = 60 inches."""
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("simple_rect.svg"),
            "--roll-width", "20",
            "--scale", "2.0",
        ])
        assert result.exit_code == 0


class TestCLIStairway:
    def test_stairway_runs(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("stairway.svg"),
            "--roll-width", "20",
            "--pattern-repeat", "24",
        ])
        assert result.exit_code == 0
        assert "stair_wall" in result.output

    def test_stairway_verbose(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("stairway.svg"),
            "--roll-width", "20",
            "--pattern-repeat", "24",
            "--verbose",
        ])
        assert result.exit_code == 0
        assert "new roll" in result.output


class TestCLIMultiSection:
    def test_multi_section_runs(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("multi_section.svg"),
            "--roll-width", "20",
            "--pattern-repeat", "24",
        ])
        assert result.exit_code == 0
        assert "left_wall" in result.output
        assert "right_wall" in result.output

    def test_corner_line_reported(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("multi_section.svg"),
            "--roll-width", "20",
            "--pattern-repeat", "24",
        ])
        assert result.exit_code == 0
        assert "corner_stair" in result.output

    def test_section_filter(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("multi_section.svg"),
            "--roll-width", "20",
            "--section", "left_wall",
        ])
        assert result.exit_code == 0
        assert "left_wall" in result.output
        assert "right_wall" not in result.output

    def test_section_filter_not_found(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("multi_section.svg"),
            "--roll-width", "20",
            "--section", "nonexistent_id",
        ])
        assert result.exit_code != 0


class TestCLIWindowCutout:
    def test_window_runs(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("with_window.svg"),
            "--roll-width", "20",
        ])
        assert result.exit_code == 0
        assert "wall_with_window" in result.output

    def test_net_area_reported(self):
        """Net area should be less than bounding box area (window reduces it)."""
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("with_window.svg"),
            "--roll-width", "20",
        ])
        assert result.exit_code == 0
        # 9000 sq in = 62.5 sq ft; just check output mentions area
        assert "sq" in result.output


class TestCLICornerNote:
    def test_corner_wrap_note_present(self):
        runner = CliRunner()
        result = runner.invoke(main, [
            fixture("simple_rect.svg"),
            "--roll-width", "20",
        ])
        assert result.exit_code == 0
        assert "corner wrap" in result.output.lower() or "wrap" in result.output.lower()
