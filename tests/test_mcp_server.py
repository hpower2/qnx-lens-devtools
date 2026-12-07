"""Tests for the QNX-Lens MCP JSON-RPC 2.0 server."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from qnx_lens.fixtures import generate_demo_suite
from qnx_lens.mcp_server import QnxLensMcpServer


class TestMcpServer(unittest.TestCase):
    def setUp(self) -> None:
        self.server = QnxLensMcpServer()
        self.tmp = tempfile.TemporaryDirectory()
        self.suite = generate_demo_suite(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_initialize_ping_and_tools_list(self) -> None:
        init_resp = self.server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertIsNotNone(init_resp)
        assert init_resp is not None
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "qnx-lens-mcp")

        # Notification returns None
        notif = self.server.handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertIsNone(notif)

        tools_resp = self.server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert tools_resp is not None
        names = {t["name"] for t in tools_resp["result"]["tools"]}
        self.assertEqual(
            names,
            {
                "qnx_analyze_bundle",
                "qnx_detect_priority_inversions",
                "qnx_inspect_ipc_latency",
                "qnx_diff_bundles",
                "qnx_query_slog2",
                "qnx_generate_report",
            },
        )

    def test_all_six_mcp_tools(self) -> None:
        before = str(self.suite["before"])
        after = str(self.suite["after"])

        def call(tool_name: str, arguments: dict) -> dict:
            resp = self.server.handle_request({
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            })
            assert resp is not None
            self.assertNotIn("error", resp)
            return json.loads(resp["result"]["content"][0]["text"])

        r_an = call("qnx_analyze_bundle", {"bundle_dir": before})
        self.assertEqual(r_an["status"], "FAIL")

        r_inv = call("qnx_detect_priority_inversions", {"bundle_dir": before})
        self.assertGreaterEqual(r_inv["count"], 3)

        r_ipc = call("qnx_inspect_ipc_latency", {"bundle_dir": before})
        self.assertEqual(len(r_ipc["ipc_bottlenecks"]), 1)

        r_diff = call("qnx_diff_bundles", {"baseline_dir": before, "candidate_dir": after})
        self.assertEqual(r_diff["verdict"], "IMPROVED")

        r_slog = call("qnx_query_slog2", {"bundle_dir": before, "severity": "ERROR"})
        self.assertGreaterEqual(r_slog["count"], 2)

        html_path = str(Path(self.tmp.name) / "mcp_report.html")
        r_rep = call("qnx_generate_report", {"bundle_dir": after, "output_html": html_path})
        self.assertTrue(Path(r_rep["output_html"]).exists())
        self.assertEqual(r_rep["status"], "PASS")

    def test_unknown_method_and_tool_errors(self) -> None:
        resp = self.server.handle_request({"jsonrpc": "2.0", "id": 99, "method": "does/not/exist"})
        assert resp is not None
        self.assertEqual(resp["error"]["code"], -32601)

        resp2 = self.server.handle_request({
            "jsonrpc": "2.0",
            "id": 100,
            "method": "tools/call",
            "params": {"name": "bad_tool", "arguments": {}},
        })
        assert resp2 is not None
        self.assertEqual(resp2["error"]["code"], -32000)


if __name__ == "__main__":
    unittest.main()
