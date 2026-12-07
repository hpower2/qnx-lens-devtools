"""Deterministic QNX SDP 8.0 real-time latency, priority inversion, IPC, and ISR auditor."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from qnx_lens.models import (
    AuditReport,
    BlockedChain,
    IpcBottleneck,
    IsrStats,
    KevHeaderInfo,
    PidinThread,
    PriorityInversionFinding,
    SlaThresholds,
    Slog2Entry,
    ThreadLatencyStats,
    TraceEvent,
)
from qnx_lens.parsers import (
    inspect_kev_header,
    parse_pidin_file,
    parse_slog2_file,
    parse_traceprinter_file,
)

_BLOCKED_PID_TID_RE = re.compile(r"(\d+)(?:[-:](\d+))?")


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return round(s[0], 3)
    k = (len(s) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(s[int(k)], 3)
    return round(s[f] + (s[c] - s[f]) * (k - f), 3)


def _thread_label(pid: int, tid: int, name: str) -> str:
    label = name if name else f"pid{pid}"
    return f"{label} ({pid}:{tid})"


def _detect_blocked_chains(threads: List[PidinThread]) -> List[BlockedChain]:
    """Build blocked-on chains and detect deadlocks from a pidin snapshot."""
    by_key: Dict[Tuple[int, int], PidinThread] = {(t.pid, t.tid): t for t in threads}
    by_pid: Dict[int, PidinThread] = {}
    for t in threads:
        by_pid.setdefault(t.pid, t)

    blocked_states = {"MUTEX", "REPLY", "SEND", "SEM", "CONDVAR", "JOIN"}
    edges: Dict[Tuple[int, int], Tuple[int, int]] = {}

    for t in threads:
        if t.state not in blocked_states or not t.blocked_on:
            continue
        m = _BLOCKED_PID_TID_RE.search(t.blocked_on)
        if not m:
            continue
        target_pid = int(m.group(1))
        target_tid = int(m.group(2)) if m.group(2) else 1
        target_key = (target_pid, target_tid)
        if target_key not in by_key and target_pid in by_pid:
            target_key = (target_pid, by_pid[target_pid].tid)
        if target_key in by_key and target_key != (t.pid, t.tid):
            edges[(t.pid, t.tid)] = target_key

    chains: List[BlockedChain] = []
    seen_chains: set[Tuple[str, ...]] = set()

    for start_key in edges:
        visited: List[Tuple[int, int]] = []
        visited_set: set[Tuple[int, int]] = set()
        curr: Optional[Tuple[int, int]] = start_key
        is_cycle = False

        while curr is not None:
            if curr in visited_set:
                is_cycle = True
                visited.append(curr)
                break
            visited.append(curr)
            visited_set.add(curr)
            curr = edges.get(curr)

        labels = [
            f"{by_key[k].name}({k[0]}:{k[1]} prio={by_key[k].priority} {by_key[k].state})"
            for k in visited
        ]
        sig = tuple(labels)
        if sig in seen_chains:
            continue
        seen_chains.add(sig)
        root_key = visited[-1]
        chains.append(
            BlockedChain(
                chain=labels,
                is_cycle=is_cycle,
                root_blocker=labels[-1],
                depth=len(visited) - 1,
            )
        )

    chains.sort(key=lambda c: (not c.is_cycle, -c.depth))
    return chains


def analyze_data(
    bundle_path: str,
    metadata: Dict[str, str],
    events: List[TraceEvent],
    slog2_entries: List[Slog2Entry],
    pidin_threads: List[PidinThread],
    kev_header: Optional[KevHeaderInfo] = None,
    thresholds: Optional[SlaThresholds] = None,
) -> AuditReport:
    """Run all QNX 8.0 real-time analyzers on parsed diagnostic artifacts."""
    sla = thresholds or SlaThresholds()

    # Metadata resolution
    target_os = (
        (kev_header.sysname if kev_header and kev_header.sysname else metadata.get("TRACE_SYSNAME", "QNX"))
        + " "
        + (kev_header.release if kev_header and kev_header.release else metadata.get("TRACE_RELEASE", "8.0.0"))
    ).strip()
    target_arch = (
        kev_header.machine
        if kev_header and kev_header.machine
        else metadata.get("TRACE_MACHINE", "x86_64")
    )

    cpus_seen = {ev.cpu for ev in events}
    num_cpus = max(
        len(cpus_seen),
        kev_header.num_cpus if kev_header else 0,
        int(metadata.get("TRACE_CPU_NUM", "0") or 0),
        1,
    )
    duration_us = (
        round(events[-1].timestamp_us - events[0].timestamp_us, 3) if len(events) >= 2 else 0.0
    )

    # Track thread names & priorities from both pidin and trace events
    thread_names: Dict[Tuple[int, int], str] = {}
    thread_prios: Dict[Tuple[int, int], int] = {}
    for pt in pidin_threads:
        thread_names[(pt.pid, pt.tid)] = pt.name
        thread_prios[(pt.pid, pt.tid)] = pt.priority
    for ev in events:
        if ev.pid > 0:
            key = (ev.pid, ev.tid or 1)
            if ev.process_name:
                thread_names[key] = ev.process_name
            if ev.priority > 0:
                thread_prios[key] = ev.priority

    # Per-thread scheduling state tracking
    ready_since: Dict[Tuple[int, int], float] = {}
    running_on_cpu: Dict[int, Tuple[Tuple[int, int], float]] = {}
    dispatch_latencies: Dict[Tuple[int, int], List[float]] = defaultdict(list)
    run_starts: Dict[Tuple[int, int], List[float]] = defaultdict(list)
    cpu_time_us: Dict[Tuple[int, int], float] = defaultdict(float)

    # Priority inversion tracking:
    # blocked_mutex[high_key] = (blocked_ts, owner_key, sync_obj, cpu)
    blocked_waiters: Dict[Tuple[int, int], Tuple[float, Tuple[int, int], str]] = {}
    active_inversions: Dict[Tuple[Tuple[int, int], Tuple[int, int]], Dict[str, Any]] = {}
    inversions: List[PriorityInversionFinding] = []

    # IPC tracking: pending_send[client_key] = (start_ts, server_key, chid)
    pending_ipc: Dict[Tuple[int, int], Tuple[float, Tuple[int, int], str]] = {}
    ipc_samples: Dict[Tuple[str, str, str], List[float]] = defaultdict(list)

    # ISR tracking: active_isr[(cpu, irq)] = start_ts
    active_isr: Dict[Tuple[int, int], float] = {}
    isr_durations: Dict[int, List[float]] = defaultdict(list)

    timeline_events: List[Dict[str, Any]] = []

    for ev in events:
        key = (ev.pid, ev.tid or 1)
        prio = ev.priority or thread_prios.get(key, 0)
        name = ev.process_name or thread_names.get(key, f"pid{ev.pid}")

        if len(timeline_events) < 600:
            timeline_events.append(
                {
                    "ts_us": ev.timestamp_us,
                    "cpu": ev.cpu,
                    "cls": ev.event_class,
                    "ev": ev.event_name,
                    "pid": ev.pid,
                    "tid": ev.tid or 1,
                    "prio": prio,
                    "name": name,
                    "detail": ev.detail,
                }
            )

        # Interrupts
        if ev.event_name == "INT_ENTR":
            irq = int(ev.detail.get("irq", ev.detail.get("int", 0)), 0) if ev.detail else 0
            active_isr[(ev.cpu, irq)] = ev.timestamp_us
            continue
        if ev.event_name == "INT_EXIT":
            irq = int(ev.detail.get("irq", ev.detail.get("int", 0)), 0) if ev.detail else 0
            start = active_isr.pop((ev.cpu, irq), None)
            if start is not None and ev.timestamp_us >= start:
                isr_durations[irq].append(round(ev.timestamp_us - start, 3))
            continue

        # Thread becomes READY
        if ev.event_name == "THREADY":
            ready_since[key] = ev.timestamp_us
            # Close any inversion involving this thread if it was the blocked high-prio waiter
            for inv_key in list(active_inversions.keys()):
                if inv_key[0] == key:
                    inv = active_inversions.pop(inv_key)
                    dur = round(ev.timestamp_us - inv["start_us"], 3)
                    if dur > 0:
                        inv["end_us"] = ev.timestamp_us
                        inv["duration_us"] = dur
                        inversions.append(_build_inversion_finding(inv))
            blocked_waiters.pop(key, None)

        # Thread starts RUNNING on CPU
        elif ev.event_name == "THRUNNING":
            # Account CPU time for previous thread on this CPU
            prev = running_on_cpu.get(ev.cpu)
            if prev is not None:
                prev_key, prev_start = prev
                if ev.timestamp_us >= prev_start:
                    cpu_time_us[prev_key] += ev.timestamp_us - prev_start
                # If previous thread was a medium preemptor in an active inversion, close window
                for inv_key in list(active_inversions.keys()):
                    if inv_key[1] == prev_key and key != prev_key:
                        inv = active_inversions.pop(inv_key)
                        dur = round(ev.timestamp_us - inv["start_us"], 3)
                        if dur > 0:
                            inv["end_us"] = ev.timestamp_us
                            inv["duration_us"] = dur
                            inversions.append(_build_inversion_finding(inv))

            running_on_cpu[ev.cpu] = (key, ev.timestamp_us)
            run_starts[key].append(ev.timestamp_us)

            if key in ready_since:
                wait = round(ev.timestamp_us - ready_since.pop(key), 3)
                if wait >= 0:
                    dispatch_latencies[key].append(wait)

            # Unblock waiter if it just got scheduled
            blocked_waiters.pop(key, None)

            # Check if this running thread is a MEDIUM-priority preemptor causing Priority Inversion
            for high_key, (blk_ts, owner_key, sync_obj) in list(blocked_waiters.items()):
                high_p = thread_prios.get(high_key, 0)
                owner_p = thread_prios.get(owner_key, 0)
                if owner_p > 0 and high_p > owner_p and owner_p < prio < high_p and key not in (high_key, owner_key):
                    inv_key = (high_key, key)
                    if inv_key not in active_inversions:
                        active_inversions[inv_key] = {
                            "start_us": ev.timestamp_us,
                            "cpu": ev.cpu,
                            "high_thread": _thread_label(high_key[0], high_key[1], thread_names.get(high_key, "")),
                            "high_prio": high_p,
                            "low_holder_thread": _thread_label(owner_key[0], owner_key[1], thread_names.get(owner_key, "")),
                            "low_holder_prio": owner_p,
                            "medium_preemptor_thread": _thread_label(key[0], key[1], name),
                            "medium_preemptor_prio": prio,
                            "sync_object": sync_obj,
                        }

        # Thread blocks on MUTEX (classic priority inversion trigger)
        elif ev.event_name == "THMUTEX":
            owner_pid = int(ev.detail.get("owner_pid", "0"), 0) if ev.detail.get("owner_pid") else 0
            owner_tid = int(ev.detail.get("owner_tid", "1"), 0) if ev.detail.get("owner_tid") else 1
            sync_obj = ev.detail.get("sync", ev.detail.get("mutex", "0x0"))
            if owner_pid > 0:
                blocked_waiters[key] = (ev.timestamp_us, (owner_pid, owner_tid), sync_obj)

        # QNX Message-Passing IPC: MsgSend -> THSEND / THREPLY
        elif ev.event_name == "THSEND":
            srv_pid = int(ev.detail.get("server_pid", "0"), 0) if ev.detail.get("server_pid") else 0
            srv_tid = int(ev.detail.get("server_tid", "1"), 0) if ev.detail.get("server_tid") else 1
            chid = ev.detail.get("chid", "ch0")
            if srv_pid > 0:
                pending_ipc[key] = (ev.timestamp_us, (srv_pid, srv_tid), chid)
                blocked_waiters[key] = (ev.timestamp_us, (srv_pid, srv_tid), f"ipc:{chid}")

        elif ev.event_name in ("THREPLY", "MSG_REPLY"):
            # Reply may be emitted on client or server with client_pid
            cli_pid = int(ev.detail.get("client_pid", str(ev.pid)), 0)
            cli_tid = int(ev.detail.get("client_tid", str(ev.tid or 1)), 0)
            cli_key = (cli_pid, cli_tid)
            if cli_key in pending_ipc:
                start_ts, srv_key, chid = pending_ipc.pop(cli_key)
                rtt = round(ev.timestamp_us - start_ts, 3)
                if rtt >= 0:
                    c_lbl = _thread_label(cli_key[0], cli_key[1], thread_names.get(cli_key, ""))
                    s_lbl = _thread_label(srv_key[0], srv_key[1], thread_names.get(srv_key, ""))
                    ipc_samples[(c_lbl, s_lbl, chid)].append(rtt)
            blocked_waiters.pop(cli_key, None)

        elif ev.event_name in ("THNANOSLEEP", "THRECEIVE", "THCONDVAR", "THDEAD"):
            prev = running_on_cpu.get(ev.cpu)
            if prev and prev[0] == key:
                cpu_time_us[key] += max(0.0, ev.timestamp_us - prev[1])
                running_on_cpu.pop(ev.cpu, None)

    # Flush any inversions still open at end of trace
    end_ts = events[-1].timestamp_us if events else 0.0
    for inv in active_inversions.values():
        dur = round(end_ts - inv["start_us"], 3)
        if dur > 0:
            inv["end_us"] = end_ts
            inv["duration_us"] = dur
            inversions.append(_build_inversion_finding(inv))

    inversions.sort(key=lambda x: -x.duration_us)

    # Compute per-thread latency & jitter stats
    all_keys = set(thread_names.keys()) | set(run_starts.keys()) | set(dispatch_latencies.keys())
    thread_stats: List[ThreadLatencyStats] = []
    for k in sorted(all_keys, key=lambda x: (-thread_prios.get(x, 0), x)):
        starts = run_starts.get(k, [])
        dispatches = dispatch_latencies.get(k, [])
        if not starts and not dispatches:
            continue
        periods = [starts[i] - starts[i - 1] for i in range(1, len(starts))]
        jitter = 0.0
        if len(periods) >= 2:
            mean_p = sum(periods) / len(periods)
            jitter = round(math.sqrt(sum((p - mean_p) ** 2 for p in periods) / len(periods)), 3)
        misses = sum(1 for d in dispatches if d > sla.max_dispatch_us)
        thread_stats.append(
            ThreadLatencyStats(
                pid=k[0],
                tid=k[1],
                process_name=thread_names.get(k, f"pid{k[0]}"),
                priority=thread_prios.get(k, 0),
                run_count=len(starts),
                total_cpu_us=round(cpu_time_us.get(k, 0.0), 3),
                dispatch_count=len(dispatches),
                dispatch_min_us=round(min(dispatches), 3) if dispatches else 0.0,
                dispatch_p50_us=_percentile(dispatches, 50),
                dispatch_p95_us=_percentile(dispatches, 95),
                dispatch_p99_us=_percentile(dispatches, 99),
                dispatch_max_us=round(max(dispatches), 3) if dispatches else 0.0,
                period_jitter_us=jitter,
                deadline_misses=misses,
            )
        )

    # IPC bottlenecks
    ipc_bottlenecks: List[IpcBottleneck] = []
    for (c_lbl, s_lbl, chid), samples in ipc_samples.items():
        p50 = _percentile(samples, 50)
        p95 = _percentile(samples, 95)
        mx = round(max(samples), 3)
        exceeds = p95 > sla.max_ipc_reply_us or mx > sla.max_ipc_reply_us * 1.5
        rec = (
            f"Server {s_lbl} exceeded {sla.max_ipc_reply_us:.0f}us IPC budget on {chid}; "
            "verify server thread priority inheritance (omit _NTO_CHF_FIXED_PRIORITY or increase worker pool)."
            if exceeds
            else f"IPC channel {chid} within deterministic SLA budget."
        )
        ipc_bottlenecks.append(
            IpcBottleneck(
                client_thread=c_lbl,
                server_thread=s_lbl,
                channel_id=chid,
                count=len(samples),
                p50_us=p50,
                p95_us=p95,
                max_us=mx,
                exceeds_budget=exceeds,
                recommendation=rec,
            )
        )
    ipc_bottlenecks.sort(key=lambda b: -b.max_us)

    # ISR stats
    isr_stats: List[IsrStats] = []
    dur_sec = max(duration_us / 1_000_000.0, 1e-6)
    for irq, durs in sorted(isr_durations.items()):
        rate_hz = round(len(durs) / dur_sec, 1)
        mx = round(max(durs), 3)
        isr_stats.append(
            IsrStats(
                irq=irq,
                count=len(durs),
                min_us=round(min(durs), 3),
                p95_us=_percentile(durs, 95),
                max_us=mx,
                total_us=round(sum(durs), 3),
                rate_hz=rate_hz,
                storm_detected=rate_hz > sla.max_isr_rate_hz,
                exceeds_budget=mx > sla.max_isr_us,
            )
        )

    # pidin blocked chains
    blocked_chains = _detect_blocked_chains(pidin_threads)

    # slog2 summary & correlation
    slog2_summary: Dict[str, int] = defaultdict(int)
    correlated_logs: List[Dict[str, Any]] = []
    for entry in slog2_entries:
        slog2_summary[entry.severity] += 1
        if entry.severity in ("SHUTDOWN", "CRITICAL", "ERROR", "WARNING"):
            linked_anomaly = "general"
            for inv in inversions:
                if entry.timestamp_us is not None and abs(entry.timestamp_us - inv.start_us) <= 25_000.0:
                    linked_anomaly = f"priority_inversion({inv.high_thread})"
                    break
            correlated_logs.append(
                {
                    "timestamp": entry.timestamp_str,
                    "timestamp_us": entry.timestamp_us,
                    "buffer": entry.buffer_name,
                    "pid": entry.pid,
                    "severity": entry.severity,
                    "message": entry.message,
                    "correlated_with": linked_anomaly,
                }
            )

    # Compute deterministic Health Score (0-100)
    score = 100
    recommendations: List[str] = []

    if inversions:
        worst = inversions[0]
        penalty = min(40, 20 + len(inversions) * 8)
        score -= penalty
        recommendations.append(
            f"[PRIORITY INVERSION] {worst.high_thread} (prio {worst.high_prio}) was delayed "
            f"{worst.duration_us:.1f}us while {worst.medium_preemptor_thread} (prio {worst.medium_preemptor_prio}) "
            f"preempted holder {worst.low_holder_thread} (prio {worst.low_holder_prio}) on {worst.sync_object}. "
            "Fix: enable pthread_mutexattr_setprotocol(&attr, PTHREAD_PRIO_INHERIT) or restructure via QNX MsgSend/MsgReply."
        )

    total_misses = sum(t.deadline_misses for t in thread_stats)
    if total_misses > 0:
        score -= min(25, 8 + total_misses * 3)
        worst_t = max(thread_stats, key=lambda t: t.dispatch_max_us)
        recommendations.append(
            f"[DISPATCH LATENCY] {worst_t.process_name} ({worst_t.pid}:{worst_t.tid}) hit "
            f"{worst_t.dispatch_max_us:.1f}us max dispatch latency ({total_misses} SLA misses > {sla.max_dispatch_us:.0f}us). "
            "Fix: assign SCHED_FIFO priority above non-RT tasks and pin critical threads via ThreadCtl(_NTO_TCTL_RUNMASK)."
        )

    bad_ipcs = [b for b in ipc_bottlenecks if b.exceeds_budget]
    if bad_ipcs:
        score -= min(15, 7 * len(bad_ipcs))
        recommendations.append(
            f"[QNX IPC] {len(bad_ipcs)} channel(s) exceeded {sla.max_ipc_reply_us:.0f}us reply SLA "
            f"(worst: {bad_ipcs[0].server_thread} max {bad_ipcs[0].max_us:.1f}us). "
            "Fix: ensure QNX resource manager inherits client priority and avoid blocking I/O inside MsgReceive loops."
        )

    bad_isrs = [i for i in isr_stats if i.exceeds_budget or i.storm_detected]
    if bad_isrs:
        score -= min(15, 8 * len(bad_isrs))
        recommendations.append(
            f"[ISR OVERRUN] IRQ {bad_isrs[0].irq} reached {bad_isrs[0].max_us:.1f}us max duration "
            f"(rate {bad_isrs[0].rate_hz:.0f} Hz, budget {sla.max_isr_us:.0f}us). "
            "Fix: replace heavy InterruptAttach() ISR with InterruptAttachEvent() delivering a SIGEV_PULSE to an IST thread."
        )

    cycles = [c for c in blocked_chains if c.is_cycle]
    if cycles:
        score -= 25
        recommendations.append(
            f"[DEADLOCK] Circular blocked chain detected in pidin: {' -> '.join(cycles[0].chain)}. "
            "Fix: enforce global lock ordering or non-blocking MsgSendPulse()."
        )

    crit_logs = slog2_summary.get("CRITICAL", 0) + slog2_summary.get("SHUTDOWN", 0) + slog2_summary.get("ERROR", 0)
    if crit_logs > 0:
        score -= min(10, crit_logs * 2)
        recommendations.append(
            f"[SLOG2] {crit_logs} ERROR/CRITICAL slog2 entries correlated with trace window. "
            "Inspect slog2info buffer output for driver or resource manager faults."
        )

    score = max(0, min(100, score))
    if score >= 85 and not inversions and not cycles:
        status = "PASS"
    elif score >= 60:
        status = "WARN"
    else:
        status = "FAIL"

    if not recommendations:
        recommendations.append(
            "All QNX 8.0 real-time scheduling, IPC, and ISR budgets passed with zero priority inversions."
        )

    return AuditReport(
        bundle_path=bundle_path,
        target_os=target_os,
        target_arch=target_arch,
        trace_duration_us=duration_us,
        total_events=len(events),
        num_cpus=num_cpus,
        health_score=score,
        status=status,
        thresholds=sla,
        kev_header=kev_header,
        thread_stats=thread_stats,
        priority_inversions=inversions,
        ipc_bottlenecks=ipc_bottlenecks,
        isr_stats=isr_stats,
        blocked_chains=blocked_chains,
        slog2_summary=dict(slog2_summary),
        correlated_logs=correlated_logs,
        recommendations=recommendations,
        timeline_events=timeline_events,
    )


def _build_inversion_finding(inv: Dict[str, Any]) -> PriorityInversionFinding:
    dur = float(inv["duration_us"])
    sev = "CRITICAL" if dur >= 1000.0 else ("HIGH" if dur >= 250.0 else "MEDIUM")
    return PriorityInversionFinding(
        start_us=float(inv["start_us"]),
        end_us=float(inv["end_us"]),
        duration_us=dur,
        cpu=int(inv["cpu"]),
        high_thread=str(inv["high_thread"]),
        high_prio=int(inv["high_prio"]),
        low_holder_thread=str(inv["low_holder_thread"]),
        low_holder_prio=int(inv["low_holder_prio"]),
        medium_preemptor_thread=str(inv["medium_preemptor_thread"]),
        medium_preemptor_prio=int(inv["medium_preemptor_prio"]),
        sync_object=str(inv["sync_object"]),
        severity=sev,
        recommendation=(
            "Configure mutex with pthread_mutexattr_setprotocol(&attr, PTHREAD_PRIO_INHERIT) "
            "so QNX Neutrino boosts the holder to the blocked thread's priority."
        ),
    )


def analyze_bundle(
    bundle_dir: str | Path,
    thresholds: Optional[SlaThresholds] = None,
) -> AuditReport:
    """Discover and analyze QNX 8.0 diagnostic artifacts inside a bundle directory."""
    root = Path(bundle_dir)
    if not root.exists():
        raise FileNotFoundError(f"QNX diagnostic bundle not found: {root}")

    kev_header: Optional[KevHeaderInfo] = None
    metadata: Dict[str, str] = {}
    events: List[TraceEvent] = []
    slog2_entries: List[Slog2Entry] = []
    pidin_threads: List[PidinThread] = []

    if root.is_file():
        if root.suffix == ".kev":
            kev_header = inspect_kev_header(root)
        else:
            metadata, events = parse_traceprinter_file(root)
    else:
        for kev_file in sorted(root.glob("*.kev")):
            kev_header = inspect_kev_header(kev_file)
            break

        for name in ("trace.txt", "traceprinter.txt", "trace.jsonl"):
            cand = root / name
            if cand.exists():
                metadata, events = parse_traceprinter_file(cand)
                break
        if not events:
            for cand in sorted(root.glob("*trace*.txt")) + sorted(root.glob("*.trace")):
                metadata, events = parse_traceprinter_file(cand)
                if events:
                    break

        for name in ("slog2.log", "slog2.txt", "slog2info.txt"):
            cand = root / name
            if cand.exists():
                slog2_entries = parse_slog2_file(cand)
                break

        for name in ("pidin.txt", "pidin.log"):
            cand = root / name
            if cand.exists():
                pidin_threads = parse_pidin_file(cand)
                break

    return analyze_data(
        bundle_path=str(root),
        metadata=metadata,
        events=events,
        slog2_entries=slog2_entries,
        pidin_threads=pidin_threads,
        kev_header=kev_header,
        thresholds=thresholds,
    )
