"""Compare two normalized feeds offline, estimate a polling budget or check replay."""
import argparse
import csv
import json


def positive(value):
    n = int(value)
    if not 1 <= n <= 10**15:
        raise ValueError("expected a positive integer")
    return n


def ceil_div(n, d):
    return (n + d - 1) // d


def budget(tokens, seconds, days, batch, cap):
    if not 1 <= batch <= 100:
        raise ValueError("batch size must be 1 to 100")
    rounds = ceil_div(days * 86400, seconds)
    calls = ceil_div(tokens, batch)
    max_rounds = cap // calls
    return dict(calls_per_refresh=calls, individual_requests=tokens * rounds,
                batched_requests=rounds * calls, remaining=cap - rounds * calls,
                min_interval_seconds=ceil_div(days * 86400, max_rounds) if max_rounds else None)


def replay(checkpoint, head, window):
    if not 0 <= checkpoint <= head:
        raise ValueError("checkpoint must be between zero and head")
    gap = head - checkpoint
    return dict(slot_distance=gap, outside_window=max(0, gap - window),
                headroom=window - gap, on_boundary=gap == window)


def read_feed(path):
    times = {}
    repeated = 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        if rows.fieldnames != ["event_id", "received_ms"]:
            raise ValueError("expected only event_id,received_ms")
        for row in rows:
            key = (row.get("event_id") or "").strip()
            ms = (row.get("received_ms") or "").strip()
            if not key or not ms.isascii() or not ms.isdigit() or None in row:
                raise ValueError(f"invalid row at line {rows.line_num}")
            stamp = int(ms)
            if key in times:
                repeated += 1
                times[key] = min(stamp, times[key])
            else:
                times[key] = stamp
    if not times:
        raise ValueError("empty capture")
    return times, repeated


def compare(reference, candidate):
    a, da = read_feed(reference)
    b, db = read_feed(candidate)
    delta = sorted(b[k] - v for k, v in a.items() if k in b)
    n = len(delta)
    def quantile(percent):
        return delta[ceil_div(n * percent, 100) - 1] if n else None
    return dict(reference_unique=len(a), candidate_unique=len(b), matched=n,
                reference_only=len(a) - n, candidate_only=len(b) - n,
                reference_duplicates=da, candidate_duplicates=db,
                coverage_pct=round(100 * n / len(a), 4),
                arrival_delta_ms_p50=quantile(50), arrival_delta_ms_p95=quantile(95))


def main():
    p = argparse.ArgumentParser(
        description=__doc__,
        epilog="Try the browser example: https://deepdivepoint-jpg.github.io/compare-crypto-data/?src=cli",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = p.add_subparsers(dest="action", required=True)
    c = sub.add_parser("compare", help="match two CSV captures")
    c.add_argument("reference")
    c.add_argument("candidate")
    c = sub.add_parser("budget", help="estimate polling calls")
    c.add_argument("tokens", type=positive)
    c.add_argument("seconds", type=positive)
    c.add_argument("--days", type=positive, default=30)
    c.add_argument("--batch", type=positive, default=100)
    c.add_argument("--cap", type=positive, default=200000)
    c = sub.add_parser("replay", help="check checkpoint distance in slots")
    c.add_argument("checkpoint", type=int)
    c.add_argument("head", type=int)
    c.add_argument("--window", type=positive, default=10000)
    args = vars(p.parse_args())
    action = args.pop("action")
    try:
        print(json.dumps({"compare": compare, "budget": budget, "replay": replay}[action](**args), indent=2))
    except (OSError, ValueError, csv.Error) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
