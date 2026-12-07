"""Parser for QNX SDP 8.0 pidin process/thread snapshot output."""

from __future__ import annotations

import re
from pathlib import Path
from typing import List

from qnx_lens.models import PidinThread

# Matches standard QNX `pidin` or `pidin -F "%a %b %N %p %J %B"` lines:
#  409612   1 brake_ctrl        63f MUTEX      409614-01 #0x804a100
#  409614   1 can_logger        10r READY
_PIDIN_LINE_RE = re.compile(
    r"^\s*(?P<pid>\d+)\s+(?P<tid>\d+)\s+(?P<name>\S+)\s+"
    r"(?P<prio>\d+)(?P<pol>[frsoFRSO])?\s+"
    r"(?P<state>[A-Z_]+)(?:\s+(?P<blocked>.+))?$"
)

_POLICY_MAP = {
    "f": "FIFO",
    "r": "RR",
    "s": "SPORADIC",
    "o": "OTHER",
}


def parse_pidin(text: str) -> List[PidinThread]:
    """Parse QNX pidin snapshot text into PidinThread records."""
    threads: List[PidinThread] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.lower().startswith("pid") or line.startswith("#") or line.startswith("-"):
            continue
        m = _PIDIN_LINE_RE.match(line)
        if not m:
            continue
        pol_char = (m.group("pol") or "r").lower()
        threads.append(
            PidinThread(
                pid=int(m.group("pid")),
                tid=int(m.group("tid")),
                name=m.group("name"),
                priority=int(m.group("prio")),
                policy=_POLICY_MAP.get(pol_char, "RR"),
                state=m.group("state").upper(),
                blocked_on=(m.group("blocked") or "").strip(),
            )
        )
    return threads


def parse_pidin_file(path: str | Path) -> List[PidinThread]:
    """Read and parse a QNX pidin snapshot file."""
    return parse_pidin(Path(path).read_text(encoding="utf-8", errors="replace"))
