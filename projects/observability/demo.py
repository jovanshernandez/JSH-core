"""Replay synthetic checkout telemetry and evaluate a dual-window SLO alert."""

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from math import ceil

LATENCY_MS = 500
BUDGET = Fraction(1, 1000)
PAGE_BURN = Fraction("14.4")
PAGE_FRACTION = PAGE_BURN * BUDGET
REQUESTS_PER_MINUTE = 100
WINDOWS = (5, 60)
SCENARIOS = ("healthy", "incident", "recovered")


@dataclass(frozen=True)
class Span:
    dependency: str
    elapsed_ms: int
    status: int


@dataclass(frozen=True)
class Checkout:
    trace_id: str
    second: int
    status: int
    elapsed_ms: int
    spans: tuple[Span, ...]

    @property
    def outcome(self):
        if not 200 <= self.status < 300:
            return "error"
        return "slow" if self.elapsed_ms > LATENCY_MS else "good"


def replay(scenario):
    """Generate one hour at 100 checkouts per minute with sequential calls."""
    if scenario not in SCENARIOS:
        raise ValueError("Unknown replay")
    start = {"healthy": 60, "incident": 55, "recovered": 50}[scenario]
    for minute in range(60):
        for i in range(REQUESTS_PER_MINUTE):
            affected = start <= minute < start + 5 and i % 5 == 0
            timeout = affected and i % 10 == 0
            spans = (
                Span("inventory", 25 + i % 17, 200),
                Span("payment", 1100 if timeout else 680 if affected else 70 + i, 504 if timeout else 200),
            )
            trace = hashlib.sha256(f"{scenario}-{minute}-{i}".encode()).hexdigest()[:32]
            yield Checkout(
                trace, 60 * minute + i * 60 // REQUESTS_PER_MINUTE, 504 if timeout else 200,
                35 + sum(s.elapsed_ms for s in spans), spans,
            )


def window(events, end, minutes):
    rows = [r for r in events if end - minutes * 60 <= r.second < end]
    counts = Counter(r.outcome for r in rows)
    bad = counts["slow"] + counts["error"]
    return {
        "requests": len(rows),
        "errors": counts["error"],
        "slow_successes": counts["slow"],
        "bad": bad,
        "burn": float(Fraction(bad, len(rows)) / BUDGET) if rows else None,
        "p95_ms": sorted(r.elapsed_ms for r in rows)[ceil(len(rows) * .95) - 1] if rows else None,
    }


def reaches_threshold(bad, requests):
    """Compare count ratios exactly, including the boundary of 9 bad per 625."""
    return requests > 0 and bad * PAGE_FRACTION.denominator >= requests * PAGE_FRACTION.numerator


def public_trace(row):
    """Only export the diagnostic fields, even if telemetry grows new fields."""
    return {
        "trace_id": row.trace_id,
        "second": row.second,
        "status": row.status,
        "elapsed_ms": row.elapsed_ms,
        "spans": [
            {"dependency": s.dependency, "elapsed_ms": s.elapsed_ms, "status": s.status}
            for s in row.spans
        ],
    }


def investigate(events):
    """Rank suspect dependencies by affected requests with an error or slow span."""
    candidates = Counter()
    examples = {}
    for request in events:
        if request.outcome == "good":
            continue
        suspects = {s.dependency for s in request.spans
                    if s.elapsed_ms > LATENCY_MS or not 200 <= s.status < 300}
        candidates.update(sorted(suspects))
        for name in suspects:
            examples.setdefault(name, request)
    if not candidates:
        return None
    name, count = candidates.most_common(1)[0]
    return {"dependency": name, "affected_requests": count, "example": public_trace(examples[name])}


def analyze(events, end=3600):
    rows = list(events)
    if len({r.trace_id for r in rows}) != len(rows):
        raise ValueError("Expected one root event per trace")
    stats = {f"{m}m": window(rows, end, m) for m in WINDOWS}
    buckets = Counter((end - 1 - r.second) // 60 for r in rows if end - 3600 <= r.second < end)
    if any(buckets[i] != REQUESTS_PER_MINUTE for i in range(60)):
        state = "unknown"
    elif all(reaches_threshold(w["bad"], w["requests"]) for w in stats.values()):
        state = "page"
    else:
        state = "quiet"
    return {
        "state": state,
        "windows": stats,
        "evidence": investigate(r for r in rows if end - 300 <= r.second < end),
    }


def prometheus(report):
    """Snapshot gauges, with trace IDs deliberately excluded from labels."""
    for key in ("requests", "errors", "slow_successes", "bad", "burn", "p95_ms"):
        metric = "checkout_" + key
        yield f"# TYPE {metric} gauge"
        for label, values in report["windows"].items():
            value = values[key]
            if value is not None:
                yield f'{metric}{{window="{label}"}} {value}'
    yield "# TYPE checkout_alert_state gauge"
    for state in ("page", "unknown", "quiet"):
        yield f'checkout_alert_state{{state="{state}"}} {int(report["state"] == state)}'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="incident")
    parser.add_argument("--format", choices=("json", "prometheus", "traces"), default="json")
    args = parser.parse_args()
    if args.format == "traces":
        for row in replay(args.scenario):
            print(json.dumps(public_trace(row)))
        return
    report = analyze(replay(args.scenario))
    if args.format == "prometheus":
        print("\n".join(prometheus(report)))
        return
    expected = "page" if args.scenario == "incident" else "quiet"
    ok = report["state"] == expected
    if expected == "page":
        ok = ok and (report["evidence"] or {}).get("dependency") == "payment"
    print(json.dumps({"scenario": args.scenario, "passed": ok, **report}, indent=2))
    if not ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
