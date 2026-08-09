"""Entrypoint that runs the mail ingestion service with uvicorn."""

from __future__ import annotations

import uvicorn
from ccm_common.settings import get_settings


def main() -> None:
    settings = get_settings()
    uvicorn.run(
        "ccm_mail_ingestion.app:app",
        host="0.0.0.0",  # noqa: S104 - container service binds to all interfaces
        port=settings.app_port,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
