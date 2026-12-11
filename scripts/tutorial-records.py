#!/usr/bin/env python3
"""Read case records, optionally waiting for an exact subject/status in the lab."""

import argparse
import json
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


def find_cases(base_url: str, subject: str) -> list[dict]:
    with urlopen(base_url.rstrip("/") + "/cases", timeout=2) as response:
        return [case for case in json.load(response) if case["subject"] == subject]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://cases:8000")
    parser.add_argument("--subject", required=True)
    parser.add_argument(
        "--wait-for", choices=("triaging", "resolved", "routed", "failed", "absent"),
    )
    parser.add_argument(
        "--timeout", type=int, default=20, choices=range(1, 121), metavar="1..120",
        help="Time budget for retrying transient GET failures or waiting for a status",
    )
    args = parser.parse_args()
    deadline = time.monotonic() + args.timeout
    last_error = None
    while True:
        try:
            records = find_cases(args.base_url, args.subject)
            last_error = None
            matched = not records if args.wait_for == "absent" else any(
                c["status"] == args.wait_for for c in records
            )
            if not args.wait_for or matched:
                print(json.dumps(records), flush=True)
                return 0
        except HTTPError as exc:
            if exc.code not in {408, 429, 500, 502, 503, 504}:
                parser.exit(1, f"Could not read cases: HTTP {exc.code}\n")
            last_error = str(exc)
        except (URLError, TimeoutError, OSError) as exc:
            last_error = str(exc)
        if time.monotonic() >= deadline:
            if last_error is not None:
                parser.exit(1, f"Timed out reading cases: {last_error}\n")
            if args.wait_for == "absent":
                parser.exit(1, "Timed out waiting for the case to be absent\n")
            parser.exit(1, "Timed out waiting for the requested case status\n")
        time.sleep(0.1)


if __name__ == "__main__":
    raise SystemExit(main())
