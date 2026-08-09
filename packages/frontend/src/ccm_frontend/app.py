"""Frontend FastAPI app: HTMX server-rendered UI for cases."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

from ccm_common.logging import get_logger
from ccm_common.models import CaseChannel, CaseCreate
from ccm_common.web import add_health_routes
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ccm_frontend import client

logger = get_logger("ccm.frontend")

_pkg_root = Path(str(resources.files("ccm_frontend")))
templates = Jinja2Templates(directory=str(_pkg_root / "templates"))

app = FastAPI(title="Case Management - Frontend")
add_health_routes(app)
app.mount("/static", StaticFiles(directory=str(_pkg_root / "static")), name="static")


def _safe_list() -> list:
    try:
        return client.list_cases()
    except Exception as exc:  # noqa: BLE001 - render an empty list if backend is down
        logger.warning("Could not list cases: %s", exc)
        return []


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request, "index.html", {"cases": _safe_list()}
    )


@app.get("/cases", response_class=HTMLResponse)
def case_rows(request: Request) -> HTMLResponse:
    """HTMX partial: just the table rows, polled for live updates."""
    return templates.TemplateResponse(
        request, "_rows.html", {"cases": _safe_list()}
    )


@app.post("/cases", response_class=HTMLResponse)
def create_case(
    request: Request,
    subject: str = Form(...),
    body: str = Form(""),
    reporter: str = Form(""),
) -> HTMLResponse:
    payload = CaseCreate(
        subject=subject,
        body=body,
        channel=CaseChannel.FRONTEND,
        reporter=reporter or None,
    )
    try:
        client.create_case(payload)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not create case: %s", exc)
    return templates.TemplateResponse(
        request, "_rows.html", {"cases": _safe_list()}
    )


@app.get("/cases/{case_id}", response_class=HTMLResponse)
def case_detail(request: Request, case_id: str) -> HTMLResponse:
    case = None
    try:
        case = client.get_case(case_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not load case %s: %s", case_id, exc)
    return templates.TemplateResponse(
        request, "detail.html", {"case": case, "case_id": case_id}
    )
