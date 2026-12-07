"""Verbose, unbuffered, timestamped logging helpers ([HH:MM:SS])."""

from __future__ import annotations

import datetime
import sys


def log(msg: str, level: str = "INFO", stream=None) -> None:
    """Emit a timestamped, immediately flushed log line."""
    target = stream if stream is not None else sys.stderr
    ts = datetime.datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] [{level}] {msg}", file=target, flush=True)
