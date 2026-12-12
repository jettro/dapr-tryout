# Kubernetes tutorial project guide

This package contains the case management application used throughout the
Kubernetes tutorial. This guide maps the code and deployment files; the full
walkthrough is maintained in the `coenradie_com` website repository under
`content/tutorials/kubernetes-introduction/`. See the
[tutorial source reference](../../docs/kubernetes/02-case-management-baseline.md)
for the baseline chapter and website preview instructions.

The [root README](../../README.md) describes the original Dapr demo. Both
applications share a uv workspace and container image. The tutorial runs three
FastAPI services with direct HTTP calls and Redis, without a Dapr runtime,
OpenAI key, mail ingestion or durable workflow.

## Application flow

```text
Browser → frontend → cases → triage
                       ↕
                     Redis
```

The frontend renders the case list and submits cases to the cases API. That API
saves a case as `triaging` in Redis, calls triage synchronously, then saves the
result as `resolved` or `routed`. Triage uses simple keyword rules: billing
terms select the billing team; urgent requests and refunds require human review.

Redis makes records available across cases replicas. Processing still runs
inside the HTTP request: a triage error or timeout saves a `failed` case and
returns HTTP 502, with no automatic retry. An interrupted process can leave a
case in `triaging`; there is no workflow recovery. The baseline Redis is
disposable; persistence is introduced in the storage chapter.

## Code layout

All paths in this table are relative to this package's
[`src/ccm_kubernetes/`](src/ccm_kubernetes/) directory.

| File | Responsibility |
| --- | --- |
| [runtime.py](src/ccm_kubernetes/runtime.py) | Starts Uvicorn for the three `ccm-k8s-*` commands, with one worker per service process. |
| [frontend.py](src/ccm_kubernetes/frontend.py) | Browser routes, HTML rendering and HTTP calls to cases. Reuses templates and static assets from `ccm_frontend`. |
| [cases.py](src/ccm_kubernetes/cases.py) | Case creation, listing and lookup; coordinates persistence and synchronous triage. Start here to follow a submitted case. |
| [triage.py](src/ccm_kubernetes/triage.py) | Deterministic classification and configurable delay/failure controls. |
| [repository.py](src/ccm_kubernetes/repository.py) | Direct Redis access: one hash field per case, with JSON values. Listing is intended for a small teaching workload. |
| [settings.py](src/ccm_kubernetes/settings.py) | Validated `K8S_*` environment settings for service URLs, Redis, timeouts, build identity and lab controls. |
| [web.py](src/ccm_kubernetes/web.py) | Shared liveness endpoint, metrics endpoint, request correlation, build/instance response headers and structured logs. |
| [metrics.py](src/ccm_kubernetes/metrics.py) | Per-process Prometheus request counters, latency histograms and in-progress requests. Case outcome counters live in `cases.py`. |
| [lab.py](src/ccm_kubernetes/lab.py) | Opt-in filesystem fault markers for readiness, liveness and process crashes. |
| [pressure.py](src/ccm_kubernetes/pressure.py) | Bounded CPU work and startup memory allocation for resource experiments. |

Shared case models live in
[`packages/common/src/ccm_common/models.py`](../common/src/ccm_common/models.py).
The reused UI assets live in
[`packages/frontend/src/ccm_frontend/`](../frontend/src/ccm_frontend/).
The tutorial supplies its own frontend HTTP client and service entry points;
the other application packages implement the Dapr demo.

Each tutorial service exposes `/healthz` (liveness), `/health/ready` (readiness)
and `/metrics`. Cases readiness checks Redis; liveness remains process-local.
Readiness routes are defined in the individual service modules.

## Repository layout and tutorial stages

The deployment files and scripts live at the repository root, alongside this
package. Run commands from that root. The tutorial normally uses namespace
`ccm-kubernetes`; the Dapr demo defaults to `case-management`.

