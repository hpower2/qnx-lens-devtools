#!/bin/sh
# capture_bundle.sh — Run on a QNX SDP 8.0 target (QEMU or Raspberry Pi 5)
# Captures tracelogger (.kev), traceprinter (trace.txt), slog2info, and pidin
# into a self-contained directory ready for `qnx-lens analyze`.

set -eu

MODE="${1:-inversion}"
OUT_DIR="${2:-/tmp/qnx_bundle_${MODE}}"
mkdir -p "${OUT_DIR}"

echo "[qnx-target] Capturing QNX 8.0 kernel trace (mode=${MODE}) into ${OUT_DIR}..."

# Start instrumented kernel trace capture (2 seconds, wide event mode)
tracelogger -w -n 1 -s 2 -f "${OUT_DIR}/trace.kev" &
TL_PID=$!
sleep 1

# Run workload while taking a mid-flight pidin thread snapshot
./rt_workload_x86_64 --mode "${MODE}" &
WL_PID=$!
sleep 0.1
pidin -F "%a %b %N %p %J %B" > "${OUT_DIR}/pidin.txt" || true

wait "${WL_PID}" || true
wait "${TL_PID}" || true

# Decode .kev into portable traceprinter text and dump slog2 ring buffer
traceprinter -f "${OUT_DIR}/trace.kev" -o "${OUT_DIR}/trace.txt"
slog2info > "${OUT_DIR}/slog2.log"

echo "[qnx-target] Bundle ready: ${OUT_DIR}"
ls -lh "${OUT_DIR}"
