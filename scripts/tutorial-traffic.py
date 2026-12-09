#!/usr/bin/env python3
"""Bounded, closed-loop case requests for the tutorial. No automatic retries."""

import argparse
import json
import math
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from http.client import HTTPException
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from uuid import uuid4

SUBJECTS = (
    "Cannot reset password", "Invoice question", "Refund for duplicate payment", "Urgent outage",
)


def send_case(base_url: str, subject: str, request_id: str, timeout: float) -> dict:
    payload = json.dumps({"subject": subject, "body": "Synthetic tutorial traffic"}).encode()
    request = Request(
        base_url.rstrip("/") + "/cases", data=payload, method="POST",
        headers={"Content-Type": "application/json", "X-Request-ID": request_id},
    )
    started = time.monotonic()
    body = {}
    try:
        with urlopen(request, timeout=timeout) as response:
            status = response.status
            body = json.load(response)
    except HTTPError as exc:
        status = exc.code
        try:
            body = json.loads(exc.read())
        except (ValueError, UnicodeDecodeError):
            pass
        finally:
            exc.close()
    except (URLError, TimeoutError, OSError, HTTPException):
        status = "network_error"
    case_id = None
    outcome = None
    if isinstance(body, dict):
        case_id = body.get("case_id")
        outcome = body.get("status")
        if not case_id and isinstance(body.get("detail"), dict):
            case_id = body["detail"].get("case_id")
    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "request_id": request_id, "http_status": status, "case_id": case_id,
        "case_status": outcome,
        "round_trip_ms": round((time.monotonic() - started) * 1000, 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8081")
    parser.add_argument("--requests", type=int, default=90)
    parser.add_argument("--interval", type=float, default=0.5)
    parser.add_argument("--timeout", type=float, default=12)
    parser.add_argument("--request-prefix", default="observe")
    parser.add_argument("--subject", help="Use one subject instead of cycling subjects")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--duration", type=float, help="Stop starting requests after these seconds")
    args = parser.parse_args()
    if not 1 <= args.requests <= 10000:
        parser.error("--requests must be between 1 and 10000")
    if not math.isfinite(args.interval) or args.interval < 0:
        parser.error("--interval must be a finite non-negative number")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be a finite positive number")
    if urlparse(args.base_url).scheme not in {"http", "https"}:
        parser.error("--base-url must use http or https")
    if not 1 <= args.concurrency <= 16:
        parser.error("--concurrency must be between 1 and 16")
    if args.duration is not None and (
        not math.isfinite(args.duration) or not 0 < args.duration <= 600
    ):
        parser.error("--duration must be finite, positive and at most 600 seconds")
    statuses = Counter()
    timings = []
    lock = Lock()
    next_index = 0
    started = time.monotonic()
    deadline = started + args.duration if args.duration is not None else math.inf
    run_prefix = f"{args.request_prefix}-{uuid4().hex[:8]}"

    def worker():
        nonlocal next_index
        while True:
            with lock:
                if next_index >= args.requests or time.monotonic() >= deadline:
                    return
                index = next_index
                next_index += 1
            result = send_case(
                args.base_url, args.subject or SUBJECTS[index % len(SUBJECTS)],
                f"{run_prefix}-{index + 1:04d}", args.timeout,
            )
            with lock:
                statuses[str(result["http_status"])] += 1
                timings.append(result["round_trip_ms"])
                print(json.dumps(result), flush=True)
                more = next_index < args.requests
            if more:
                time.sleep(min(args.interval, max(0, deadline - time.monotonic())))

    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        futures = [executor.submit(worker) for _ in range(args.concurrency)]
        for future in futures:
            future.result()
    elapsed = time.monotonic() - started
    timings.sort()
    print(json.dumps({
        "summary": dict(statuses), "completed": len(timings),
        "elapsed_seconds": round(elapsed, 3),
        "requests_per_second": round(len(timings) / elapsed, 3) if elapsed else 0,
        "mean_ms": round(sum(timings) / len(timings), 2) if timings else None,
        "p95_ms": timings[math.ceil(0.95 * len(timings)) - 1] if timings else None,
    }), flush=True)
    # Controlled-failure experiments intentionally produce a non-zero exit.
    return 0 if timings and all(status.startswith("2") for status in statuses) else 1


if __name__ == "__main__":
    raise SystemExit(main())
