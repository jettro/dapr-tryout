"""Exercise the full HTTP flow and failure semantics without a cluster or OpenAI.

Redis is a protocol double here, not a Redis server. Compose/Kubernetes smoke
checks in the chapter are needed to verify real networking and storage.
"""

import json
import logging

import httpx
import pytest
from ccm_kubernetes.cases import create_app as cases_app
from ccm_kubernetes.frontend import create_app as frontend_app
from ccm_kubernetes.settings import Settings
from ccm_kubernetes.triage import create_app as triage_app
from ccm_kubernetes.web import configure_app
from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError


def bridge(client: TestClient) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        response = client.request(
            request.method, request.url.path, content=request.content,
            headers={"content-type": "application/json", **dict(request.headers)},
        )
        return httpx.Response(
            response.status_code, content=response.content, headers=response.headers,
        )

    return httpx.Client(transport=httpx.MockTransport(handle), base_url="http://testserver")


@pytest.mark.parametrize("subject,status,team", [
    ("Reset password", "resolved", "technical"),
    ("Invoice question", "resolved", "billing"),
    ("Refund please", "routed", "billing"),
    ("Urgent outage", "routed", "technical"),
])
def test_case_visible_through_another_replica(store, subject, status, team):
    with TestClient(triage_app()) as triage, bridge(triage) as upstream:
        with TestClient(cases_app(redis_client=store, triage_client=upstream)) as cases:
            response = cases.post(
                "/cases", json={"subject": subject}, headers={"X-Request-ID": "example-case"},
            )
            assert response.status_code == 201
            case = response.json()
            assert case["status"] == status
            assert case["assigned_team"] == team
            assert case["workflow_instance_id"] is None
            assert case["triage"]["tags"] == ["deterministic-tutorial"]
            assert response.headers["x-request-id"] == "example-case"
            with TestClient(cases_app(redis_client=store, triage_client=upstream)) as replica:
                assert replica.get(f'/cases/{case["case_id"]}').json() == case


def test_frontend_uses_http_and_reused_views_without_mail_or_dapr_claims(store, caplog):
    caplog.set_level(logging.INFO, logger="ccm.kubernetes")
    with TestClient(triage_app()) as triage, bridge(triage) as upstream:
        with TestClient(cases_app(redis_client=store, triage_client=upstream)) as cases:
            with (
                bridge(cases) as backend,
                TestClient(frontend_app(case_client=backend)) as frontend,
            ):
                response = frontend.post(
                    "/cases", data={"subject": "Invoice question"},
                    headers={"X-Request-ID": "full-request-flow"},
                )
                assert response.status_code == 200
                assert "Invoice question" in response.text
                case = cases.get("/cases").json()[0]
                assert case["channel"] == "frontend"
                page = frontend.get("/").text
                assert "direct HTTP" in page
                assert "powered by Dapr" not in page
                assert "cron ingestion" not in page
                detail = frontend.get(f'/cases/{case["case_id"]}')
                assert detail.status_code == 200
                assert "billing" in detail.text
    requests = [
        json.loads(record.message)
        for record in caplog.records if record.name == "ccm.kubernetes"
    ]
    correlated = {r["service"] for r in requests if r["request_id"] == "full-request-flow"}
    assert correlated == {"tutorial-frontend", "tutorial-cases", "tutorial-triage"}


@pytest.mark.parametrize("mode", ["unavailable", "timeout", "invalid-result"])
def test_triage_failure_is_not_accepted_as_success_and_not_retried(store, mode):
    requests = []

    def fail(request):
        requests.append(request)
        if mode == "timeout":
            raise httpx.ReadTimeout("Controlled timeout", request=request)
        if mode == "invalid-result":
            return httpx.Response(200, json={"wrong": "shape"})
        return httpx.Response(503)

    with httpx.Client(transport=httpx.MockTransport(fail), base_url="http://triage") as upstream:
        with TestClient(cases_app(redis_client=store, triage_client=upstream)) as cases:
            response = cases.post("/cases", json={"subject": "Example"})
            assert response.status_code == 502
            case_id = response.json()["detail"]["case_id"]
            saved = cases.get(f"/cases/{case_id}").json()
            assert saved["status"] == "failed"
            assert len(requests) == 1
            assert cases.get("/health/ready").status_code == 200


def test_shared_storage_keeps_distinct_cases(store):
    with TestClient(triage_app()) as triage, bridge(triage) as upstream:
        with TestClient(cases_app(redis_client=store, triage_client=upstream)) as cases:
            first = cases.post("/cases", json={"subject": "One"}).json()
            second = cases.post("/cases", json={"subject": "Two"}).json()
            assert {c["case_id"] for c in cases.get("/cases").json()} == {
                first["case_id"], second["case_id"],
            }
            assert cases.get("/cases/missing").status_code == 404
            assert cases.post("/cases", json={"subject": ""}).status_code == 422


def test_storage_failure_affects_readiness_but_not_liveness(store):
    store.ping.side_effect = RedisConnectionError("offline")
    store.hset.side_effect = RedisConnectionError("offline")
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as upstream:
        with TestClient(cases_app(redis_client=store, triage_client=upstream)) as cases:
            assert cases.get("/healthz").status_code == 200
            assert cases.get("/health/ready").status_code == 503
            assert cases.post("/cases", json={"subject": "Example"}).status_code == 503
            assert not store.hget.called


