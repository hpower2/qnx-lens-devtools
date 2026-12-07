# QNX 8.0 Codelab: Hunting & Fixing Priority Inversions on QNX SDP 8.0 (QEMU) with `tracelogger`, `slog2`, `pidin`, and AI-Assisted `qnx-lens`

> **Estimated Time:** 30 minutes
> **Target OS:** QNX SDP 8.0 (`procnto-smp-instr`, `x86_64` QEMU or `aarch64le` Raspberry Pi 5)
> **Host OS:** macOS, Linux, or Windows (Python 3.10+, zero external dependencies)
> **What You Will Learn:**
> 1. Booting an instrumented QNX 8.0 QEMU target (`procnto-smp-instr`) with `tracelogger` and `slogger2`.
> 2. Cross-compiling a real-time QNX Neutrino C11 application (`rt_workload.c`) with `qcc` using `SCHED_FIFO`, `ChannelCreate`/`MsgSend`/`MsgReply`, `slog2f`, and `TraceEvent`.
> 3. Reproducing a classic **unbounded priority inversion** and capturing a complete diagnostic bundle (`.kev`, `traceprinter`, `slog2info`, `pidin`).
> 4. Automatically diagnosing the inversion, IPC bottlenecks, and ISR overruns using `qnx-lens` CLI, its interactive dark-mode HTML5 swimlane visualizer, and an AI coding agent via MCP.
> 5. Fixing the bug with QNX Priority Inheritance (`PTHREAD_PRIO_INHERIT`) and gating regressions in CI with `qnx-lens diff`.

---

## Why Priority Inversions Matter on QNX 8.0

In a hard real-time system—like an automotive ADAS braking loop running at priority `63` (`SCHED_FIFO`)—the kernel guarantees that higher-priority threads preempt lower-priority threads immediately.

However, if a high-priority thread (`brake_ctrl`, **P63**) tries to lock a mutex currently held by a low-priority thread (`can_logger`, **P10**), and a medium-priority thread (`infotainment_ui`, **P25**) wakes up, the medium-priority thread will preempt **P10** indefinitely—starving **P63**!

```text
Priority 63 (brake_ctrl)      ──[RUN]──[BLOCKED ON MUTEX 0x804a100]──────────────[MISSED DEADLINE!]
Priority 25 (infotainment_ui) ──────────────[PREEMPTS P10 FOR 2,100 µs]──────────
Priority 10 (can_logger)      ──[LOCK]───────────────────────────────[UNLOCK]────
```

QNX Neutrino 8.0 solves this deterministically via **Priority Inheritance Protocol (PIP)** (`PTHREAD_PRIO_INHERIT`) and QNX native message passing (`MsgSend`/`MsgReceive`/`MsgReply`). Let's reproduce it, trace it, visualize it, and fix it step-by-step.

---

## Prerequisites

