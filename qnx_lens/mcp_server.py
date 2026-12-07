"""Zero-dependency Model Context Protocol (MCP) JSON-RPC 2.0 stdio server for QNX 8.0 diagnostics."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from qnx_lens import __version__
from qnx_lens.analyzers import analyze_bundle
from qnx_lens.diff import diff_reports
from qnx_lens.logging_util import log
from qnx_lens.models import SlaThresholds
from qnx_lens.parsers import parse_slog2_file
from qnx_lens.visualizer import write_html_report

MCP_PROTOCOL_VERSION = "2024-11-05"

TOOLS_SPEC: List[Dict[str, Any]] = [
    {
        "name": "qnx_analyze_bundle",
        "description": "Run a full QNX SDP 8.0 real-time audit on a diagnostic bundle directory (traceprinter, .kev, slog2, pidin) and return health score, latency percentiles, inversions, IPC/ISR findings, and C fix recommendations.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "bundle_dir": {"type": "string", "description": "Path to QNX 8.0 diagnostic bundle directory"},
                "max_dispatch_us": {"type": "number", "description": "Max allowed thread dispatch latency in microseconds (default 150)"},
                "max_isr_us": {"type": "number", "description": "Max allowed ISR duration in microseconds (default 50)"},
                "max_ipc_reply_us": {"type": "number", "description": "Max allowed MsgSend/MsgReply IPC latency in microseconds (default 200)"},
            },
            "required": ["bundle_dir"],
        },
    },
    {
        "name": "qnx_detect_priority_inversions",
        "description": "Detect unbounded priority inversions in a QNX 8.0 trace bundle, returning exact microsecond windows, involved high/low/medium threads, sync objects, and QNX PTHREAD_PRIO_INHERIT fixes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "bundle_dir": {"type": "string", "description": "Path to QNX 8.0 diagnostic bundle directory"},
            },
            "required": ["bundle_dir"],
        },
    },
    {
        "name": "qnx_inspect_ipc_latency",
        "description": "Inspect QNX microkernel MsgSend/MsgReceive/MsgReply IPC round-trip latency and pidin blocked-on dependency chains / deadlock cycles.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "bundle_dir": {"type": "string", "description": "Path to QNX 8.0 diagnostic bundle directory"},
            },
            "required": ["bundle_dir"],
        },
    },
    {
        "name": "qnx_diff_bundles",
        "description": "Compare baseline vs candidate QNX 8.0 diagnostic bundles to detect real-time scheduling regressions or verify priority-inheritance fixes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "baseline_dir": {"type": "string", "description": "Path to baseline QNX 8.0 bundle"},
                "candidate_dir": {"type": "string", "description": "Path to candidate QNX 8.0 bundle"},
            },
            "required": ["baseline_dir", "candidate_dir"],
        },
    },
    {
        "name": "qnx_query_slog2",
        "description": "Query and filter QNX slog2info logs in a bundle by minimum severity or buffer name.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "bundle_dir": {"type": "string", "description": "Path to QNX 8.0 diagnostic bundle directory"},
                "severity": {"type": "string", "description": "Optional severity filter (CRITICAL, ERROR, WARNING, INFO)"},
                "buffer": {"type": "string", "description": "Optional slog2 buffer name substring filter"},
            },
            "required": ["bundle_dir"],
        },
    },
    {
        "name": "qnx_generate_report",
        "description": "Generate a standalone interactive dark-mode HTML5 QNX 8.0 trace visualizer dashboard and return its path and summary.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "bundle_dir": {"type": "string", "description": "Path to QNX 8.0 diagnostic bundle directory"},
                "output_html": {"type": "string", "description": "Output file path for the generated HTML5 dashboard"},
            },
            "required": ["bundle_dir", "output_html"],
        },
    },
]


class QnxLensMcpServer:
    """Handles MCP JSON-RPC 2.0 requests for QNX 8.0 diagnostics."""

    def handle_request(self, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        # Notifications have no id and expect no response
        if req_id is None and method.startswith("notifications/"):
            return None

        try:
            if method == "initialize":
                return self._ok(
                    req_id,
                    {
                        "protocolVersion": MCP_PROTOCOL_VERSION,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": "qnx-lens-mcp", "version": __version__},
                    },
                )
            if method == "ping":
                return self._ok(req_id, {})
            if method == "tools/list":
                return self._ok(req_id, {"tools": TOOLS_SPEC})
            if method == "tools/call":
                name = params.get("name", "")
                args = params.get("arguments") or {}
                result_obj = self._call_tool(name, args)
                return self._ok(
                    req_id,
                    {
                        "content": [{"type": "text", "text": json.dumps(result_obj, indent=2)}],
                        "isError": False,
                    },
                )
            return self._err(req_id, -32601, f"Method not found: {method}")
        except Exception as exc:  # noqa: BLE001
            return self._err(req_id, -32000, str(exc))

    def _call_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        if name == "qnx_analyze_bundle":
            sla = SlaThresholds(
                max_dispatch_us=float(args.get("max_dispatch_us", 150.0)),
                max_isr_us=float(args.get("max_isr_us", 50.0)),
                max_ipc_reply_us=float(args.get("max_ipc_reply_us", 200.0)),
            )
            rep = analyze_bundle(args["bundle_dir"], thresholds=sla)
            data = rep.to_dict()
            data.pop("timeline_events", None)  # Keep LLM context compact
            return data

        if name == "qnx_detect_priority_inversions":
            rep = analyze_bundle(args["bundle_dir"])
            return {
                "bundle_path": rep.bundle_path,
                "target_os": rep.target_os,
                "count": len(rep.priority_inversions),
                "inversions": [i.__dict__ for i in rep.priority_inversions],
                "recommendations": [r for r in rep.recommendations if "PRIORITY INVERSION" in r],
            }

        if name == "qnx_inspect_ipc_latency":
            rep = analyze_bundle(args["bundle_dir"])
            return {
                "bundle_path": rep.bundle_path,
                "ipc_bottlenecks": [b.__dict__ for b in rep.ipc_bottlenecks],
                "blocked_chains": [c.__dict__ for c in rep.blocked_chains],
            }

        if name == "qnx_diff_bundles":
            base = analyze_bundle(args["baseline_dir"])
            cand = analyze_bundle(args["candidate_dir"])
            return diff_reports(base, cand)

        if name == "qnx_query_slog2":
            root = Path(args["bundle_dir"])
            slog_path = None
            for cand_name in ("slog2.log", "slog2.txt", "slog2info.txt"):
                p = root / cand_name
                if p.exists():
                    slog_path = p
                    break
            if not slog_path:
                return {"bundle_path": str(root), "count": 0, "entries": []}
            entries = parse_slog2_file(slog_path)
            sev_filter = (args.get("severity") or "").upper()
            buf_filter = (args.get("buffer") or "").lower()
            filtered = [
                e.__dict__
                for e in entries
                if (not sev_filter or e.severity == sev_filter)
                and (not buf_filter or buf_filter in e.buffer_name.lower())
            ]
            return {"bundle_path": str(root), "count": len(filtered), "entries": filtered}

        if name == "qnx_generate_report":
            rep = analyze_bundle(args["bundle_dir"])
            out_path = write_html_report(rep, args["output_html"])
            return {
                "output_html": str(out_path.resolve()),
                "bytes": out_path.stat().st_size,
                "health_score": rep.health_score,
                "status": rep.status,
            }

        raise ValueError(f"Unknown MCP tool: {name}")

    @staticmethod
    def _ok(req_id: Any, result: Dict[str, Any]) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "result": result}

    @staticmethod
    def _err(req_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def run_stdio_server() -> int:
    """Run the MCP JSON-RPC 2.0 server over stdin/stdout (newline-delimited JSON)."""
    server = QnxLensMcpServer()
    log("QNX-Lens MCP server started on stdio (JSON-RPC 2.0)")
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = server._err(None, -32700, f"Parse error: {exc}")
            print(json.dumps(resp), flush=True)
            continue
        resp = server.handle_request(req)
        if resp is not None:
            print(json.dumps(resp), flush=True)
    log("QNX-Lens MCP server exiting cleanly")
    return 0
