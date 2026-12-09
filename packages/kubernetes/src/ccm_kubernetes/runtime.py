"""Three entry points, one version-aligned image; no Dapr process is started."""

import logging

import uvicorn

from ccm_kubernetes.settings import Settings


def run(module: str) -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    uvicorn.run(
        f"ccm_kubernetes.{module}:create_app", factory=True,
        host="0.0.0.0", port=Settings().port, log_level="info",
        workers=1,  # Scale Pods; each metrics endpoint describes one Python process.
        timeout_graceful_shutdown=15,
        access_log=False,  # Structured application logs already record business requests.
    )


def frontend() -> None:
    run("frontend")


def cases() -> None:
    run("cases")


def triage() -> None:
    run("triage")
