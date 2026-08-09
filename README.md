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

# 2. Deploy with Helm
export OPENAI_API_KEY=sk-...
make deploy                # or: ./scripts/deploy.sh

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
| `OPENAI_API_KEY`    | –                  | agent       |
| `OPENAI_MODEL`      | `gpt-4o-mini`      | agent       |
| `LOG_LEVEL`         | `INFO`             | all         |
| `PUBSUB_NAME`       | `casemgmt-pubsub`  | all         |
| `STATESTORE_NAME`   | `casemgmt-statestore` | all      |
| `SECRETSTORE_NAME`  | `casemgmt-secrets` | agent       |

In Kubernetes the OpenAI key is stored in a Kubernetes Secret (created by the
chart from `--set openai.apiKey=...`) and injected into the agent; it is also
readable through the Dapr Kubernetes secret store component.

### Setting the OpenAI key and model

Both are Helm values (`charts/case-management/values.yaml`):

```bash
# On install/upgrade
helm upgrade --install ccm charts/case-management -n case-management --create-namespace \
  --set openai.apiKey=sk-REAL-KEY \
  --set openai.model=gpt-4o-mini

# Change only these on an existing release (keep other values)
helm upgrade ccm charts/case-management -n case-management --reuse-values \
  --set openai.apiKey=sk-REAL-KEY \
  --set openai.model=gpt-4o
kubectl -n case-management rollout restart deploy/ccm-case-management-agent
```

- `openai.apiKey` → Kubernetes Secret `ccm-case-management-openai` → injected into
  the `agent` pod as `OPENAI_API_KEY`.
- `openai.model` → `OPENAI_MODEL` env on the services (only the agent uses it).
- Changing the key on a running release requires the `rollout restart` above so
  the agent pod picks up the new env var.

Alternatively, reference a Secret you manage yourself:

```bash
kubectl -n case-management create secret generic my-openai \
  --from-literal=OPENAI_API_KEY=sk-REAL-KEY
helm upgrade ccm charts/case-management -n case-management --reuse-values \
  --set openai.existingSecret=my-openai
```

## Documentation

- [`docs/01-dapr-overview.md`](docs/01-dapr-overview.md) — an introduction to
  Dapr and a code walkthrough of every building block used in this project.

## Development

```bash
make lint     # ruff
make sync     # uv sync
```
