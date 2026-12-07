# QNX-Lens

**Zero-Dependency QNX SDP 8.0 Host Diagnostics, Kernel Trace (`tracelogger`/`.kev`) Analyzer, Real-Time Latency Auditor, Interactive HTML5 Visualizer & AI-Ready MCP Server**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Target: QNX SDP 8.0](https://img.shields.io/badge/Target-QNX%20SDP%208.0-0071C5.svg)](#evidence-of-qnx-80-use)
[![Python: 3.10+ Zero Deps](https://img.shields.io/badge/Host-Python%203.10%2B%20(Zero%20Deps)-22c55e.svg)](#quick-start-host-tool)
[![Codelab](https://img.shields.io/badge/Codelab-QNX%208.0%20QEMU%20Guide-f59e0b.svg)](CODELAB.md)

> Built for the **QNX Global Hackathon** — Track: **Developer Tooling & Host Tools** (+ **Best Codelab / Tutorial** bonus entry via [CODELAB.md](CODELAB.md)).

---

## Why QNX-Lens?

QNX Neutrino 8.0 powers mission-critical automotive ADAS, medical, robotics, and industrial systems because it guarantees *deterministic* real-time scheduling. Yet diagnosing subtle real-time regressions—like unbounded **priority inversions**, **dispatch latency jitter**, **MsgSend/MsgReply IPC stalls**, or **ISR overruns**—traditionally requires heavy GUI suites (Momentics System Profiler) and manual log correlation across `tracelogger`, `slog2info`, and `pidin`.

**QNX-Lens** brings modern, CI-native, and AI-assisted real-time observability to any **macOS, Linux, or Windows** host targeting **QNX SDP 8.0** (QEMU or hardware like Raspberry Pi 5), with **zero third-party dependencies**:

1. **Deterministic Real-Time Kernel Trace Auditor (`qnx-lens analyze`)**: Parses QNX 8.0 `.kev` binary headers (`TRACE_HEADER_BEGIN`/`TRACE_SYSNAME=QNX`/`TRACE_RELEASE=8.0.0`), `traceprinter` kernel timelines, `slog2info` ring buffers, and `pidin` thread snapshots.
2. **Automatic Priority Inversion, IPC, ISR & Deadlock Detection**: Pinpoints exact microsecond windows where a high-priority `SCHED_FIFO` thread is delayed by a medium-priority preemptor over a low-priority mutex/IPC holder, measures `MsgSend`/`MsgReply` round-trip latency, flags IRQ overruns/storms, and detects circular `pidin` blocked chains.
3. **CI/CD Real-Time Regression Gating (`qnx-lens diff --fail-on-regression`)**: Compares baseline vs. candidate QNX 8.0 traces and exits non-zero if health score drops, priority inversions appear, or p99 dispatch latency regresses.
4. **Offline Interactive Dark-Mode HTML5 Trace Visualizer**: Renders zoomable CPU swimlanes with red priority-inversion bands, hover tooltips, dispatch SLA bars, and copyable QNX C fix recommendations.
5. **AI-Native MCP Server (`qnx-lens mcp`)**: Exposes 6 Model Context Protocol (JSON-RPC 2.0) tools so AI coding agents (Antigravity, Claude Desktop, Cursor) can inspect QNX 8.0 traces directly and propose `PTHREAD_PRIO_INHERIT` or `InterruptAttachEvent` fixes.
6. **Native QNX 8.0 Target Companion (`qnx-target/`) + Step-by-Step QEMU Codelab ([CODELAB.md](CODELAB.md))**: Includes `rt_workload.c`, `Makefile` (`qcc`), `qnx8-qemu.build` (`mkifs`), and `capture_bundle.sh`.

---

## Architecture

```text
+--------------------------------------------------+
|          QNX SDP 8.0 Target (QEMU / RPi 5)       |
|  procnto-smp-instr + rt_workload.c (qcc C11)     |
|    ├── tracelogger -> trace.kev                  |
|    ├── traceprinter -> trace.txt                 |
|    ├── slog2info    -> slog2.log                 |
|    └── pidin        -> pidin.txt                 |
+------------------------+-------------------------+
                         |  scp / shared folder
                         v
+--------------------------------------------------+
|     QNX-Lens Host Engine (macOS/Linux/Win)       |
|     Zero external dependencies (Python 3.10+)    |
|  ┌────────────────────────────────────────────┐  |
|  │ Parsers: .kev header, traceprinter, slog2, │  |
|  │          pidin thread state & blocked-on   │  |
|  └─────────────────────┬──────────────────────┘  |
|  ┌─────────────────────v──────────────────────┐  |
|  │ Analyzers: Priority Inversion, Dispatch    │  |
|  │   p50/p95/p99 Jitter, MsgSend/Reply IPC,   │  |
|  │   ISR Overrun/Storm, pidin Deadlock Cycles │  |
|  └──────┬────────────────┬──────────────┬─────┘  |
|         v                v              v        |
|   CLI & CI Gate   HTML5 Swimlane   MCP JSON-RPC  |
|  (analyze/diff)   Web Visualizer   (AI Agents)   |
+--------------------------------------------------+
```

---

## Quick Start (Host Tool)

Works out-of-the-box on **macOS, Linux, and Windows** with Python 3.10+ and **zero `pip` dependencies**:

```bash
git clone https://github.com/hpower2/qnx-lens-devtools.git
cd qnx-lens-devtools

# 1. Run the instant before/after QNX 8.0 ADAS demo (generates bundles + HTML5 dashboards)
python3 -u -m qnx_lens demo --out ./demo_out

# 2. Analyze a specific QNX 8.0 diagnostic bundle with a CI health-score gate
python3 -u -m qnx_lens analyze ./demo_out/before_inversion \
  --json ./demo_out/before.json \
  --html ./demo_out/before.html \
  --fail-under 80

# 3. Compare before vs. after (PTHREAD_PRIO_INHERIT fix) for CI regression gating
python3 -u -m qnx_lens diff ./demo_out/before_inversion ./demo_out/after_pip_fix \
  --html ./demo_out/diff_dashboard.html \
  --fail-on-regression

# 4. Serve the interactive dark-mode dashboard locally
python3 -u -m qnx_lens serve ./demo_out/before_inversion --port 8765
```

Optional editable install (`qnx-lens` console command):
```bash
pip install -e . --no-build-isolation
qnx-lens --version
```

---

## Building & Running the Native QNX 8.0 Target Companion

Requires **QNX SDP 8.0** (free for non-commercial use via [QNX Everywhere](https://www.qnx.com/products/everywhere/)) and **QEMU x86_64** (or Raspberry Pi 5 `aarch64le`):

```bash
# Source QNX SDP 8.0 environment
source ~/qnx800/qnxsdp-env.sh

# Cross-compile rt_workload for QNX 8.0 x86_64 QEMU (or ARCH=aarch64le)
cd qnx-target
make ARCH=x86_64

# Copy rt_workload_x86_64 and capture_bundle.sh to your QNX 8.0 QEMU target, then on QNX:
./capture_bundle.sh inversion /tmp/qnx_bundle_before
./capture_bundle.sh pip       /tmp/qnx_bundle_after
```

Pull `/tmp/qnx_bundle_before` and `/tmp/qnx_bundle_after` back to your host and run `qnx-lens analyze` / `qnx-lens diff`. For the complete walkthrough, see **[CODELAB.md](CODELAB.md)**.

---

## AI Agent Integration (MCP Server)

Add QNX-Lens to **Claude Desktop**, **Cursor**, or **Antigravity** MCP config:

```json
{
  "mcpServers": {
    "qnx-lens": {
      "command": "python3",
      "args": ["-u", "-m", "qnx_lens", "mcp"],
      "cwd": "/path/to/qnx-lens-devtools"
    }
  }
}
```

Available MCP tools:
- `qnx_analyze_bundle` — Full QNX 8.0 real-time health score, latency percentiles, and recommendations
- `qnx_detect_priority_inversions` — Exact microsecond inversion windows & `PTHREAD_PRIO_INHERIT` fixes
- `qnx_inspect_ipc_latency` — `MsgSend`/`MsgReply` channel latency + `pidin` blocked chains/deadlocks
- `qnx_diff_bundles` — Baseline vs. candidate regression comparison
- `qnx_query_slog2` — Filter `slog2info` logs by severity or buffer name
- `qnx_generate_report` — Render standalone interactive HTML5 trace dashboard

---

## Evidence of QNX 8.0 Use

| QNX 8.0 Artifact / API | Repository File & Function | Role |
|---|---|---|
| `tracelogger` `.kev` binary header (`TRACE_HEADER_BEGIN`, `TRACE_SYSNAME=QNX`, `TRACE_RELEASE=8.0.0`, `TRACE_CYCLES_PER_SEC`) | `qnx_lens/parsers/traceprinter.py` (`inspect_kev_header`) | Validates QNX 8.0 kernel trace binaries and extracts clock frequency & CPU count |
| `traceprinter` kernel events (`PROCCREATE_NAME`, `THREADY`, `THRUNNING`, `THMUTEX`, `THSEND`, `THREPLY`, `INT_ENTR`, `INT_EXIT`) | `qnx_lens/parsers/traceprinter.py` (`parse_traceprinter`), `qnx_lens/analyzers/realtime.py` (`analyze_data`) | Computes deterministic dispatch latency, detects priority inversions, IPC bottlenecks & ISR overruns |
| `slog2info` structured kernel/app logging (`slog2_register`, `slog2f`) | `qnx_lens/parsers/slog2.py` (`parse_slog2`), `qnx-target/rt_workload.c` | Correlates `SLOG2_WARNING`/`SLOG2_ERROR` faults with kernel trace anomalies |
| `pidin` thread snapshots (`FIFO`/`RR`/`SPORADIC`, `MUTEX`/`REPLY`/`RECEIVE` blocked-on chains) | `qnx_lens/parsers/pidin.py` (`parse_pidin`), `qnx_lens/analyzers/realtime.py` (`_detect_blocked_chains`) | Builds dependency graphs and detects circular deadlocks |
| QNX Neutrino 8.0 C11 APIs (`<sys/neutrino.h>`, `<sys/trace.h>`, `<sys/slog2.h>`, `ChannelCreate`, `MsgSend`, `MsgReceive`, `MsgReply`, `TraceEvent`, `ClockCycles`, `PTHREAD_PRIO_INHERIT`) | `qnx-target/rt_workload.c`, `qnx-target/Makefile` (`qcc -Vgcc_ntox86_64`), `qnx-target/qnx8-qemu.build` (`procnto-smp-instr`), `qnx-target/capture_bundle.sh` | Reproduces & fixes priority inversion on QNX 8.0 QEMU / Raspberry Pi 5 |

---

## Running Automated Tests

```bash
python3 -u -m unittest discover -s tests -v
```

All 15 unit & integration tests cover `.kev` header validation, `traceprinter` (microseconds, hex `ClockCycles`, JSONL), `slog2info`, `pidin`, priority inversion detection, deadlock cycle detection, IPC/ISR SLA auditing, before/after diffing, HTML5 dashboard rendering, CLI exit codes, and all 6 MCP JSON-RPC 2.0 server tools.

---

## License

Released under the [MIT License](LICENSE).
