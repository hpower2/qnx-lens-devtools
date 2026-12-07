"""Command-line interface for QNX-Lens (QNX SDP 8.0 Host Diagnostics & Real-Time Auditor)."""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import sys
from pathlib import Path
from typing import List, Optional

from qnx_lens import __version__
from qnx_lens.analyzers import analyze_bundle
from qnx_lens.diff import diff_reports
from qnx_lens.fixtures import generate_demo_suite
from qnx_lens.logging_util import log
from qnx_lens.mcp_server import run_stdio_server
from qnx_lens.models import AuditReport, SlaThresholds
from qnx_lens.visualizer import write_html_report


def _print_summary(report: AuditReport) -> None:
    print("=" * 72, flush=True)
    print(f"QNX-Lens Audit Summary  |  Target: {report.target_os} ({report.target_arch})", flush=True)
    print(f"Bundle: {report.bundle_path}", flush=True)
    print(f"Status: {report.status}  |  Health Score: {report.health_score}/100  |  Events: {report.total_events}", flush=True)
    print("-" * 72, flush=True)
    print(f"Priority Inversions : {len(report.priority_inversions)}", flush=True)
    for inv in report.priority_inversions[:3]:
        print(
            f"  - [{inv.severity}] {inv.high_thread} (P{inv.high_prio}) blocked {inv.duration_us:.1f}us "
            f"by {inv.medium_preemptor_thread} (P{inv.medium_preemptor_prio}) over {inv.low_holder_thread} (P{inv.low_holder_prio})",
            flush=True,
        )
    print(f"IPC Bottlenecks     : {sum(1 for b in report.ipc_bottlenecks if b.exceeds_budget)}/{len(report.ipc_bottlenecks)} over SLA", flush=True)
    print(f"ISR Overruns        : {sum(1 for i in report.isr_stats if i.exceeds_budget or i.storm_detected)}/{len(report.isr_stats)} over SLA", flush=True)
    print(f"Blocked Chains      : {len(report.blocked_chains)} (cycles={sum(1 for c in report.blocked_chains if c.is_cycle)})", flush=True)
    print("Recommendations:", flush=True)
    for rec in report.recommendations:
        print(f"  * {rec}", flush=True)
    print("=" * 72, flush=True)


