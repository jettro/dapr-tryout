# Dapr Case Management

A complete, runnable demo of a **case management system** built on
[Dapr](https://dapr.io) and deployed to Kubernetes (locally via
[OrbStack](https://orbstack.dev)). Cases arrive by **mail**, **API**, or the
**frontend**, an **agent** (OpenAI) triages them, and a **Dapr Workflow**
orchestrates the full lifecycle.

It is a single Python codebase managed as a **uv workspace** (one virtual
environment, multiple packages), packaged as one container image, and deployed
with a **Helm** umbrella chart.

---

## Architecture

```
                       ┌──────────────┐
   mail (cron binding) │ mail-ingestion│──┐
                       └──────────────┘  │  publish
   REST  ┌────────────┐                  │  case.intake
   ─────▶│ intake-api │──────────────────┤ (pub/sub)
         └────────────┘                  │
   HTMX  ┌────────────┐  service invoke  │
   ─────▶│  frontend  │──────────────────┘
         └─────┬──────┘  (also reads cases via invoke)
               │ invoke: GET /cases
               ▼
         ┌──────────────────────────────────────────────┐
         │                case-service                   │
         │  subscribe(case.intake) ─▶ start Dapr Workflow│
         │                                               │
         │  Workflow: persist ▶ triage ▶ route ▶ finalize│
         │     state store (Redis)   │ service invoke    │
         └───────────────────────────┼───────────────────┘
                                      ▼
                                ┌──────────┐
                                │  agent   │  OpenAI triage
                                └──────────┘
```

### Which Dapr building blocks, and why

| Building block            | Where                                   | Purpose |
|---------------------------|-----------------------------------------|---------|
| **Pub/Sub** (Redis)       | intake-api / mail-ingestion → case-service | Decouple intake channels from processing (`case.intake`, `case.updated`). |
| **Workflow** (actors)     | case-service                            | Durable orchestration of `persist → triage → route → finalize`, with retries. |
| **Service invocation**    | frontend → intake-api / case-service; workflow → agent | mTLS, retries, name resolution between pods. |
| **State management** (Redis) | case-service                         | Persist the `Case` aggregate; also backs the workflow (actorStateStore). |
| **Input binding** (cron)  | mail-ingestion                          | Scheduled `POST /mail-poll` that pulls mail into the pipeline. |
| **Secret store** (K8s)    | agent                                   | Read the OpenAI API key. |

## Components / pods

| Service          | Dapr app-id      | Description                                            |
|------------------|------------------|-------------------------------------------------------|
| `frontend`       | `frontend`       | FastAPI + HTMX UI to create/list/view cases.          |
| `intake-api`     | `intake-api`     | REST intake gateway; publishes intake events.         |
| `mail-ingestion` | `mail-ingestion` | Cron-driven ingestion of a mock mailbox.              |
| `case-service`   | `case-service`   | Dapr Workflow + subscription + query API.             |
| `agent`          | `agent`          | OpenAI-backed triage, called via service invocation.  |
| _redis_          | –                | Broker + state store (bundled by the chart).          |

## Repository layout

```
packages/
  common/          ccm_common  – models, settings, Dapr helpers (shared)
  agent/           ccm_agent   – OpenAI triage service
  api/             ccm_api     – intake REST gateway
  case_service/    ccm_case_service – workflow + query API
  frontend/        ccm_frontend – HTMX UI
  mail_ingestion/  ccm_mail_ingestion – cron mail ingestion
docker/Dockerfile  single image for all services (command selects the service)
dapr/              components + config + multi-app run file (local dev)
charts/case-management/  Helm umbrella chart
scripts/           build-image.sh, deploy.sh, dev.sh
```

---

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (Python 3.12)
- Docker (OrbStack) with Kubernetes enabled — context `orbstack`
- `kubectl`, `helm`
- Dapr installed in the cluster: `dapr init -k`
- An OpenAI API key: `export OPENAI_API_KEY=sk-...`

## Deploy to Kubernetes (OrbStack)

```bash
# 1. Build the image (available to the cluster directly on OrbStack)
make image                 # or: ./scripts/build-image.sh

# 2. Deploy. The script creates/updates a Kubernetes Secret without passing
#    the key through Helm values.
printf 'OpenAI API key (input is hidden; paste it and press Enter): '
IFS= read -r -s OPENAI_API_KEY
printf '\n'
export OPENAI_API_KEY
make deploy
unset OPENAI_API_KEY

# 3. Open the UI and API
open http://localhost:30080          # frontend
open http://localhost:30081/docs     # intake API (Swagger)
```

Submit a case via the API and watch the workflow drive it through
`received → triaging → triaged → routed → resolved`:

```bash
curl -X POST http://localhost:30081/cases \
  -H 'content-type: application/json' \
  -d '{"subject":"Cannot reset password","body":"The reset link returns a 500","reporter":"me@example.com"}'
```

The mail-ingestion service also seeds a few realistic emails automatically via
the cron binding.

Useful commands:

```bash
make pods                                   # list pods
make logs                                   # tail case-service logs
kubectl -n case-management get components   # Dapr components
make undeploy                               # remove everything
```

## Run locally (no Kubernetes)

```bash
uv sync
docker run -d -p 6379:6379 redis:7-alpine
cp dapr/secrets.local.json.example dapr/secrets.local.json   # add your key
make dev                                     # dapr run -f dapr/dapr.yaml
# frontend on http://localhost:8000, intake API on http://localhost:8001/docs
```

## Configuration

Configuration is read from environment variables (see `ccm_common/settings.py`):

| Variable            | Default            | Used by     |
|---------------------|--------------------|-------------|
| `OPENAI_API_KEY`    | –                  | agent (explicit local override) |
| `OPENAI_SECRET_NAME`| `openai`           | agent       |
| `OPENAI_SECRET_KEY` | `OPENAI_API_KEY`   | agent       |
| `OPENAI_MODEL`      | `gpt-4o-mini`      | agent       |
| `LOG_LEVEL`         | `INFO`             | all         |
| `PUBSUB_NAME`       | `casemgmt-pubsub`  | all         |
| `STATESTORE_NAME`   | `casemgmt-statestore` | all      |
| `SECRETSTORE_NAME`  | `casemgmt-secrets` | agent       |

In Kubernetes, the deploy script creates or updates an externally managed
Secret named `ccm-openai`. The agent retrieves the key through the Dapr
Kubernetes secret-store component. The key is not injected into the container
environment and is not stored in Helm release values.

### Setting the OpenAI key and model

The normal deployment path keeps the key out of command arguments and Helm:

```bash
printf 'OpenAI API key (input is hidden; paste it and press Enter): '
IFS= read -r -s OPENAI_API_KEY
printf '\n'
export OPENAI_API_KEY
make deploy
unset OPENAI_API_KEY
```

- `OPENAI_SECRET_NAME` can select another Secret name for `make deploy`.
- `openai.model` remains a non-secret Helm value and becomes `OPENAI_MODEL`.
- The agent reads the secret lazily when it first creates the OpenAI client;
  `make deploy` restarts that deployment so rotations are picked up.

To deploy with a Secret managed by another system, omit `OPENAI_API_KEY` and
provide its name:

```bash
OPENAI_SECRET_NAME=my-openai make deploy
```

The chart creates a separate service account per application. Only the agent's
service account can read the selected Secret, and Dapr secret scoping denies
access to every other Secret. Pub/sub, state, bindings, and secret components
are also scoped to the application IDs that use them.

## Documentation

- [`docs/kubernetes/02-case-management-baseline.md`](docs/kubernetes/02-case-management-baseline.md)
  — points to the canonical website chapter for the Dapr-free baseline. The
  tutorial prose is maintained in `coenradie_com`, while this repository owns
  the runnable code, manifests and tests. Start locally with
  `make tutorial-up`; no OpenAI key or Dapr runtime is needed. The tutorial uses
  `compose.kubernetes.yaml` and `deploy/kubernetes/` instead of the Dapr chart.
- Chapter 3, **Observe the application**, is authored in the website's
  `content/tutorials/kubernetes-introduction/monitoring/` bundle. Run
  `make monitoring-up` for the instrumented Compose sample, Prometheus
  (<http://localhost:9090>) and the provisioned Grafana dashboard
  (<http://localhost:3000/d/ccm-observe>). For Kubernetes use
  `kubectl apply -k deploy/monitoring` with image `ccm:kubernetes-v2` available.
  The traffic driver is `uv run python scripts/tutorial-traffic.py`.
- Chapter 4, **Health checks, failures and shutdown**, is authored in the
  website's `content/tutorials/kubernetes-introduction/health-and-failures/`
  bundle. Build `ccm:kubernetes-v3`, then use `kubectl apply -k deploy/failures`.
  This opt-in overlay includes monitoring and an in-cluster `lab-client` Pod,
  enables filesystem fault markers for cases/triage, and adds a shutdown hook.
  The chapter explains each fault, its expected observations and cleanup.
  Fault controls are disabled in the normal baseline and monitoring overlays.
- Chapter 5, **Choose and preserve application state**, is authored in the
  website's `content/tutorials/kubernetes-introduction/storage/` bundle.
  `deploy/storage/` adds Redis AOF persistence and a 1 GiB PVC to the monitoring
  stack. It reuses the chapter 3 application image and chapter 4 client image;
  no new application code is required. Inspect your default StorageClass first.
  The walkthrough compares records before/after Pod replacement and explains
  why switching mounts is not a migration, backup or high-availability setup.
  Full-stack cleanup deletes the namespace and PVC; the PV's reclaim policy
  determines backing-storage handling.
  To repeat chapter 5 from a clean baseline, run
  `make storage-reset CONTEXT=orbstack` (substitute your local context).
  This deletes the complete `ccm-kubernetes` namespace, including its data,
  then recreates the disposable application, monitoring and client resources.
  Record checks use `sh scripts/tutorial-read-cases.sh SUBJECT`: the current
  checkout's GET-only helper runs inside the client, with bounded retries and
  an optional `--wait-for absent` check, without rebuilding an older image.
- Chapter 6, **Expose the application through a Gateway**, is authored in the
  website's `content/tutorials/kubernetes-introduction/external-access/` bundle.
  `deploy/gateway/http/` and `deploy/gateway/https/` contain edge resources only,
  so applying them does not replace chapter 5's persistent Redis configuration.
  Install/select the pinned compatible Envoy Gateway controller and apply the
  separate cluster-scoped `deploy/gateway/gateway-class.yaml` first. The HTTPS
  overlay expects a locally generated `cases-local-tls` Secret; no key material
  belongs in Git. The chapter covers reachable LoadBalancer addresses, local
  name resolution, TLS and fault diagnosis.
- Chapter 7, **Package and release with Helm**, is authored in the website's
  `content/tutorials/kubernetes-introduction/helm-and-releases/` bundle. The new
  `charts/kubernetes-tutorial/` owns only the three application Deployments,
  their Services and a runtime ConfigMap; it leaves Redis/PVC, monitoring and
  Gateway resources external. It deliberately adopts the existing application
  objects using Helm 4, then uses `deploy/releases/` values to demonstrate
  identifiable builds, a failed image rollout and rollback. Read the ownership
  handover before installing; afterward use Helm rather than the old full-stack
  Kustomize overlays for application changes. The original Dapr chart and
  `make deploy` remain separate workflows.
- Chapter 8, **Measure resources and scale deliberately**, is authored in the
  website's `content/tutorials/kubernetes-introduction/resources-and-scaling/`
  bundle. Image `ccm:kubernetes-v6` adds bounded CPU/startup-memory controls and
  the concurrent, duration-limited client. Chart 0.2.0 adds optional HPAs and
  omits Deployment replicas when an HPA controls scale. Use Helm value profiles
  in `deploy/resources/`; only its `client/` directory is a Kustomize overlay.
  The chapter compares CPU quotas/replicas, observes a deliberate startup OOM,
  checks Metrics Server support and restores a non-autoscaled baseline.
- Chapter 9, **Configure and secure the application**, is authored in the
  website's `content/tutorials/kubernetes-introduction/configuration-and-security/`
  bundle. `deploy/security/config` runs a disposable v6 inspector with a fake
  credential created in the lab. `deploy/security/network` contains the policy
  exercise for clusters with NetworkPolicy enforcement. The walkthrough checks
  configuration refresh, Prometheus discovery permissions and allowed and
  denied connections before cleaning up the chapter's resources.
- [`docs/01-dapr-overview.md`](docs/01-dapr-overview.md) — an introduction to
  Dapr and a code walkthrough of every building block used in this project.

## Development

```bash
make lint     # ruff
make sync     # uv sync
uv run pytest # unit tests for idempotency and concurrent index updates
```
