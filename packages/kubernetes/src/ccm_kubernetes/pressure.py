"""Bounded teaching workloads, disabled by default; no new public endpoints."""

import hashlib


def cpu_work(iterations: int) -> None:
    if iterations:
        # Fixed work, not a wall-clock busy loop. This C implementation can
        # release the GIL, unlike a simple Python loop in the request threads.
        hashlib.pbkdf2_hmac("sha256", b"tutorial-work", b"fixed-lab-salt", iterations)


def resident_memory(mib: int) -> bytearray:
    block = bytearray(mib * 1024 * 1024)
    # Touch pages: a zero-filled virtual allocation alone need not become RSS.
    for offset in range(0, len(block), 4096):
        block[offset] = 1
    return block
