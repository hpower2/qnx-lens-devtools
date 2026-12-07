"""Before/after regression diff engine for QNX 8.0 diagnostic bundles."""

from __future__ import annotations

from typing import Any, Dict

from qnx_lens.models import AuditReport


def diff_reports(baseline: AuditReport, candidate: AuditReport) -> Dict[str, Any]:
    """Compare baseline and candidate QNX 8.0 AuditReports for CI/CD regression gating."""
    base_max_dispatch = max((t.dispatch_max_us for t in baseline.thread_stats), default=0.0)
    cand_max_dispatch = max((t.dispatch_max_us for t in candidate.thread_stats), default=0.0)

    base_p99 = max((t.dispatch_p99_us for t in baseline.thread_stats), default=0.0)
    cand_p99 = max((t.dispatch_p99_us for t in candidate.thread_stats), default=0.0)

    base_inv_us = sum(i.duration_us for i in baseline.priority_inversions)
    cand_inv_us = sum(i.duration_us for i in candidate.priority_inversions)

    base_isr_max = max((i.max_us for i in baseline.isr_stats), default=0.0)
    cand_isr_max = max((i.max_us for i in candidate.isr_stats), default=0.0)

    base_ipc_max = max((b.max_us for b in baseline.ipc_bottlenecks), default=0.0)
    cand_ipc_max = max((b.max_us for b in candidate.ipc_bottlenecks), default=0.0)

    score_delta = candidate.health_score - baseline.health_score
    regressed = (
        score_delta < 0
        or len(candidate.priority_inversions) > len(baseline.priority_inversions)
        or (cand_p99 > base_p99 * 1.25 and cand_p99 > candidate.thresholds.max_dispatch_us)
    )

    verdict = "REGRESSION" if regressed else ("IMPROVED" if score_delta > 0 else "STABLE")

    return {
        "verdict": verdict,
        "baseline_path": baseline.bundle_path,
        "candidate_path": candidate.bundle_path,
        "health_score": {
            "baseline": baseline.health_score,
            "candidate": candidate.health_score,
            "delta": score_delta,
        },
        "priority_inversions": {
            "baseline_count": len(baseline.priority_inversions),
            "candidate_count": len(candidate.priority_inversions),
            "baseline_total_us": round(base_inv_us, 3),
            "candidate_total_us": round(cand_inv_us, 3),
            "delta_us": round(cand_inv_us - base_inv_us, 3),
        },
        "worst_dispatch_p99_us": {
            "baseline": round(base_p99, 3),
            "candidate": round(cand_p99, 3),
            "delta_us": round(cand_p99 - base_p99, 3),
        },
        "worst_dispatch_max_us": {
            "baseline": round(base_max_dispatch, 3),
            "candidate": round(cand_max_dispatch, 3),
            "delta_us": round(cand_max_dispatch - base_max_dispatch, 3),
        },
        "worst_isr_max_us": {
            "baseline": round(base_isr_max, 3),
            "candidate": round(cand_isr_max, 3),
            "delta_us": round(cand_isr_max - base_isr_max, 3),
        },
        "worst_ipc_max_us": {
            "baseline": round(base_ipc_max, 3),
            "candidate": round(cand_ipc_max, 3),
            "delta_us": round(cand_ipc_max - base_ipc_max, 3),
        },
    }
