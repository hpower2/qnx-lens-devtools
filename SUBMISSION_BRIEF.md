# Devpost Submission Brief — QNX Global Hackathon

> Ready-to-paste copy aligned with every field and judging criterion on `https://qnx.devpost.com/`.

---

## Basic Info
- **Project Title:** `QNX-Lens`
- **Tagline (max 140 chars):** `Zero-dependency QNX SDP 8.0 kernel trace analyzer, real-time latency & priority-inversion auditor, HTML5 visualizer & AI MCP server.`
- **Category / Track:** `Developer Tooling & Host Tools`
- **Best Codelab / Tutorial Bonus URL:** `https://github.com/hpower2/qnx-lens-devtools/blob/main/CODELAB.md`
- **Public Repository URL:** `https://github.com/hpower2/qnx-lens-devtools`
- **Open-Source License:** `MIT` (detectable in GitHub About section via `LICENSE`)

---

## Inspiration
QNX Neutrino 8.0 powers over 275 million vehicles, medical devices, and industrial robots because it guarantees deterministic real-time execution. However, catching real-time regressions—like unbounded priority inversions, dispatch jitter spikes, slow `MsgSend`/`MsgReply` IPC channels, or noisy ISRs—often requires heavyweight GUI tooling and manual cross-referencing across `tracelogger` (`.kev`), `slog2info`, and `pidin`.

With **QNX Everywhere** opening QNX SDP 8.0 to thousands of new developers on laptops and QEMU, we wanted a **zero-dependency, CI-native, AI-ready host diagnostic suite** that turns raw QNX 8.0 traces into instant root-cause answers and interactive visualizations in seconds.

## What It Does
**QNX-Lens** is a complete host-side developer tool (macOS, Linux, Windows) plus a native QNX SDP 8.0 target companion (`qnx-target/`) and step-by-step QEMU Codelab (`CODELAB.md`):
1. **QNX 8.0 Multi-Artifact Parser**: Validates binary `.kev` headers (`TRACE_HEADER_BEGIN`, `TRACE_SYSNAME=QNX`, `TRACE_RELEASE=8.0.0`, `TRACE_CYCLES_PER_SEC`) and parses `traceprinter` timelines, `slog2info` logs, and `pidin` thread snapshots.
2. **Real-Time Latency & Priority Inversion Auditor**: Automatically detects unbounded priority inversions (measuring exact microsecond delay, involved high/low/medium threads, and sync object), computes per-thread dispatch latency (`p50`/`p95`/`p99`/max) and period jitter, audits `MsgSend`/`MsgReply` IPC round-trip latency, flags IRQ overruns/storms, and detects circular `pidin` deadlocks.
3. **CI/CD Regression Gate (`qnx-lens diff --fail-on-regression`)**: Compares baseline vs. candidate QNX 8.0 captures and fails builds on real-time SLA regressions.
4. **Interactive Dark-Mode HTML5 Trace Visualizer**: Generates a zero-CDN, offline-ready HTML5 Canvas swimlane timeline with zoom/reset, hover tooltips, red priority-inversion bands, SLA bars, and copyable QNX C fix recommendations.
5. **AI-Native MCP Server (`qnx-lens mcp`)**: Implements a compliant Model Context Protocol (JSON-RPC 2.0) stdio server exposing 6 QNX diagnostic tools so AI coding agents (Antigravity, Claude Desktop, Cursor) can inspect QNX 8.0 traces directly.
6. **Step-by-Step QNX 8.0 QEMU Codelab (`CODELAB.md`)**: Teaches developers how to boot `procnto-smp-instr` on QEMU, cross-compile `rt_workload.c` with `qcc`, reproduce a priority inversion, capture a bundle, diagnose it with `qnx-lens` + MCP, and fix it with `PTHREAD_PRIO_INHERIT`.