- **QNX SDP 8.0** (free for non-commercial use via [QNX Everywhere](https://www.qnx.com/products/everywhere/)) + QEMU `x86_64` (optional: you can also run Steps 4–6 immediately on the included QNX 8.0 sample bundles with zero hardware!).
- **Python 3.10+** on your host machine.
- Clone this repository:
  ```bash
  git clone https://github.com/hpower2/qnx-lens-devtools.git
  cd qnx-lens-devtools
  ```

---

## Step 1: Prepare an Instrumented QNX 8.0 QEMU Image

To capture microsecond-precision kernel traces on QNX 8.0, your target image must boot **`procnto-smp-instr`** (the instrumented Neutrino microkernel) and include `tracelogger`, `traceprinter`, `slogger2`, `slog2info`, and `pidin`.

Inspect [`qnx-target/qnx8-qemu.build`](qnx-target/qnx8-qemu.build):
```text
[virtual=x86_64,multiboot] boot = {
    startup-x86
    PATH=/proc/boot:/bin:/usr/bin LD_LIBRARY_PATH=/proc/boot:/lib:/usr/lib procnto-smp-instr -v
}
```

If you are using the QNX 8.0 Quick Start QEMU VM image from QNX Everywhere, `procnto-smp-instr`, `tracelogger`, `traceprinter`, `slog2info`, and `pidin` are already available (or can be built via `mkifs qnx-target/qnx8-qemu.build qnx8-lens.ifs`).

---

## Step 2: Cross-Compile the Real-Time QNX 8.0 Workload (`qcc`)

Open [`qnx-target/rt_workload.c`](qnx-target/rt_workload.c). Notice the authentic QNX 8.0 APIs it uses:
- `pthread_mutexattr_setprotocol(&mattr, ctx.use_pip ? PTHREAD_PRIO_INHERIT : PTHREAD_PRIO_NONE)`
- `SCHED_FIFO` threads at priorities `63`, `25`, and `10`
- `ChannelCreate(0)` / `ConnectAttach()` / `MsgSend()` / `MsgReceive()` / `MsgReply()`
- `TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, ...)` user tracepoints
- `slog2_register()` and `slog2f()` structured logging
- `ClockCycles()` calibrated with `SYSPAGE_ENTRY(qtime)->cycles_per_sec`

Build for QNX 8.0 `x86_64` QEMU (or `ARCH=aarch64le` for Raspberry Pi 5):

```bash
source ~/qnx800/qnxsdp-env.sh
cd qnx-target
make ARCH=x86_64
```

Transfer `rt_workload_x86_64` and `capture_bundle.sh` to your QNX 8.0 QEMU target (e.g., via `scp` or shared VirtIO/NFS mount):
```bash
scp rt_workload_x86_64 capture_bundle.sh qnxuser@<qemu-ip>:/tmp/
```

---

## Step 3: Reproduce the Priority Inversion & Capture a QNX 8.0 Bundle

On the QNX 8.0 target shell, run the capture script in **`inversion`** mode (which initializes the mutex with `PTHREAD_PRIO_NONE`):

```sh
cd /tmp
chmod +x capture_bundle.sh rt_workload_x86_64
./capture_bundle.sh inversion /tmp/qnx_bundle_before
```

What `capture_bundle.sh` executes on QNX 8.0:
1. `tracelogger -w -n 1 -s 2 -f /tmp/qnx_bundle_before/trace.kev` — captures 2 seconds of wide-mode kernel events.
2. `./rt_workload_x86_64 --mode inversion` — runs the 3-priority ADAS workload.
3. `pidin -F "%a %b %N %p %J %B" > pidin.txt` — snapshots live thread priorities, policies, and `MUTEX`/`REPLY` blocked-on chains.
4. `traceprinter -f trace.kev -o trace.txt` — decodes the binary `.kev` into portable text.
5. `slog2info > slog2.log` — dumps the structured `slog2` ring buffer.

Copy `/tmp/qnx_bundle_before` back to your host machine (`scp -r qnxuser@<qemu-ip>:/tmp/qnx_bundle_before ./`).

> **No QEMU handy right now?** Run `python3 -u -m qnx_lens demo --out ./demo_out` to generate identical QNX 8.0 `before_inversion` and `after_pip_fix` bundles (complete with valid `.kev` headers, `trace.txt`, `slog2.log`, and `pidin.txt`) in under 1 second!

---

## Step 4: Diagnose in Seconds with `qnx-lens` CLI & Interactive Web Visualizer

Run `qnx-lens analyze` on your captured bundle:

```bash
python3 -u -m qnx_lens analyze ./demo_out/before_inversion \
  --html ./demo_out/report_before.html \
  --json ./demo_out/report_before.json
```

Expected output:
```text
QNX-Lens Audit Summary  |  Target: QNX 8.0.0 (x86_64)
Status: FAIL  |  Health Score: 24/100  |  Events: 53
------------------------------------------------------------------------
Priority Inversions : 3
  - [CRITICAL] brake_ctrl (409610:1) (P63) blocked 2140.0us by infotainment_ui (409614:1) (P25) over can_logger (409616:1) (P10)
IPC Bottlenecks     : 1/1 over SLA
ISR Overruns        : 1/1 over SLA
Blocked Chains      : 2 (cycles=0)
```

Open `./demo_out/report_before.html` in your browser (or run `python3 -u -m qnx_lens serve ./demo_out/before_inversion`):
- Red shaded bands on the interactive CPU swimlane immediately highlight the **2,140 µs** priority inversion windows.
- Hover over any event to inspect exact `ClockCycles` microsecond timestamps, thread priority, and event class (`THMUTEX`, `THRUNNING`, `INT_ENTR`).
- Scroll down to inspect correlated `slog2info` `ERROR` logs and `pidin` blocked chains.

---

## Step 5: Ask an AI Coding Agent to Inspect Your QNX Trace via MCP

Start `qnx-lens` as a Model Context Protocol (MCP) server in Antigravity, Claude Desktop, or Cursor:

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

Now ask your AI assistant:
> *"Run `qnx_detect_priority_inversions` on `./demo_out/before_inversion` and show me the exact C fix needed in `qnx-target/rt_workload.c`."*

The agent invokes `qnx_detect_priority_inversions` over JSON-RPC 2.0, reads the exact mutex address (`0x804a100`) and thread priorities (`P63` blocked on `P10` preempted by `P25`), and recommends enabling QNX Priority Inheritance.

---

## Step 6: Apply the QNX `PTHREAD_PRIO_INHERIT` Fix & Verify with `qnx-lens diff`

In `qnx-target/rt_workload.c`, switching from `--mode inversion` to `--mode pip` changes one critical POSIX/QNX mutex attribute:

```c
pthread_mutexattr_t mattr;
pthread_mutexattr_init(&mattr);
pthread_mutexattr_setprotocol(&mattr, PTHREAD_PRIO_INHERIT); // <-- QNX boosts P10 -> P63!
pthread_mutex_init(&ctx.shared_can_mutex, &mattr);
```

Re-run the capture on QNX 8.0 with `--mode pip`:
```sh
./capture_bundle.sh pip /tmp/qnx_bundle_after
```

Now compare before vs. after on your host using `qnx-lens diff` (ideal for GitHub Actions / GitLab CI gates!):

```bash
python3 -u -m qnx_lens diff \
  ./demo_out/before_inversion \
  ./demo_out/after_pip_fix \
  --html ./demo_out/report_after.html \
  --fail-on-regression
```

Expected diff result:
```json
{
  "verdict": "IMPROVED",
  "health_score": { "baseline": 24, "candidate": 100, "delta": 76 },
  "priority_inversions": { "baseline_count": 3, "candidate_count": 0, "delta_us": -6420.0 },
  "worst_dispatch_max_us": { "baseline": 210.0, "candidate": 14.0, "delta_us": -196.0 },
  "worst_isr_max_us": { "baseline": 85.0, "candidate": 12.0, "delta_us": -73.0 },
  "worst_ipc_max_us": { "baseline": 340.0, "candidate": 48.0, "delta_us": -292.0 }
}
```

---

## Troubleshooting

- **`tracelogger: Function not implemented` on QNX 8.0**: Your target booted `procnto-smp` instead of `procnto-smp-instr`. Switch to the instrumented kernel in your `.build` file (`qnx-target/qnx8-qemu.build`).
- **`slog2_register` returns -1**: Ensure `slogger2 &` is running in your startup script and `/dev/slog2` exists.
- **`qnx-lens` CI gate exit code 2**: Exit code `2` is intentional when `--fail-under` or `--fail-on-regression` catches a real-time SLA violation in CI pipelines.

---

## Self-Check Quiz

1. Why does QNX require `procnto-smp-instr` to capture `.kev` kernel traces?
   > *Answer:* Standard `procnto-smp` omits kernel instrumentation hooks for minimal overhead; `procnto-smp-instr` enables `tracelogger` event emission.
2. What happens to `can_logger` (P10) when `brake_ctrl` (P63) blocks on a `PTHREAD_PRIO_INHERIT` mutex?
   > *Answer:* The QNX Neutrino scheduler temporarily boosts `can_logger`'s effective priority to `63`, preventing `infotainment_ui` (P25) from preempting it until the mutex is unlocked.
3. How does QNX recommend eliminating slow `InterruptAttach()` ISRs?
   > *Answer:* Replace heavy ISRs with `InterruptAttachEvent()`, which delivers a `SIGEV_PULSE` to a prioritized Interrupt Service Thread (IST) in user space.
