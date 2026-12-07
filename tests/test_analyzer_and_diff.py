"""Tests for QNX 8.0 real-time analyzer, priority inversion detector, deadlock detector, and diff engine."""

from __future__ import annotations

import tempfile
import unittest

from qnx_lens.analyzers import analyze_bundle, analyze_data
from qnx_lens.diff import diff_reports
from qnx_lens.fixtures import generate_adas_fixed_bundle, generate_adas_inversion_bundle
from qnx_lens.models import PidinThread


class TestRealtimeAnalyzerAndDiff(unittest.TestCase):
    def test_detects_priority_inversion_ipc_and_isr_in_buggy_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = generate_adas_inversion_bundle(tmp)
            rep = analyze_bundle(bundle)

            self.assertEqual(rep.target_os, "QNX 8.0.0")
            self.assertEqual(rep.target_arch, "x86_64")
            self.assertEqual(rep.status, "FAIL")
            self.assertLess(rep.health_score, 60)

            # Priority inversion detected accurately
            self.assertGreaterEqual(len(rep.priority_inversions), 3)
            inv = rep.priority_inversions[0]
            self.assertIn("brake_ctrl", inv.high_thread)
            self.assertIn("can_logger", inv.low_holder_thread)
            self.assertIn("infotainment_ui", inv.medium_preemptor_thread)
            self.assertGreaterEqual(inv.duration_us, 2000.0)
            self.assertEqual(inv.severity, "CRITICAL")

            # IPC bottleneck detected (340us > 200us)
            self.assertEqual(len(rep.ipc_bottlenecks), 1)
            self.assertTrue(rep.ipc_bottlenecks[0].exceeds_budget)
            self.assertAlmostEqual(rep.ipc_bottlenecks[0].max_us, 340.0, places=1)

            # ISR overrun detected (IRQ 11 = 85us > 50us)
            self.assertEqual(len(rep.isr_stats), 1)
            self.assertEqual(rep.isr_stats[0].irq, 11)
            self.assertTrue(rep.isr_stats[0].exceeds_budget)

            # pidin blocked chains & correlated slog2 errors
            self.assertGreaterEqual(len(rep.blocked_chains), 1)
            self.assertGreaterEqual(rep.slog2_summary.get("ERROR", 0), 2)

    def test_pip_fixed_bundle_passes_all_slas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = generate_adas_fixed_bundle(tmp)
            rep = analyze_bundle(bundle)

            self.assertEqual(rep.status, "PASS")
            self.assertGreaterEqual(rep.health_score, 95)
            self.assertEqual(len(rep.priority_inversions), 0)
            self.assertFalse(any(b.exceeds_budget for b in rep.ipc_bottlenecks))
            self.assertFalse(any(i.exceeds_budget for i in rep.isr_stats))

    def test_diff_reports_detects_improvement_and_regression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            before = analyze_bundle(generate_adas_inversion_bundle(f"{tmp}/before"))
            after = analyze_bundle(generate_adas_fixed_bundle(f"{tmp}/after"))

            improved = diff_reports(before, after)
            self.assertEqual(improved["verdict"], "IMPROVED")
            self.assertGreater(improved["health_score"]["delta"], 50)
            self.assertEqual(improved["priority_inversions"]["candidate_count"], 0)

            regressed = diff_reports(after, before)
            self.assertEqual(regressed["verdict"], "REGRESSION")
            self.assertLess(regressed["health_score"]["delta"], 0)

    def test_pidin_deadlock_cycle_detection(self) -> None:
        threads = [
            PidinThread(pid=100, tid=1, name="proc_a", priority=40, policy="FIFO", state="MUTEX", blocked_on="200-01"),
            PidinThread(pid=200, tid=1, name="proc_b", priority=40, policy="FIFO", state="MUTEX", blocked_on="100-01"),
        ]
        rep = analyze_data(
            bundle_path="memory://deadlock",
            metadata={"TRACE_SYSNAME": "QNX", "TRACE_RELEASE": "8.0.0"},
            events=[],
            slog2_entries=[],
            pidin_threads=threads,
        )
        self.assertTrue(any(c.is_cycle for c in rep.blocked_chains))
        self.assertTrue(any("DEADLOCK" in r for r in rep.recommendations))
        self.assertNotEqual(rep.status, "PASS")


if __name__ == "__main__":
    unittest.main()