def test_frontend_preserves_backend_failure_as_visible_error():
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(503)),
        base_url="http://cases",
    ) as backend:
        with TestClient(frontend_app(case_client=backend)) as frontend:
            response = frontend.post("/cases", data={"subject": "Example"})
            assert response.status_code == 502
            assert "Submission did not complete" in response.text
            assert 'role="alert"' in response.text
            assert frontend.get("/").status_code == 502
            assert frontend.get("/health/ready").status_code == 200


def test_controls_and_settings_reject_invalid_values():
    with TestClient(triage_app(Settings(triage_fail=True))) as triage:
        assert triage.get("/healthz").status_code == 200
        assert triage.post("/triage", json={"subject": "Example"}).status_code == 503
    with pytest.raises(ValueError):
        Settings(triage_delay_seconds=-1)


def test_original_dapr_frontend_keeps_its_default_views(monkeypatch):
    from ccm_frontend import app as original

    monkeypatch.setattr(original.client, "list_cases", lambda: [])
    with TestClient(original.app) as frontend:
        page = frontend.get("/")
        assert page.status_code == 200
        assert "powered by Dapr" in page.text
        assert "cron ingestion" in page.text
        assert "direct HTTP" not in page.text


def test_metrics_exclude_probes_and_scrapes_and_use_separate_registries():
    app = triage_app()
    with TestClient(app) as triage:
        for path in ("/healthz", "/health/ready", "/metrics"):
            assert triage.get(path).status_code == 200
        assert app.state.metrics.registry.get_sample_value(
            "ccm_http_requests_total", {"method": "GET", "route": "/metrics", "status": "200"},
        ) is None
        assert triage.post("/triage", json={"subject": "Invoice"}).status_code == 200
        labels = {"method": "POST", "route": "/triage", "status": "200"}
        assert app.state.metrics.registry.get_sample_value("ccm_http_requests_total", labels) == 1
        assert app.state.metrics.registry.get_sample_value("ccm_http_requests_in_progress") == 0
        assert "ccm_http_request_duration_seconds_bucket" in triage.get("/metrics").text
    other = triage_app()
    assert other.state.metrics.registry.get_sample_value("ccm_http_requests_total", labels) is None


def test_metrics_report_case_outcomes_and_route_templates_without_record_ids(store):
    with TestClient(triage_app()) as triage, bridge(triage) as upstream:
        app = cases_app(redis_client=store, triage_client=upstream)
        with TestClient(app) as cases:
            resolved = cases.post("/cases", json={"subject": "Password reset"}).json()
            routed = cases.post("/cases", json={"subject": "Refund"}).json()
            cases.get(f'/cases/{resolved["case_id"]}')
            cases.get(f'/cases/{routed["case_id"]}')
            text = cases.get("/metrics").text
            assert resolved["case_id"] not in text and routed["case_id"] not in text
            registry = app.state.metrics.registry
            assert registry.get_sample_value(
                "ccm_http_requests_total",
                {"method": "GET", "route": "/cases/{case_id}", "status": "200"},
            ) == 2
            assert registry.get_sample_value(
                "ccm_cases_completed_total", {"outcome": "resolved"},
            ) == 1
            assert registry.get_sample_value(
                "ccm_cases_completed_total", {"outcome": "routed"},
            ) == 1
            assert registry.get_sample_value(
                "ccm_cases_completed_total", {"outcome": "failed"},
            ) == 0


def test_failed_case_increments_business_failure_after_the_record_is_saved(store):
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(503)), base_url="http://triage",
    ) as upstream:
        app = cases_app(redis_client=store, triage_client=upstream)
        with TestClient(app) as cases:
            response = cases.post("/cases", json={"subject": "Example"})
            assert response.status_code == 502
            saved = cases.get(f'/cases/{response.json()["detail"]["case_id"]}').json()
            assert saved["status"] == "failed"
            assert app.state.metrics.registry.get_sample_value(
                "ccm_cases_completed_total", {"outcome": "failed"},
            ) == 1


def test_unhandled_error_is_counted_and_does_not_leave_request_in_progress():
    app = FastAPI()
    metrics = configure_app(app)

    @app.get("/explode")
    def explode():
        raise RuntimeError("Unexpected application error")

    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/explode").status_code == 500
        assert metrics.registry.get_sample_value("ccm_http_requests_in_progress") == 0
        assert metrics.registry.get_sample_value(
            "ccm_http_requests_total", {"method": "GET", "route": "/explode", "status": "500"},
        ) == 1


def test_build_identity_is_visible_in_responses_and_correlated_logs(caplog):
    caplog.set_level(logging.INFO, logger="ccm.kubernetes")
    with TestClient(triage_app(Settings(build_label="build-b"))) as client:
        response = client.post("/triage", json={"subject": "Invoice"})
        assert response.headers["x-app-build"] == "build-b"
        log = next(json.loads(r.message) for r in caplog.records if r.name == "ccm.kubernetes")
        assert log["build"] == "build-b"
        assert log["request_id"] == response.headers["x-request-id"]
    with pytest.raises(ValueError):
        Settings(build_label="invalid\r\nheader")