def cmd_analyze(args: argparse.Namespace) -> int:
    log(f"Analyzing QNX 8.0 diagnostic bundle: {args.bundle_dir}")
    sla = SlaThresholds(
        max_dispatch_us=args.max_dispatch_us,
        max_isr_us=args.max_isr_us,
        max_ipc_reply_us=args.max_ipc_reply_us,
    )
    report = analyze_bundle(args.bundle_dir, thresholds=sla)
    _print_summary(report)

    if args.json:
        p = Path(args.json)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(report.to_dict(), indent=2)
        p.write_text(payload, encoding="utf-8")
        log(f"Wrote JSON report: {p} ({len(payload.encode('utf-8'))} bytes)")

    if args.html:
        out_p = write_html_report(report, args.html)
        log(f"Wrote interactive HTML5 dashboard: {out_p} ({out_p.stat().st_size} bytes)")

    if args.fail_under is not None and report.health_score < args.fail_under:
        log(f"CI gate FAILED: score {report.health_score} < --fail-under {args.fail_under}", level="ERROR")
        return 2
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    log(f"Comparing baseline={args.baseline_dir} vs candidate={args.candidate_dir}")
    base = analyze_bundle(args.baseline_dir)
    cand = analyze_bundle(args.candidate_dir)
    result = diff_reports(base, cand)
    print(json.dumps(result, indent=2), flush=True)

    if args.json:
        p = Path(args.json)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(result, indent=2)
        p.write_text(payload, encoding="utf-8")
        log(f"Wrote diff JSON: {p} ({len(payload.encode('utf-8'))} bytes)")

    if args.html:
        out_p = write_html_report(cand, args.html, diff_data=result)
        log(f"Wrote diff HTML5 dashboard: {out_p} ({out_p.stat().st_size} bytes)")

    if args.fail_on_regression and result["verdict"] == "REGRESSION":
        log("CI regression gate FAILED: candidate regressed vs baseline", level="ERROR")
        return 2
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    out_dir = Path(args.out)
    log(f"Generating QNX 8.0 ADAS demo suite (before_inversion + after_pip_fix) in {out_dir}")
    suite = generate_demo_suite(out_dir)

    before_rep = analyze_bundle(suite["before"])
    after_rep = analyze_bundle(suite["after"])
    comparison = diff_reports(before_rep, after_rep)

    _print_summary(before_rep)
    _print_summary(after_rep)
    log(
        f"Before -> After verdict: {comparison['verdict']} | "
        f"Score {comparison['health_score']['baseline']} -> {comparison['health_score']['candidate']} | "
        f"Inversions {comparison['priority_inversions']['baseline_count']} -> {comparison['priority_inversions']['candidate_count']}"
    )

    before_html = write_html_report(before_rep, out_dir / "report_before_inversion.html")
    after_html = write_html_report(after_rep, out_dir / "report_after_pip_fix.html", diff_data=comparison)
    log(f"Generated interactive dashboards: {before_html} ({before_html.stat().st_size} B), {after_html} ({after_html.stat().st_size} B)")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    report = analyze_bundle(args.bundle_dir)
    out_dir = Path(args.bundle_dir)
    html_path = write_html_report(report, out_dir / "index.html")
    log(f"Serving QNX-Lens dashboard for {out_dir} at http://127.0.0.1:{args.port}/ (file: {html_path})")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out_dir))
    with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            log("Stopped QNX-Lens HTTP server")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="qnx-lens",
        description="QNX-Lens: Zero-dependency QNX SDP 8.0 Host Diagnostics, Trace Analyzer, Visualizer & MCP Server",
    )
    p.add_argument("--version", action="version", version=f"qnx-lens {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    p_an = sub.add_parser("analyze", help="Analyze a QNX 8.0 diagnostic bundle")
    p_an.add_argument("bundle_dir", help="Path to bundle directory or trace file")
    p_an.add_argument("--json", help="Write JSON audit report to file")
    p_an.add_argument("--html", help="Write interactive HTML5 dashboard to file")
    p_an.add_argument("--fail-under", type=int, default=None, help="Exit 2 if health score < threshold (CI gate)")
    p_an.add_argument("--max-dispatch-us", type=float, default=150.0, help="Dispatch latency SLA budget (us)")
    p_an.add_argument("--max-isr-us", type=float, default=50.0, help="ISR duration SLA budget (us)")
    p_an.add_argument("--max-ipc-reply-us", type=float, default=200.0, help="IPC reply SLA budget (us)")
    p_an.set_defaults(func=cmd_analyze)

    p_diff = sub.add_parser("diff", help="Compare baseline vs candidate QNX 8.0 bundles")
    p_diff.add_argument("baseline_dir", help="Baseline bundle directory")
    p_diff.add_argument("candidate_dir", help="Candidate bundle directory")
    p_diff.add_argument("--json", help="Write diff JSON to file")
    p_diff.add_argument("--html", help="Write candidate HTML dashboard with diff banner")
    p_diff.add_argument("--fail-on-regression", action="store_true", help="Exit 2 on real-time regression")
    p_diff.set_defaults(func=cmd_diff)

    p_demo = sub.add_parser("demo", help="Generate and analyze QNX 8.0 ADAS before/after demo bundles")
    p_demo.add_argument("--out", default="./demo_out", help="Output directory for demo bundles & dashboards")
    p_demo.set_defaults(func=cmd_demo)

    p_srv = sub.add_parser("serve", help="Render and serve the interactive HTML5 dashboard locally")
    p_srv.add_argument("bundle_dir", help="Path to QNX 8.0 bundle directory")
    p_srv.add_argument("--port", type=int, default=8765, help="Local HTTP port")
    p_srv.set_defaults(func=cmd_serve)

    p_mcp = sub.add_parser("mcp", help="Run QNX-Lens as an MCP JSON-RPC 2.0 stdio server for AI agents")
    p_mcp.set_defaults(func=lambda _args: run_stdio_server())

    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
