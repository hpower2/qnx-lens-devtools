"""Parser for QNX SDP 8.0 traceprinter output and .kev binary header inspection."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Tuple

from qnx_lens.models import KevHeaderInfo, TraceEvent

# Matches standard QNX traceprinter header key=value lines
_HEADER_KV_RE = re.compile(r"^\s*(TRACE_[A-Z0-9_]+)\s*[:=]\s*(.+?)\s*$")

# Matches QNX traceprinter event lines, supporting both hex cycle timestamps (t:0x...)
# and microsecond timestamps (t:1234.5us or t:1234.500)
_EVENT_LINE_RE = re.compile(
    r"^\s*t:(?P<ts>0x[0-9a-fA-F]+|\d+(?:\.\d+)?)(?P<unit>us|ms|ns|c)?\s+"
    r"CPU:(?P<cpu>\d+)\s+"
    r"(?P<cls>[A-Z0-9_]+)\s*:\s*(?P<ev>[A-Z0-9_]+)\s*"
    r"(?P<rest>.*)$"
)

_KV_TOKEN_RE = re.compile(r"([a-zA-Z_][a-zA-Z0-9_]*)=(\"[^\"]*\"|\S+)")


def inspect_kev_header(path: str | Path) -> KevHeaderInfo:
    """Inspect a QNX tracelogger .kev binary file header for QNX metadata."""
    p = Path(path)
    if not p.exists():
        return KevHeaderInfo(path=str(p), valid_qnx_kev=False)

    raw = p.read_bytes()[:8192]
    text = raw.decode("latin-1", errors="ignore")
    tags: Dict[str, str] = {}

    if "TRACE_HEADER_BEGIN" in text:
        end_idx = text.find("TRACE_HEADER_END")
        header_block = text[:end_idx] if end_idx != -1 else text
        for match in re.finditer(r"(TRACE_[A-Z0-9_]+)=([^\x00\r\n]+)", header_block):
            tags[match.group(1).strip()] = match.group(2).strip()

    sysname = tags.get("TRACE_SYSNAME", "")
    release = tags.get("TRACE_RELEASE", "")
    machine = tags.get("TRACE_MACHINE", "")
    try:
        cycles_per_sec = int(tags.get("TRACE_CYCLES_PER_SEC", "0"))
    except ValueError:
        cycles_per_sec = 0
    try:
        num_cpus = int(tags.get("TRACE_CPU_NUM", "0"))
    except ValueError:
        num_cpus = 0

    valid = bool(tags) and ("QNX" in sysname.upper() or "TRACE_HEADER_BEGIN" in text)
    return KevHeaderInfo(
        path=str(p),
        valid_qnx_kev=valid,
        sysname=sysname,
        release=release,
        machine=machine,
        cycles_per_sec=cycles_per_sec,
        num_cpus=num_cpus,
        raw_tags=tags,
    )


def _parse_kv_fields(rest: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for k, v in _KV_TOKEN_RE.findall(rest):
        if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
            v = v[1:-1]
        out[k] = v
    return out


def _to_int(val: str | None, default: int = 0) -> int:
    if val is None:
        return default
    try:
        return int(val, 0)
    except ValueError:
        return default


def parse_traceprinter(text: str) -> Tuple[Dict[str, str], List[TraceEvent]]:
    """Parse QNX traceprinter text (or JSONL fallback) into (metadata, TraceEvents)."""
    metadata: Dict[str, str] = {}
    events: List[TraceEvent] = []
    proc_names: Dict[int, str] = {}

    # Default 1 GHz if cycles_per_sec not present in header (1000 cycles = 1 us)
    cycles_per_sec = 1_000_000_000
    base_ts_us: float | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("--"):
            continue

        # Support JSONL trace events
        if line.startswith("{") and line.endswith("}"):
            try:
                obj = json.loads(line)
                ev = TraceEvent(
                    timestamp_us=float(obj.get("timestamp_us", 0.0)),
                    cpu=int(obj.get("cpu", 0)),
                    event_class=str(obj.get("event_class", "THREAD")),
                    event_name=str(obj.get("event_name", "UNKNOWN")),
                    pid=int(obj.get("pid", 0)),
                    tid=int(obj.get("tid", 0)),
                    priority=int(obj.get("priority", 0)),
                    process_name=str(obj.get("process_name", "")),
                    detail=dict(obj.get("detail", {})),
                    raw=line,
                )
                events.append(ev)
                continue
            except (json.JSONDecodeError, ValueError, TypeError):
                pass

        # Header key=value metadata
        hm = _HEADER_KV_RE.match(line)
        if hm:
            key, val = hm.group(1), hm.group(2)
            metadata[key] = val
            if key == "TRACE_CYCLES_PER_SEC":
                parsed_cps = _to_int(val, cycles_per_sec)
                if parsed_cps > 0:
                    cycles_per_sec = parsed_cps
            continue

        em = _EVENT_LINE_RE.match(line)
        if not em:
            continue

        ts_raw = em.group("ts")
        unit = em.group("unit") or ("c" if ts_raw.startswith("0x") else "us")
        if ts_raw.startswith("0x"):
            raw_val = float(int(ts_raw, 16))
        else:
            raw_val = float(ts_raw)

        if unit == "c":
            ts_us = (raw_val / float(cycles_per_sec)) * 1_000_000.0
        elif unit == "ns":
            ts_us = raw_val / 1000.0
        elif unit == "ms":
            ts_us = raw_val * 1000.0
        else:
            ts_us = raw_val

        if base_ts_us is None:
            base_ts_us = ts_us
        rel_ts_us = round(ts_us - base_ts_us, 3)

        cpu = int(em.group("cpu"))
        ev_class = em.group("cls")
        ev_name = em.group("ev")
        kv = _parse_kv_fields(em.group("rest"))

        pid = _to_int(kv.get("pid"), 0)
        tid = _to_int(kv.get("tid"), 0)
        prio = _to_int(kv.get("priority") or kv.get("prio"), 0)

        if ev_name == "PROCCREATE_NAME" and pid > 0 and "name" in kv:
            proc_names[pid] = kv["name"]

        proc_name = kv.get("name") or proc_names.get(pid, "")
        if pid > 0 and proc_name:
            proc_names.setdefault(pid, proc_name)

        events.append(
            TraceEvent(
                timestamp_us=rel_ts_us,
                cpu=cpu,
                event_class=ev_class,
                event_name=ev_name,
                pid=pid,
                tid=tid,
                priority=prio,
                process_name=proc_name,
                detail=kv,
                raw=line,
            )
        )

    # Backfill process names for events that appeared before PROCCREATE_NAME
    for ev in events:
        if not ev.process_name and ev.pid in proc_names:
            ev.process_name = proc_names[ev.pid]

    events.sort(key=lambda e: e.timestamp_us)
    return metadata, events


def parse_traceprinter_file(path: str | Path) -> Tuple[Dict[str, str], List[TraceEvent]]:
    """Read and parse a QNX traceprinter text file."""
    return parse_traceprinter(Path(path).read_text(encoding="utf-8", errors="replace"))
