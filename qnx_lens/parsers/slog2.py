"""Parser for QNX SDP 8.0 slog2info output."""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional

from qnx_lens.models import Slog2Entry

# Matches standard slog2info lines:
# Jan 01 00:00:01.234  rt_workload.409612  100  5  message text...
# or numeric relative timestamp:
# 000001.234500  rt_workload.409612  100  ERROR  message text...
_SLOG2_RE = re.compile(
    r"^(?P<ts>(?:[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)|(?:\d+(?:\.\d+)?))\s+"
    r"(?P<buf>[\w.\-/]+?)(?:\.(?P<pid>\d+))?\s+"
    r"(?P<code>\d+)\s+"
    r"(?P<sev>[A-Z0-9_]+|\d)\s+"
    r"(?P<msg>.+)$"
)

_SEV_NUM_MAP = {
    "0": "SHUTDOWN",
    "1": "CRITICAL",
    "2": "ERROR",
    "3": "WARNING",
    "4": "NOTICE",
    "5": "INFO",
    "6": "DEBUG1",
    "7": "DEBUG2",
}

_HMS_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?")


def _parse_ts_us(ts_str: str, base_sec: Optional[float]) -> tuple[Optional[float], Optional[float]]:
    m = _HMS_RE.search(ts_str)
    if m:
        h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3))
        frac_str = m.group(4) or "0"
        frac = float(f"0.{frac_str}")
        total_sec = h * 3600 + mi * 60 + s + frac
        if base_sec is None:
            base_sec = total_sec
        return round((total_sec - base_sec) * 1_000_000.0, 3), base_sec
    try:
        val = float(ts_str)
        if base_sec is None:
            base_sec = val
        return round((val - base_sec) * 1_000_000.0, 3), base_sec
    except ValueError:
        return None, base_sec


def parse_slog2(text: str) -> List[Slog2Entry]:
    """Parse QNX slog2info output into structured Slog2Entry objects."""
    entries: List[Slog2Entry] = []
    base_sec: Optional[float] = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _SLOG2_RE.match(line)
        if not m:
            continue
        ts_str = m.group("ts")
        ts_us, base_sec = _parse_ts_us(ts_str, base_sec)
        sev_raw = m.group("sev").upper()
        severity = _SEV_NUM_MAP.get(sev_raw, sev_raw)
        entries.append(
            Slog2Entry(
                timestamp_str=ts_str,
                timestamp_us=ts_us,
                buffer_name=m.group("buf"),
                pid=int(m.group("pid") or 0),
                code=int(m.group("code")),
                severity=severity,
                message=m.group("msg").strip(),
            )
        )
    return entries


def parse_slog2_file(path: str | Path) -> List[Slog2Entry]:
    """Read and parse a QNX slog2info file."""
    return parse_slog2(Path(path).read_text(encoding="utf-8", errors="replace"))
