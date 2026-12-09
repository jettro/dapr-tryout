"""Opt-in, filesystem-only faults for the disposable chapter 4 lab."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import HTTPException

from ccm_kubernetes.settings import Settings

LAB_DIRECTORY = Path("/tmp/ccm-lab")
logger = logging.getLogger("ccm.kubernetes.lab")


def check_probe(settings: Settings, marker: str) -> None:
    if settings.enable_lab_controls and (LAB_DIRECTORY / marker).exists():
        raise HTTPException(status_code=503, detail=f"Controlled lab fault: {marker}")


async def watch_crash() -> None:
    while True:
        if (LAB_DIRECTORY / "crash").exists():
            logger.error("Controlled lab crash: exiting immediately without request draining")
            os._exit(1)  # Deliberately skip finally blocks and application shutdown.
        await asyncio.sleep(0.2)


@asynccontextmanager
async def lab_session(settings: Settings):
    if not settings.enable_lab_controls:
        yield
        return
    LAB_DIRECTORY.mkdir(parents=True, exist_ok=True)
    # emptyDir survives container restarts. Clear faults on each process start,
    # otherwise a liveness experiment would create an unintended restart loop.
    for marker in ("unready", "unhealthy", "crash"):
        (LAB_DIRECTORY / marker).unlink(missing_ok=True)
    task = asyncio.create_task(watch_crash())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
