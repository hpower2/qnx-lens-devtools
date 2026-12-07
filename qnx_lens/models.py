"""Core data models for QNX SDP 8.0 trace, slog2, pidin, and real-time audit reports."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class KevHeaderInfo:
    """Metadata extracted from a QNX tracelogger .kev file header."""
    path: str
    valid_qnx_kev: bool
    sysname: str = ""
    release: str = ""
    machine: str = ""
    cycles_per_sec: int = 0
    num_cpus: int = 0
    raw_tags: Dict[str, str] = field(default_factory=dict)


@dataclass
class TraceEvent:
    """Single kernel or user event parsed from QNX traceprinter output."""
    timestamp_us: float
    cpu: int
    event_class: str  # e.g., THREAD, INT, KER_CALL, USR, PROCESS, COMM
    event_name: str   # e.g., THRUNNING, THREADY, THMUTEX, THSEND, THREPLY, INT_ENTR, INT_EXIT
    pid: int = 0
    tid: int = 0
    priority: int = 0
    process_name: str = ""
    detail: Dict[str, Any] = field(default_factory=dict)
    raw: str = ""


@dataclass
class Slog2Entry:
    """Single log record parsed from QNX slog2info output."""
    timestamp_str: str
    timestamp_us: Optional[float]
    buffer_name: str
    pid: int
    code: int
    severity: str  # SHUTDOWN, CRITICAL, ERROR, WARNING, NOTICE, INFO, DEBUG1, DEBUG2
    message: str


@dataclass
class PidinThread:
    """Single thread snapshot parsed from QNX pidin output."""
    pid: int
    tid: int
    name: str
    priority: int
    policy: str       # FIFO (f), RR (r), SPORADIC (s), OTHER (o)
    state: str        # RUNNING, READY, RECEIVE, REPLY, SEND, MUTEX, NANOSLEEP, CONDVAR, etc.
    blocked_on: str = ""  # e.g. "pid=409612 tid=1" or mutex address


@dataclass
class ThreadLatencyStats:
    """Per-thread real-time scheduling and dispatch latency statistics."""
    pid: int
    tid: int
    process_name: str
    priority: int
    run_count: int
    total_cpu_us: float
    dispatch_count: int
    dispatch_min_us: float
    dispatch_p50_us: float
    dispatch_p95_us: float
    dispatch_p99_us: float
    dispatch_max_us: float
    period_jitter_us: float
    deadline_misses: int


@dataclass
class PriorityInversionFinding:
    """Detected priority inversion window on QNX Neutrino."""
    start_us: float
    end_us: float
    duration_us: float
    cpu: int
    high_thread: str
    high_prio: int
    low_holder_thread: str
    low_holder_prio: int
    medium_preemptor_thread: str
    medium_preemptor_prio: int
    sync_object: str
    severity: str  # CRITICAL, HIGH, MEDIUM
    recommendation: str


@dataclass
class IpcBottleneck:
    """Detected slow QNX MsgSend/MsgReceive/MsgReply IPC transaction."""
    client_thread: str
    server_thread: str
    channel_id: str
    count: int
    p50_us: float
    p95_us: float
    max_us: float
    exceeds_budget: bool
    recommendation: str


@dataclass
class IsrStats:
    """Interrupt Service Routine latency and frequency statistics per IRQ vector."""
    irq: int
    count: int
    min_us: float
    p95_us: float
    max_us: float
    total_us: float
    rate_hz: float
    storm_detected: bool
    exceeds_budget: bool


@dataclass
class BlockedChain:
    """Dependency chain detected from pidin thread states."""
    chain: List[str]
    is_cycle: bool
    root_blocker: str
    depth: int


@dataclass
class SlaThresholds:
    """Configurable QNX real-time SLA thresholds (in microseconds)."""
    max_dispatch_us: float = 150.0
    max_isr_us: float = 50.0
    max_ipc_reply_us: float = 200.0
    max_inversion_us: float = 100.0
    max_isr_rate_hz: float = 5000.0


@dataclass
class AuditReport:
    """Complete QNX 8.0 host diagnostic & real-time audit report."""
    bundle_path: str
    target_os: str
    target_arch: str
    trace_duration_us: float
    total_events: int
    num_cpus: int
    health_score: int
    status: str  # PASS, WARN, FAIL
    thresholds: SlaThresholds
    kev_header: Optional[KevHeaderInfo]
    thread_stats: List[ThreadLatencyStats]
    priority_inversions: List[PriorityInversionFinding]
    ipc_bottlenecks: List[IpcBottleneck]
    isr_stats: List[IsrStats]
    blocked_chains: List[BlockedChain]
    slog2_summary: Dict[str, int]
    correlated_logs: List[Dict[str, Any]]
    recommendations: List[str]
    timeline_events: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
