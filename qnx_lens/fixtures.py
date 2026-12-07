"""Realistic QNX SDP 8.0 diagnostic bundle generator for demos, tests, and codelab verification."""

from __future__ import annotations

from pathlib import Path
from typing import Dict


def _make_kev_bytes(machine: str = "x86_64", num_cpus: int = 2) -> bytes:
    header = (
        "TRACE_HEADER_BEGIN\n"
        "TRACE_VER_MAJOR=1\n"
        "TRACE_VER_MINOR=1\n"
        "TRACE_LITTLE_ENDIAN=TRUE\n"
        "TRACE_ENCODING=16BYTE_EVENT\n"
        "TRACE_SYSNAME=QNX\n"
        "TRACE_NODENAME=qnx8-qemu-adas\n"
        "TRACE_RELEASE=8.0.0\n"
        "TRACE_VERSION=2026/05/01-12:00:00EDT\n"
        f"TRACE_MACHINE={machine}\n"
        "TRACE_CYCLES_PER_SEC=1000000000\n"
        f"TRACE_CPU_NUM={num_cpus}\n"
        "TRACE_HEADER_END\n"
    ).encode("ascii")
    # Append placeholder 16-byte binary event records so file size is realistic
    return header + (b"\x00\x01\x02\x03" * 64)


