"""Unit tests for QNX SDP 8.0 parsers (traceprinter, .kev, slog2info, pidin)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from qnx_lens.fixtures import generate_adas_inversion_bundle
from qnx_lens.parsers import (
    inspect_kev_header,
    parse_pidin,
    parse_slog2,
    parse_traceprinter,
)


class TestQnxParsers(unittest.TestCase):
    def test_kev_header_inspection_valid_qnx8(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = generate_adas_inversion_bundle(tmp)
            info = inspect_kev_header(bundle / "trace.kev")
            self.assertTrue(info.valid_qnx_kev)
            self.assertEqual(info.sysname, "QNX")
            self.assertEqual(info.release, "8.0.0")
            self.assertEqual(info.machine, "x86_64")
            self.assertEqual(info.cycles_per_sec, 1_000_000_000)
            self.assertEqual(info.num_cpus, 2)

    def test_kev_header_missing_file(self) -> None:
        info = inspect_kev_header("/tmp/nonexistent_qnx_trace_99999.kev")
        self.assertFalse(info.valid_qnx_kev)

    def test_traceprinter_hex_cycles_and_backfill(self) -> None:
        sample = """
        TRACE_SYSNAME=QNX
        TRACE_RELEASE=8.0.0
        TRACE_CYCLES_PER_SEC=1000000000
        t:0x00000000 CPU:00 THREAD:THREADY pid=100 tid=1 priority=63
        t:0x00002710 CPU:00 THREAD:THRUNNING pid=100 tid=1 priority=63
        t:0x00004e20 CPU:00 PROCESS:PROCCREATE_NAME pid=100 name=brake_ctrl
        """
        meta, events = parse_traceprinter(sample)
        self.assertEqual(meta["TRACE_SYSNAME"], "QNX")
        self.assertEqual(len(events), 3)
        # 0x2710 = 10000 cycles @ 1 GHz = 10.0 us
        self.assertAlmostEqual(events[1].timestamp_us, 10.0, places=2)
        self.assertEqual(events[0].process_name, "brake_ctrl")

    def test_traceprinter_jsonl_fallback(self) -> None:
        sample = (
            '{"timestamp_us": 10.0, "cpu": 0, "event_class": "THREAD", '
            '"event_name": "THRUNNING", "pid": 42, "tid": 1, "priority": 50, "process_name": "sensor"}\n'
        )
        _meta, events = parse_traceprinter(sample)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].process_name, "sensor")
        self.assertEqual(events[0].priority, 50)

    def test_slog2_parser_numeric_and_text_severities(self) -> None:
        sample = """
        Jan 01 00:00:00.001000  rt_workload.409610  100  INFO     Started ADAS
        Jan 01 00:00:00.003500  rt_workload.409610  102  2        Deadline miss!
        """
        entries = parse_slog2(sample)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].severity, "INFO")
        self.assertEqual(entries[0].pid, 409610)
        self.assertEqual(entries[1].severity, "ERROR")
        self.assertAlmostEqual(entries[1].timestamp_us or 0.0, 2500.0, places=1)

    def test_pidin_parser_policies_and_blocked(self) -> None:
        sample = """
             pid tid name               prio STATE       Blocked
          409610   1 brake_ctrl          63f MUTEX       409616-01 #0x804a100
          409614   1 infotainment_ui     25r RUNNING
          409616   1 can_logger          10s READY
        """
        threads = parse_pidin(sample)
        self.assertEqual(len(threads), 3)
        self.assertEqual(threads[0].policy, "FIFO")
        self.assertEqual(threads[0].state, "MUTEX")
        self.assertIn("409616-01", threads[0].blocked_on)
        self.assertEqual(threads[2].policy, "SPORADIC")


if __name__ == "__main__":
    unittest.main()