| Location | Role / tutorial stage |
| --- | --- |
| [compose.kubernetes.yaml](../../compose.kubernetes.yaml) | Local baseline: frontend, cases, triage and disposable Redis. |
| [compose.monitoring.yaml](../../compose.monitoring.yaml) | Compose override adding Prometheus and Grafana. |
| [docker/Dockerfile](../../docker/Dockerfile) | Shared workspace image. Its command selects a service: `ccm-k8s-frontend`, `ccm-k8s-cases` or `ccm-k8s-triage`. |
| [deploy/kubernetes/](../../deploy/kubernetes/) | Chapter 2 baseline: namespace, runtime ConfigMap, Deployments and Services. |
| [deploy/monitoring/](../../deploy/monitoring/) | Chapter 3: baseline plus Prometheus, Grafana, discovery permissions and a provisioned dashboard. Also holds Compose monitoring configuration. |
| [deploy/failures/](../../deploy/failures/) | Chapter 4: monitoring plus lab client, fault controls and a shutdown hook. |
| [deploy/client/](../../deploy/client/) | Reusable in-cluster `lab-client` Pod for requests and inspection. |
| [deploy/storage/](../../deploy/storage/) | Chapter 5: monitoring and client plus Redis AOF persistence and a 1 GiB PVC. |
| [deploy/gateway/](../../deploy/gateway/) | Chapter 6: separate GatewayClass plus HTTP/HTTPS edge resources. |
| [charts/kubernetes-tutorial/](../../charts/kubernetes-tutorial/) | Chapter 7 onward: Helm owns the three application Deployments, Services and runtime ConfigMap; optional HPAs are added for chapter 8. |
| [deploy/releases/](../../deploy/releases/) | Chapter 7 Helm values for identifiable builds, a failed frontend image rollout and rollback. |
| [deploy/resources/](../../deploy/resources/) | Chapter 8 Helm value profiles for CPU, memory, replicas, delay and HPA exercises. Only `client/` is a Kustomize overlay. |
| [deploy/security/](../../deploy/security/) | Chapter 9 Kustomize exercises: a configuration inspector and NetworkPolicies. |

These directories represent stages and exercises, so follow the relevant
chapter rather than applying the whole `deploy/` tree. In particular:

- `monitoring` includes the baseline; `failures` and `storage` each include
  monitoring and the client. Storage reuses the chapter 3 application image and
  chapter 4 client image, without enabling the failure overlay's controls.
- Gateway overlays contain edge resources only, preserving the storage setup.
  The chapter requires a compatible Envoy Gateway controller and the separate
  GatewayClass. HTTPS also requires a locally generated `cases-local-tls` Secret.
- The Helm chapter deliberately adopts existing application objects using
  Helm 4. After that handover, use Helm for application changes. Redis/PVC,
  monitoring and Gateway resources remain outside the chart; reapplying earlier
  full-stack overlays can overwrite application settings.
- Resource exercises use the `ccm:kubernetes-v6` image and chart 0.2.0. HPA
  needs Metrics Server; the network policy exercise needs a cluster that
  enforces NetworkPolicy. Use the chapter's image tags and ordered steps.

The original [`charts/case-management/`](../../charts/case-management/),
[`dapr/`](../../dapr/) and `make deploy` belong to the Dapr demo.

## Run locally

With Docker and Compose available, run from the repository root:

```bash
make tutorial-up
```

Open the frontend at <http://localhost:8080>, the cases API at
<http://localhost:8081/docs> and the triage API at <http://localhost:8082/docs>.
All three services listen on port 8000 inside their containers.

For the instrumented stack, use `make monitoring-up`. Prometheus is at
<http://localhost:9090> and the Grafana dashboard is at
<http://localhost:3000/d/ccm-observe>. This uses the same application service
names and ports as the baseline.

Stop the stack with `make tutorial-down`, or `make monitoring-down` when using
the monitoring override. These targets remove disposable state. For Kubernetes
deployment, image builds and chapter-specific cleanup, follow the walkthrough.
Full-stack namespace deletion also removes the storage chapter's PVC; the PV
reclaim policy determines what happens to backing storage.

## Helpers and checks

| File | Purpose |
| --- | --- |
| [scripts/tutorial-traffic.py](../../scripts/tutorial-traffic.py) | Bounded case submissions with request IDs, outcomes and latency reporting. Supports concurrency and a duration limit. Defaults to the local cases API on port 8081. |
| [scripts/tutorial-records.py](../../scripts/tutorial-records.py) | GET-only record inspection by exact subject, optionally waiting for a status or absence. |
| [scripts/tutorial-read-cases.sh](../../scripts/tutorial-read-cases.sh) | Runs the checkout's record reader inside `lab-client`, avoiding stale copies in older images. Example: `sh scripts/tutorial-read-cases.sh SUBJECT`. |
| [scripts/tutorial-storage-reset.sh](../../scripts/tutorial-storage-reset.sh) | Used by `make storage-reset CONTEXT=orbstack` (choose your context). Deletes the entire tutorial namespace and its data, then recreates chapter 5's disposable baseline. |

For Python development, use Python 3.12 and uv from the repository root:

```bash
uv sync
make lint
make tutorial-test
```

`make tutorial-test` runs the whole pytest suite, including the original Dapr
tests. For orientation, tutorial coverage lives in
[`tests/test_kubernetes_baseline.py`](../../tests/test_kubernetes_baseline.py),
[`tests/test_kubernetes_lab.py`](../../tests/test_kubernetes_lab.py),
[`tests/test_resource_lab.py`](../../tests/test_resource_lab.py),
[`tests/test_tutorial_traffic.py`](../../tests/test_tutorial_traffic.py) and
[`tests/test_tutorial_records.py`](../../tests/test_tutorial_records.py).
