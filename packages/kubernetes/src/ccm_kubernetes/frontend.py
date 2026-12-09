"""Reuse the HTMX views; replace Dapr invocation with an explicit HTTP boundary."""

from contextlib import asynccontextmanager
from importlib import resources
from pathlib import Path

import httpx
from ccm_common.models import Case, CaseChannel, CaseCreate
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ccm_kubernetes.lab import check_probe, lab_session
from ccm_kubernetes.settings import Settings
from ccm_kubernetes.web import configure_app


def create_app(
    settings: Settings | None = None, *, case_client: httpx.Client | None = None,
) -> FastAPI:
    settings = settings or Settings()
    client = case_client if case_client is not None else httpx.Client(
        base_url=settings.case_service_url, timeout=settings.frontend_timeout_seconds,
    )
    assets = Path(str(resources.files("ccm_frontend")))
    templates = Jinja2Templates(directory=str(assets / "templates"))
    templates.env.globals.update(
        runtime_label=f"Kubernetes tutorial · {settings.build_label} — direct HTTP",
        show_mail_ingestion=False,
        tutorial_mode=True,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            async with lab_session(settings):
                yield
        finally:
            if case_client is None:
                client.close()

    app = FastAPI(title="tutorial-frontend", lifespan=lifespan)
    configure_app(app, settings)
    app.mount("/static", StaticFiles(directory=str(assets / "static")), name="static")

    def render(request: Request, name: str, *, error: str | None = None, status: int = 200):
        cases = []
        try:
            response = client.get("/cases", headers={"X-Request-ID": request.state.request_id})
            response.raise_for_status()
            cases = [Case.model_validate(item) for item in response.json()]
        except httpx.HTTPError:
            error = error or "Case service is unavailable. Your cases may still exist."
            status = 502
        return templates.TemplateResponse(
            request, name, {"cases": cases, "error": error}, status_code=status,
        )

    @app.get("/health/ready", include_in_schema=False)
    def ready() -> dict[str, str]:
        # The UI can render a useful error when its backend is unavailable.
        check_probe(settings, "unready")
        return {"status": "ready"}

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        return render(request, "index.html")

    @app.get("/cases", response_class=HTMLResponse)
    def rows(request: Request):
        return render(request, "_rows.html")

    @app.post("/cases", response_class=HTMLResponse)
    def submit(
        request: Request, subject: str = Form(..., min_length=1, max_length=200),
        body: str = Form("", max_length=10000), reporter: str = Form("", max_length=200),
    ):
        payload = CaseCreate(
            subject=subject, body=body, reporter=reporter or None, channel=CaseChannel.FRONTEND,
        )
        try:
            response = client.post(
                "/cases", json=payload.model_dump(mode="json"),
                headers={"X-Request-ID": request.state.request_id},
            )
            response.raise_for_status()
        except httpx.HTTPError:
            return render(
                request, "_rows.html", status=502,
                error="Submission did not complete. Check the case list before submitting again.",
            )
        return render(request, "_rows.html")

    @app.get("/cases/{case_id}", response_class=HTMLResponse)
    def detail(request: Request, case_id: str):
        try:
            response = client.get(
                f"/cases/{case_id}", headers={"X-Request-ID": request.state.request_id},
            )
            if response.status_code == 404:
                raise HTTPException(status_code=404, detail="Case not found")
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail="Case service unavailable") from exc
        return templates.TemplateResponse(
            request, "detail.html",
            {"case": Case.model_validate(response.json()), "case_id": case_id},
        )

    return app
