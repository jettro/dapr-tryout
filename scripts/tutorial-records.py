#!/usr/bin/env python3
"""Read case records, optionally waiting for an exact subject/status in the lab."""

import argparse
import json
import time
from urllib.error import URLError
from urllib.request import urlopen


def find_cases(base_url: str, subject: str) -> list[dict]:
    with urlopen(base_url.rstrip("/") + "/cases", timeout=2) as response:
        return [case for case in json.load(response) if case["subject"] == subject]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://cases:8000")
    parser.add_argument("--subject", required=True)
    parser.add_argument("--wait-for", choices=("triaging", "resolved", "routed", "failed"))
    parser.add_argument("--timeout", type=int, default=20, choices=range(1, 121), metavar="1..120")
    args = parser.parse_args()
    deadline = time.monotonic() + args.timeout
    while True:
        try:
            records = find_cases(args.base_url, args.subject)
            if not args.wait_for or any(c["status"] == args.wait_for for c in records):
                print(json.dumps(records), flush=True)
                return 0
        except (URLError, TimeoutError, OSError):
            if not args.wait_for:
                raise
        if time.monotonic() >= deadline:
            parser.exit(1, "Timed out waiting for the requested case status\n")
        time.sleep(0.1)


if __name__ == "__main__":
    raise SystemExit(main())
