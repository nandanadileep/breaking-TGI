import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .client import RequestResult

RESULTS_ROOT = Path(__file__).resolve().parents[1] / "results"


def run_dir(experiment: str) -> Path:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H%M%S")
    d = RESULTS_ROOT / experiment / f"run-{ts}"
    os.makedirs(d, exist_ok=True)
    return d


def write_results(results: list[RequestResult], experiment: str) -> Path:
    out = run_dir(experiment)

    # raw JSONL
    raw_path = out / "raw.jsonl"
    with open(raw_path, "w") as f:
        for r in results:
            f.write(json.dumps(r.to_dict()) + "\n")

    # summary
    summary = compute_summary(results)
    summary_path = out / "summary.json"
    with open(summary_path, "w") as f:
        json.dump(summary, f, indent=2)

    return out


def compute_summary(results: list[RequestResult]) -> dict:
    completed = [r for r in results if r.total_time is not None and r.error is None]
    errored = [r for r in results if r.error is not None]
    disconnected = [r for r in results if r.disconnected]

    if not completed:
        return {
            "total_requests": len(results),
            "completed": 0,
            "errors": len(errored),
            "disconnected": len(disconnected),
            "error_messages": {},
        }

    sorted_times = sorted(r.total_time for r in completed)
    sorted_ttft = sorted(r.time_to_first_token for r in completed if r.time_to_first_token)

    def percentile(data: list[float], p: float) -> float:
        if not data:
            return 0.0
        k = (len(data) - 1) * p
        f = int(k)
        c = k - f
        if f + 1 >= len(data):
            return data[f]
        return data[f] + c * (data[f + 1] - data[f])

    error_counts: dict[str, int] = {}
    for e in errored:
        msg = (e.error or "unknown")[:60]
        error_counts[msg] = error_counts.get(msg, 0) + 1

    total_tokens = sum(r.output_tokens for r in completed)
    wall_clock = max(r.end_time or 0 for r in completed) - min(r.start_time for r in completed)
    throughput = total_tokens / wall_clock if wall_clock > 0 else 0

    return {
        "total_requests": len(results),
        "completed": len(completed),
        "errors": len(errored),
        "disconnected": len(disconnected),
        "error_messages": error_counts,
        "total_time_seconds": round(wall_clock, 4),
        "total_output_tokens": total_tokens,
        "throughput_tok_s": round(throughput, 2),
        "latency_s": {
            "p50": round(percentile(sorted_times, 0.5), 4),
            "p95": round(percentile(sorted_times, 0.95), 4),
            "p99": round(percentile(sorted_times, 0.99), 4),
            "min": round(sorted_times[0], 4),
            "max": round(sorted_times[-1], 4),
        },
        "ttft_s": {
            "p50": round(percentile(sorted_ttft, 0.5), 4),
            "p95": round(percentile(sorted_ttft, 0.95), 4),
            "p99": round(percentile(sorted_ttft, 0.99), 4),
            "min": round(sorted_ttft[0], 4) if sorted_ttft else None,
            "max": round(sorted_ttft[-1], 4) if sorted_ttft else None,
        },
    }