## Evidence of QNX 8.0 Use
- **Native QNX 8.0 C11 Target App (`qnx-target/rt_workload.c`)**: Uses `<sys/neutrino.h>`, `<sys/trace.h>`, `<sys/slog2.h>`, `<sys/syspage.h>`, `ChannelCreate`, `ConnectAttach`, `MsgSend`, `MsgReceive`, `MsgReply`, `TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, ...)`, `slog2_register`/`slog2f`, `ClockCycles()`, `SCHED_FIFO`, and `pthread_mutexattr_setprotocol(&mattr, PTHREAD_PRIO_INHERIT)`.
- **QNX SDP 8.0 Build & Target Scripts**: `qnx-target/Makefile` (`qcc -Vgcc_ntox86_64` and `qcc -Vgcc_ntoaarch64le`, `-lslog2`), `qnx-target/qnx8-qemu.build` (`procnto-smp-instr` `mkifs` snippet), and `qnx-target/capture_bundle.sh` (`tracelogger`, `traceprinter`, `slog2info`, `pidin`).
- **Host Parsers & Analyzers**: `qnx_lens/parsers/traceprinter.py` (`inspect_kev_header`, `parse_traceprinter`), `qnx_lens/parsers/slog2.py`, `qnx_lens/parsers/pidin.py`, `qnx_lens/analyzers/realtime.py`, `qnx_lens/diff.py`, `qnx_lens/visualizer.py`, and `qnx_lens/mcp_server.py`.

## Build & Run Instructions
- **QNX Version:** QNX SDP 8.0 (QNX Everywhere)
- **Target:** QEMU `x86_64` (or Raspberry Pi 5 `aarch64le`)
- **Host Platforms:** macOS, Linux, Windows (Python 3.10+, zero external dependencies)
- **Toolchain:** `qcc -Vgcc_ntox86_64` / `qcc -Vgcc_ntoaarch64le` for `qnx-target/`, Python 3 standard library for `qnx_lens/`.
- **Commands:**
  ```bash
  git clone https://github.com/hpower2/qnx-lens-devtools.git
  cd qnx-lens-devtools
  python3 -u -m unittest discover -s tests -v
  python3 -u -m qnx_lens demo --out ./demo_out
  python3 -u -m qnx_lens serve ./demo_out/before_inversion --port 8765
  ```

## 3-Minute YouTube Demo Video Script
- **0:00–0:30 — Problem & Hook**: Explain why priority inversions and dispatch jitter break safety-critical QNX 8.0 systems (e.g., ADAS `brake_ctrl` P63 starved by `infotainment_ui` P25 over `can_logger` P10) and why developers need a lightweight CLI + CI + AI tool.
- **0:30–1:05 — Native QNX 8.0 Target & Capture**: Show `qnx-target/rt_workload.c` (`PTHREAD_PRIO_INHERIT`, `ChannelCreate`/`MsgSend`, `slog2f`, `TraceEvent`), `Makefile` (`qcc`), and `capture_bundle.sh` running `tracelogger` + `traceprinter` + `slog2info` + `pidin`.
- **1:05–1:55 — Live `qnx-lens` Audit & Interactive Web Visualizer**: Run `python3 -u -m qnx_lens demo --out ./demo_out`, show the FAIL score (24/100) with 3 critical priority inversions, then open `report_before_inversion.html` in the browser and zoom into the red inversion bands and hover tooltips.
- **1:55–2:30 — AI MCP Server & Before/After Fix Verification**: Show `qnx-lens mcp` answering an AI agent query, then run `qnx-lens diff before_inversion after_pip_fix` showing score jumping `24 -> 100`, inversions `3 -> 0`, and dispatch max dropping `210µs -> 14µs`.
- **2:30–2:55 — Codelab & Wrap-up**: Briefly scroll through `CODELAB.md` and the 15/15 passing test suite (`unittest discover`), inviting judges to try QNX-Lens on any QNX 8.0 QEMU trace.
