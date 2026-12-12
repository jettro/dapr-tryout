# Dapr Case Management

A complete, runnable demo of a **case management system** built on
[Dapr](https://dapr.io) and deployed to Kubernetes (locally via
[OrbStack](https://orbstack.dev)). Cases arrive by **mail**, **API**, or the
**frontend**, an **agent** (OpenAI) triages them, and a **Dapr Workflow**
orchestrates the full lifecycle.

It is a single Python codebase managed as a **uv workspace** (one virtual
environment, multiple packages), packaged as one container image, and deployed
with a **Helm** umbrella chart.

## Kubernetes tutorial

This repository also contains a **Dapr-free Kubernetes tutorial** using the same
case management domain, with direct HTTP calls, Redis and deterministic triage.
No Dapr runtime or OpenAI key is needed. It covers deployment, monitoring,
failures, storage, Gateway access, Helm, scaling and security.

Start with the [Kubernetes project guide](packages/kubernetes/README.md) for the
application flow, code layout, deployment files and local run commands. The
[tutorial source reference](docs/kubernetes/02-case-management-baseline.md)
points to the full walkthrough maintained in the website repository. The
sections below describe the original Dapr demo.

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
  kubernetes/      ccm_kubernetes – Dapr-free tutorial (see its README)
docker/Dockerfile  single image for all services (command selects the service)
dapr/              components + config + multi-app run file (local dev)
charts/case-management/  Helm umbrella chart for the Dapr demo
charts/kubernetes-tutorial/  Helm chart for the tutorial applications
deploy/            Kubernetes tutorial manifests and exercise profiles
compose.kubernetes.yaml  local tutorial baseline (monitoring override alongside it)
scripts/           Dapr build/deploy/dev scripts and tutorial helpers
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

- [Dapr overview and code walkthrough](docs/01-dapr-overview.md) — the building
  blocks used in the original demo.
- [Kubernetes project guide](packages/kubernetes/README.md) — application layout,
  deployment stages, development commands and the tutorial source reference.

## Development

```bash
make lint     # ruff
make sync     # uv sync
uv run pytest # unit tests for idempotency and concurrent index updates
```
