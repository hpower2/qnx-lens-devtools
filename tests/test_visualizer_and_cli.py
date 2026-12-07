"""Tests for the interactive HTML5 dashboard visualizer and QNX-Lens CLI."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from qnx_lens.analyzers import analyze_bundle
from qnx_lens.cli import main as cli_main
from qnx_lens.diff import diff_reports
from qnx_lens.fixtures import generate_adas_fixed_bundle, generate_adas_inversion_bundle
from qnx_lens.visualizer import render_html_report


class TestVisualizerAndCli(unittest.TestCase):
    def test_html_report_renders_standalone_dashboard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            before = analyze_bundle(generate_adas_inversion_bundle(f"{tmp}/before"))
            after = analyze_bundle(generate_adas_fixed_bundle(f"{tmp}/after"))
            diff_data = diff_reports(before, after)

            html_doc = render_html_report(after, diff_data=diff_data)
            self.assertIn("<!DOCTYPE html>", html_doc)
            self.assertIn("QNX-Lens", html_doc)
            self.assertIn("brake_ctrl", html_doc)
            self.assertIn("Before vs. After Regression Comparison", html_doc)
            self.assertIn("canvas id=\"timeline\"", html_doc)

    def test_cli_demo_and_analyze_and_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "demo"
            rc = cli_main(["demo", "--out", str(out_dir)])
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / "report_before_inversion.html").exists())
            self.assertTrue((out_dir / "report_after_pip_fix.html").exists())

            json_out = Path(tmp) / "audit.json"
            html_out = Path(tmp) / "audit.html"
            # Buggy bundle fails CI gate --fail-under 80
            rc_fail = cli_main([
                "analyze",
                str(out_dir / "before_inversion"),
                "--json",
                str(json_out),
                "--html",
                str(html_out),
                "--fail-under",
                "80",
            ])
            self.assertEqual(rc_fail, 2)
            self.assertTrue(json_out.exists())
            parsed = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(parsed["status"], "FAIL")

            # Fixed bundle passes CI gate --fail-under 90
            rc_pass = cli_main([
                "analyze",
                str(out_dir / "after_pip_fix"),
                "--fail-under",
                "90",
            ])
            self.assertEqual(rc_pass, 0)

            # Diff regression gate fails when candidate is worse than baseline
            rc_reg = cli_main([
                "diff",
                str(out_dir / "after_pip_fix"),
                str(out_dir / "before_inversion"),
                "--fail-on-regression",
            ])
            self.assertEqual(rc_reg, 2)


if __name__ == "__main__":
    unittest.main()
