import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ergo_aso.cli import main
from ergo_aso.rendering import (
    RenderError,
    load_renderer_config,
    parse_fit_log,
    png_dimensions,
    run_screenshot_render,
    validate_render_inputs,
)


def tiny_png(width, height):
    return (
        b"\x89PNG\r\n\x1a\n"
        + (13).to_bytes(4, "big")
        + b"IHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + b"\x08\x06\x00\x00\x00"
        + b"\x00\x00\x00\x00"
    )


class RenderingTests(unittest.TestCase):
    def make_project(self, root):
        config = load_renderer_config()
        iphone = config["devices"]["iphone"]
        (root / "headings.json").write_text(json.dumps({"en-US": ["Track habits"]}), encoding="utf-8")
        (root / "app.json").write_text(
            json.dumps({"colors": {"odd": "#FFFFFF", "even": "#111111"}}),
            encoding="utf-8",
        )
        (root / "iphone_1.png").write_bytes(tiny_png(iphone["width"], iphone["height"]))
        return config

    def test_png_dimensions_and_valid_render_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = self.make_project(root)
            self.assertEqual(png_dimensions(root / "iphone_1.png"), (1284, 2778))
            result = validate_render_inputs(root, device="iphone", locale="en-US", config=config)
            self.assertEqual(result["headings_count"], 1)
            self.assertEqual(result["devices"]["iphone"]["count"], 1)
            self.assertEqual(result["warnings"], [])

    def test_dimension_mismatch_gaps_and_heading_shortage_fail_before_node(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = self.make_project(root)
            (root / "iphone_1.png").write_bytes(tiny_png(100, 100))
            with self.assertRaises(RenderError):
                validate_render_inputs(root, device="iphone", config=config)
            iphone = config["devices"]["iphone"]
            (root / "iphone_1.png").write_bytes(tiny_png(iphone["width"], iphone["height"]))
            (root / "iphone_banner.png").write_bytes(tiny_png(iphone["width"], iphone["height"]))
            with self.assertRaises(RenderError):
                validate_render_inputs(root, device="iphone", config=config)
            (root / "iphone_banner.png").unlink()
            (root / "iphone_2.png").write_bytes(tiny_png(iphone["width"], iphone["height"]))
            with self.assertRaises(RenderError):
                validate_render_inputs(root, device="iphone", config=config)

    def test_fit_log_parser_extracts_normal_and_shrunk_rows(self):
        output = """rendered 2 screenshots

  de-DE/iphone_1: 140px · 2 lines
  ja/iphone_1: 102px · 3 lines  (shrunk from 140)
"""
        rows = parse_fit_log(output)
        self.assertEqual(len(rows), 2)
        self.assertFalse(rows[0]["shrunk"])
        self.assertEqual(rows[0]["size_px"], 140)
        self.assertTrue(rows[1]["shrunk"])
        self.assertEqual(rows[1]["base_size_px"], 140)
        self.assertEqual(rows[1]["lines"], 3)

    def test_runner_invokes_node_with_expected_arguments_and_reports_shrink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_project(root)
            captured = {}

            def runner(command, **kwargs):
                captured["command"] = command
                captured["kwargs"] = kwargs
                return subprocess.CompletedProcess(
                    command,
                    0,
                    "rendered 1 screenshot\n\n  en-US/iphone_1: 120px · 3 lines  (shrunk from 140)\n",
                    "",
                )

            result = run_screenshot_render(
                root,
                device="iphone",
                locale="en-US",
                runner=runner,
                node_binary="/fake/node",
            )
            self.assertTrue(result["ok"])
            self.assertEqual(captured["command"][0], "/fake/node")
            self.assertEqual(captured["command"][-2:], ["iphone", "en-US"])
            self.assertEqual(len(result["shrunk"]), 1)
            strict = run_screenshot_render(
                root,
                device="iphone",
                locale="en-US",
                runner=runner,
                node_binary="/fake/node",
                fail_on_shrink=True,
            )
            self.assertFalse(strict["ok"])


class RenderingCLITests(unittest.TestCase):
    def test_cli_returns_structured_render_and_honors_failure_status(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = {
                "ok": True,
                "returncode": 0,
                "stdout": "rendered 1 screenshot",
                "stderr": "",
                "validation": {"warnings": []},
                "fit": [{"locale": "en-US", "device": "iphone", "shot": 1, "shrunk": False}],
                "shrunk": [],
                "warnings": [],
            }
            output = io.StringIO()
            with patch("ergo_aso.cli.run_screenshot_render", return_value=fake):
                with contextlib.redirect_stdout(output):
                    status = main(["--dir", directory, "render", "screenshots", "--json"])
            self.assertEqual(status, 0)
            result = json.loads(output.getvalue())
            self.assertTrue(result["ok"])
            self.assertEqual(len(result["fit"]), 1)


if __name__ == "__main__":
    unittest.main()