def generate_adas_inversion_bundle(out_dir: str | Path) -> Path:
    """Generate a QNX 8.0 ADAS bundle containing a priority inversion, slow IPC, and ISR overrun."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    (out / "trace.kev").write_bytes(_make_kev_bytes("x86_64", 2))

    # Realistic QNX 8.0 traceprinter output (1 GHz clock: 1000 cycles = 1 us)
    lines = [
        "TRACE_SYSNAME=QNX",
        "TRACE_RELEASE=8.0.0",
        "TRACE_MACHINE=x86_64",
        "TRACE_CYCLES_PER_SEC=1000000000",
        "TRACE_CPU_NUM=2",
        "t:0.0us CPU:00 PROCESS:PROCCREATE_NAME pid=409610 name=brake_ctrl",
        "t:1.0us CPU:00 PROCESS:PROCCREATE_NAME pid=409612 name=lidar_fusion",
        "t:2.0us CPU:00 PROCESS:PROCCREATE_NAME pid=409614 name=infotainment_ui",
        "t:3.0us CPU:00 PROCESS:PROCCREATE_NAME pid=409616 name=can_logger",
        "t:4.0us CPU:00 PROCESS:PROCCREATE_NAME pid=409618 name=devc-can",
    ]

    # 3 cycles of real-time execution; cycle 1 & 2 hit unbounded priority inversion
    t = 100.0
    for cycle in range(3):
        # Low-priority can_logger (prio 10) runs and acquires shared CAN ring mutex 0x804a100
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THREADY pid=409616 tid=1 priority=10")
        t += 12.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THRUNNING pid=409616 tid=1 priority=10")
        t += 45.0

        # High-priority brake_ctrl (prio 63) wakes up and tries to lock mutex 0x804a100 -> blocked on can_logger!
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THREADY pid=409610 tid=1 priority=63")
        t += 8.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THRUNNING pid=409610 tid=1 priority=63")
        t += 15.0
        lines.append(
            f"t:{t:.1f}us CPU:00 THREAD:THMUTEX pid=409610 tid=1 priority=63 "
            "owner_pid=409616 owner_tid=1 sync=0x804a100"
        )

        # Medium-priority infotainment_ui (prio 25) preempts can_logger (prio 10) for 2100us -> PRIORITY INVERSION!
        t += 5.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THREADY pid=409614 tid=1 priority=25")
        t += 4.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THRUNNING pid=409614 tid=1 priority=25")

        # Heavy IRQ 11 ISR overrun during cycle (85us > 50us budget)
        isr_t = t + 300.0
        lines.append(f"t:{isr_t:.1f}us CPU:00 INT:INT_ENTR irq=11")
        lines.append(f"t:{isr_t + 85.0:.1f}us CPU:00 INT:INT_EXIT irq=11")

        # infotainment_ui finishes after 2100us
        t += 2100.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THNANOSLEEP pid=409614 tid=1 priority=25")

        # can_logger resumes and releases mutex
        t += 10.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THRUNNING pid=409616 tid=1 priority=10")
        t += 30.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THREADY pid=409610 tid=1 priority=63")
        # Delayed dispatch for brake_ctrl
        t += 210.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THRUNNING pid=409610 tid=1 priority=63")

        # Slow MsgSend/MsgReply IPC from lidar_fusion (CPU 1) to devc-can
        ipc_start = t + 20.0
        lines.append(
            f"t:{ipc_start:.1f}us CPU:01 THREAD:THSEND pid=409612 tid=1 priority=48 "
            "server_pid=409618 server_tid=1 chid=ch1"
        )
        lines.append(
            f"t:{ipc_start + 340.0:.1f}us CPU:01 THREAD:THREPLY pid=409618 tid=1 priority=15 "
            "client_pid=409612 client_tid=1 chid=ch1"
        )

        # brake_ctrl finishes cycle
        t += 400.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THNANOSLEEP pid=409610 tid=1 priority=63")
        t += 2000.0

    (out / "trace.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    slog2_lines = [
        "Jan 01 00:00:00.000100  rt_workload.409610  100  INFO     QNX 8.0 ADAS brake_ctrl started (prio=63 SCHED_FIFO)",
        "Jan 01 00:00:00.000180  rt_workload.409610  101  WARNING  brake_ctrl mutex 0x804a100 contention detected (holder pid=409616 prio=10)",
        "Jan 01 00:00:00.002490  rt_workload.409610  102  ERROR    brake_ctrl deadline miss: cycle latency 2350us > 1000us SLA",
        "Jan 01 00:00:00.002900  devc-can.409618     201  WARNING  IRQ 11 handler duration 85us exceeded 50us real-time budget",
        "Jan 01 00:00:00.005200  rt_workload.409610  102  ERROR    brake_ctrl deadline miss: cycle latency 2340us > 1000us SLA",
    ]
    (out / "slog2.log").write_text("\n".join(slog2_lines) + "\n", encoding="utf-8")

    pidin_lines = [
        "     pid tid name               prio STATE       Blocked",
        "  409610   1 brake_ctrl          63f MUTEX       409616-01 #0x804a100",
        "  409612   1 lidar_fusion        48f REPLY       409618-01",
        "  409614   1 infotainment_ui     25r RUNNING",
        "  409616   1 can_logger          10r READY",
        "  409618   1 devc-can            15r RECEIVE     1",
    ]
    (out / "pidin.txt").write_text("\n".join(pidin_lines) + "\n", encoding="utf-8")
    return out


def generate_adas_fixed_bundle(out_dir: str | Path) -> Path:
    """Generate the same QNX 8.0 ADAS bundle AFTER enabling PTHREAD_PRIO_INHERIT and pulse IST."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    (out / "trace.kev").write_bytes(_make_kev_bytes("x86_64", 2))

    lines = [
        "TRACE_SYSNAME=QNX",
        "TRACE_RELEASE=8.0.0",
        "TRACE_MACHINE=x86_64",
        "TRACE_CYCLES_PER_SEC=1000000000",
        "TRACE_CPU_NUM=2",
        "t:0.0us CPU:00 PROCESS:PROCCREATE_NAME pid=409610 name=brake_ctrl",
        "t:1.0us CPU:00 PROCESS:PROCCREATE_NAME pid=409612 name=lidar_fusion",
        "t:2.0us CPU:00 PROCESS:PROCCREATE_NAME pid=409614 name=infotainment_ui",
        "t:3.0us CPU:00 PROCESS:PROCCREATE_NAME pid=409616 name=can_logger",
        "t:4.0us CPU:00 PROCESS:PROCCREATE_NAME pid=409618 name=devc-can",
    ]

    t = 100.0
    for cycle in range(3):
        # can_logger runs and acquires mutex with PTHREAD_PRIO_INHERIT
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THREADY pid=409616 tid=1 priority=10")
        t += 10.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THRUNNING pid=409616 tid=1 priority=10")
        t += 30.0

        # brake_ctrl wakes up and blocks on mutex -> QNX boosts can_logger to prio 63!
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THREADY pid=409610 tid=1 priority=63")
        t += 6.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THRUNNING pid=409610 tid=1 priority=63")
        t += 12.0
        lines.append(
            f"t:{t:.1f}us CPU:00 THREAD:THMUTEX pid=409610 tid=1 priority=63 "
            "owner_pid=409616 owner_tid=1 sync=0x804a100"
        )

        # can_logger runs immediately at inherited prio 63 (infotainment_ui cannot preempt!)
        t += 4.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THRUNNING pid=409616 tid=1 priority=63")
        t += 22.0
        # Mutex released -> brake_ctrl wakes & runs within 14us!
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THREADY pid=409610 tid=1 priority=63")
        t += 14.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THRUNNING pid=409610 tid=1 priority=63")

        # Fast pulse-based IRQ 11 ISR (12us < 50us budget)
        isr_t = t + 20.0
        lines.append(f"t:{isr_t:.1f}us CPU:00 INT:INT_ENTR irq=11")
        lines.append(f"t:{isr_t + 12.0:.1f}us CPU:00 INT:INT_EXIT irq=11")

        # Fast MsgSend/MsgReply IPC (48us < 200us budget)
        ipc_start = t + 40.0
        lines.append(
            f"t:{ipc_start:.1f}us CPU:01 THREAD:THSEND pid=409612 tid=1 priority=48 "
            "server_pid=409618 server_tid=1 chid=ch1"
        )
        lines.append(
            f"t:{ipc_start + 48.0:.1f}us CPU:01 THREAD:THREPLY pid=409618 tid=1 priority=48 "
            "client_pid=409612 client_tid=1 chid=ch1"
        )

        t += 120.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THNANOSLEEP pid=409610 tid=1 priority=63")

        # infotainment_ui runs safely after brake_ctrl finishes
        t += 10.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THREADY pid=409614 tid=1 priority=25")
        t += 8.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THRUNNING pid=409614 tid=1 priority=25")
        t += 400.0
        lines.append(f"t:{t:.1f}us CPU:00 THREAD:THNANOSLEEP pid=409614 tid=1 priority=25")
        t += 2000.0

    (out / "trace.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    slog2_lines = [
        "Jan 01 00:00:00.000100  rt_workload.409610  100  INFO  QNX 8.0 ADAS brake_ctrl started (prio=63 SCHED_FIFO, PTHREAD_PRIO_INHERIT=ON)",
        "Jan 01 00:00:00.000280  rt_workload.409610  105  INFO  brake_ctrl cycle 0 complete: latency 56us (PASS)",
        "Jan 01 00:00:00.002900  devc-can.409618     205  INFO  IRQ 11 InterruptAttachEvent pulse delivered in 12us",
        "Jan 01 00:00:00.005500  rt_workload.409610  105  INFO  brake_ctrl cycle 2 complete: latency 54us (PASS)",
    ]
    (out / "slog2.log").write_text("\n".join(slog2_lines) + "\n", encoding="utf-8")

    pidin_lines = [
        "     pid tid name               prio STATE       Blocked",
        "  409610   1 brake_ctrl          63f NANOSLEEP",
        "  409612   1 lidar_fusion        48f RECEIVE     1",
        "  409614   1 infotainment_ui     25r RUNNING",
        "  409616   1 can_logger          10r RECEIVE     1",
        "  409618   1 devc-can            48f RECEIVE     1",
    ]
    (out / "pidin.txt").write_text("\n".join(pidin_lines) + "\n", encoding="utf-8")
    return out


def generate_demo_suite(base_dir: str | Path) -> Dict[str, Path]:
    """Generate both buggy (before) and PIP-fixed (after) QNX 8.0 demo bundles."""
    root = Path(base_dir)
    before = generate_adas_inversion_bundle(root / "before_inversion")
    after = generate_adas_fixed_bundle(root / "after_pip_fix")
    return {"before": before, "after": after}
