---
title: "Learning Dapr by Building a Case Management System"
description: "A hands-on tour of Dapr's building blocks — pub/sub, state, service invocation, bindings, secrets and workflow — through a real Python application running on Kubernetes."
tags: [dapr, kubernetes, python, microservices, workflow]
---

# Learning Dapr by Building a Case Management System

> This is the first post in a series. It focuses on **Dapr itself** and how it is
> used in the sample application. A follow-up post covers the surrounding
> plumbing (the uv workspace, the Docker image, the `Makefile`, the frontend),
> so you will not find much of that here.

## Table of contents

1. [What is Dapr?](#1-what-is-dapr)
2. [How Dapr works](#2-how-dapr-works)
3. [When to use Dapr — and when not to](#3-when-to-use-dapr--and-when-not-to)
4. [The example project](#4-the-example-project)
5. [Code walkthrough of the Dapr building blocks](#5-code-walkthrough-of-the-dapr-building-blocks)
   - [Pub/Sub](#51-pubsub--decoupling-intake-from-processing)
   - [State management](#52-state-management--persisting-the-case)
   - [Service invocation](#53-service-invocation--calling-other-apps-by-name)
   - [Input bindings](#54-input-bindings--mail-arrives-on-a-schedule)
   - [Secrets](#55-secrets--the-openai-api-key)
   - [Workflow](#56-workflow--orchestrating-the-case-lifecycle)
6. [Deploying with Helm](#6-deploying-with-helm)
7. [How a single case flows through the system](#7-how-a-single-case-flows-through-the-system)
8. [Lessons learned & gotchas](#8-lessons-learned--gotchas)
9. [Further reading](#9-further-reading)

---

## 1. What is Dapr?

[Dapr](https://dapr.io) (Distributed Application Runtime) is a portable runtime
that gives you the **building blocks** you keep re-implementing in every
distributed system: publish/subscribe messaging, state stores, service-to-service
calls, input/output bindings, secret management, and durable workflows.

The key idea is a **sidecar**. Your service does not import a Redis client, a
Kafka client, an AWS SDK and a service-discovery library. Instead, it makes a
plain HTTP or gRPC call to a Dapr process (`daprd`) running next to it, and Dapr
talks to the actual infrastructure. The concrete technology — Redis vs. Kafka
vs. Azure Service Bus — is a **YAML configuration detail**, not a code change.

A few properties fall out of this design:

- **Language agnostic.** Dapr is an HTTP/gRPC API. There are convenience SDKs
  (Python, .NET, Java, Go, JS, …), but they are thin wrappers over the API.
- **Pluggable infrastructure.** Swap Redis for Kafka by editing a component
  file; the application code is untouched.
- **Cloud agnostic.** The same code runs on your laptop, on Kubernetes, or on a
  managed cloud, because the sidecar hides the differences.
- **Cross-cutting concerns for free.** mTLS between services, retries,
  observability (tracing/metrics) and resiliency policies are handled by the
  sidecar.

## 2. How Dapr works

Every instance of your app runs alongside a Dapr sidecar. On Kubernetes this is
an extra container injected into your pod (you'll see pods become `2/2` instead
of `1/1`). Locally, the `dapr` CLI launches `daprd` next to each process.

```
                 pod / process
   ┌───────────────────────────────────────┐
   │   your app          Dapr sidecar       │
   │  ┌─────────┐  HTTP  ┌──────────────┐   │
   │  │ FastAPI │◀──────▶│    daprd     │◀──┼──▶  Redis / Kafka / cloud services
   │  └─────────┘  gRPC  └──────────────┘   │      (via "components")
   └───────────────────────────────────────┘
             ▲                    ▲
     app calls Dapr        Dapr calls app back
   (publish, get state)   (deliver messages,
                           trigger bindings)
```

Traffic flows **both ways**:

- **App → Dapr:** you publish an event, save state, invoke another service, or
  read a secret. You call `http://localhost:3500/v1.0/...` (or use the SDK).
- **Dapr → App:** Dapr delivers a pub/sub message, fires an input binding, or
  routes an incoming service-invocation call to an HTTP route on your app.

Two kinds of YAML tie it together:

- **Components** (`kind: Component`) declare a capability and its backing tech,
  e.g. "a pub/sub named `casemgmt-pubsub` implemented by Redis".
- **Configuration** (`kind: Configuration`) sets runtime options such as tracing.

The building blocks used in this project:

| Building block         | What it gives you                                        | Backed by (here)   |
|------------------------|----------------------------------------------------------|--------------------|
| **Pub/Sub**            | At-least-once topic messaging with CloudEvents           | Redis Streams      |
| **State management**   | Key/value store with ETags, bulk & transactions          | Redis              |
| **Service invocation** | Call another app by *app-id* with mTLS, retries, tracing | Dapr sidecars      |
| **Bindings**           | Trigger code from (or push to) external systems          | Cron (input)       |
| **Secrets**            | Read secrets through a uniform API                       | Kubernetes secrets |
| **Workflow**           | Durable, code-first orchestration with retries           | Actors + state     |

## 3. When to use Dapr — and when not to

**Good fit when:**

- You have **several services** that need to talk, share state and exchange
  events, and you don't want to hand-roll (and re-learn) each integration.
- You want to **defer or change infrastructure choices** (start on Redis, move
  to Kafka/cloud later) without rewriting code.
- You are **polyglot** — different services in different languages that must
  interoperate over the same messaging/state conventions.
- You need **durable orchestration** (sagas, long-running processes, retries)
  but don't want to run a separate workflow engine.
- You want **mTLS, retries and tracing** between services without adding a full
  service mesh.

**Probably overkill when:**

- It's a **single monolith** or one small service with no inter-service
  messaging — the sidecar is extra moving parts for little gain.
- You are **deeply committed to one cloud's SDK** and value its specific
  features over portability.
- You have **ultra-low-latency** requirements where the extra
  app→sidecar→infrastructure hop matters (though it's usually negligible).
- Your team can't take on the **operational cost** of running the Dapr control
  plane and understanding the sidecar model.

A useful rule of thumb: Dapr shines when the **number of integrations and
services grows**. For a hello-world it's ceremony; for a system like the one
below it removes a lot of boilerplate.

## 4. The example project

The application is a **case management system**. A "case" is a unit of work —
think a support ticket. Cases enter through three channels, an LLM **agent**
pre-processes (triages) them, and a **Dapr Workflow** drives each case through
its lifecycle.

### Components (one pod each, all sharing a single Python codebase)

| Service          | Dapr app-id      | Responsibility                                              |
|------------------|------------------|-------------------------------------------------------------|
| `frontend`       | `frontend`       | HTMX UI to create/list/view cases (calls other apps).       |
| `intake-api`     | `intake-api`     | REST intake gateway; **publishes** intake events.           |
| `mail-ingestion` | `mail-ingestion` | Turns inbound mail into cases via a **cron input binding**. |
| `case-service`   | `case-service`   | Runs the **Workflow**, **subscribes** to intake, owns state.|
| `agent`          | `agent`          | OpenAI-backed triage, reached via **service invocation**.   |
| `redis`          | –                | Backs both pub/sub and the state store.                     |

### The pipeline

```
   mail ──(cron binding)──▶ mail-ingestion ─┐
                                            │  publish "case.intake"
   REST ─────────────────▶ intake-api ──────┤  (pub/sub)
                                            │
   UI  ──(service invoke)─▶ frontend ───────┘
                                            │
                                            ▼
                              case-service (subscriber)
                                            │
                             starts a Dapr Workflow per case
                                            │
        persist ─▶ triage ─▶ apply ─▶ route ─▶ finalize
          state    invoke     state   state    state + publish
                   agent
```

Every channel converges on the **same** `case.intake` topic, so there is exactly
one processing path regardless of how a case arrived. That is a direct benefit of
using pub/sub for intake.

> All the Dapr-facing code lives in one small helper module,
> `packages/common/src/ccm_common/dapr_client.py`, plus the workflow definition
> in `packages/case_service`. The snippets below are taken from there verbatim.

## 5. Code walkthrough of the Dapr building blocks

The application talks to Dapr through the Python SDK (`from dapr.clients import
DaprClient`). The SDK is a thin wrapper: under the hood every call is an
HTTP/gRPC request to the local sidecar.

### 5.1 Pub/Sub — decoupling intake from processing

**Publishing.** All three intake channels publish an `IntakeEvent` to a topic.
The helper is a few lines:

```python
# packages/common/src/ccm_common/dapr_client.py
from dapr.clients import DaprClient

def publish(topic: str, data, settings=None) -> None:
    """Publish a Pydantic model to a pub/sub topic."""
    settings = settings or get_settings()
    with DaprClient() as client:
        client.publish_event(
            pubsub_name=settings.pubsub_name,   # "casemgmt-pubsub"
            topic_name=topic,                   # "case.intake"
            data=data.model_dump_json(),
            data_content_type="application/json",
        )
```

The intake API uses it directly — note it does **not** know who consumes the
event, or that a workflow exists at all:

```python
# packages/api/src/ccm_api/app.py
@app.post("/cases", status_code=202)
def create_case(payload: CaseCreate) -> dict[str, str]:
    event = IntakeEvent(
        subject=payload.subject,
        body=payload.body,
        channel=payload.channel or CaseChannel.API,
        reporter=payload.reporter,
        metadata=payload.metadata,
    )
    publish(constants.TOPIC_INTAKE, event)      # fire-and-forget
    return {"case_id": event.case_id, "status": "accepted"}
```

**Subscribing.** The `case-service` declares a subscription with the
`dapr-ext-fastapi` helper. Dapr calls this route whenever a message lands on the
topic; the payload arrives wrapped in a **CloudEvent** envelope, so we only pull
out `data`:

```python
# packages/case_service/src/ccm_case_service/app.py
from dapr.ext.fastapi import DaprApp

dapr_app = DaprApp(app)

class IntakeCloudEvent(BaseModel):
    model_config = ConfigDict(extra="ignore")   # ignore the CloudEvent metadata
    data: IntakeEvent

@dapr_app.subscribe(pubsub=settings.pubsub_name, topic=constants.TOPIC_INTAKE)
def on_intake(event: IntakeCloudEvent) -> dict[str, str]:
    intake = event.data
    client = DaprWorkflowClient()
    client.schedule_new_workflow(
        workflow=case_lifecycle,
        input=intake.model_dump(mode="json"),
        instance_id=intake.case_id,             # idempotency key
    )
    return {"status": "SUCCESS"}                # ACK the message
```

The component that makes `casemgmt-pubsub` a Redis topic:

```yaml
# charts/case-management/templates/components.yaml (rendered)
apiVersion: dapr.io/v1alpha1
kind: Component
metadata:
  name: casemgmt-pubsub
spec:
  type: pubsub.redis
  version: v1
  metadata:
    - name: redisHost
      value: "ccm-case-management-redis:6379"
    - name: redisPassword
      value: ""
```

**Why this matters:** intake and processing are fully decoupled. You can add a
fourth channel, or a second subscriber (analytics, audit log), without touching
the publisher. Delivery is at-least-once, which is exactly why the subscriber
uses the `case_id` as the workflow `instance_id` — a duplicate delivery just
tries to start the same instance again and is safely ignored.

### 5.2 State management — persisting the case

The `case-service` owns the `Case` aggregate and stores it in the Dapr state
store. The store is a key/value API; here each case is one key (`case:<id>`),
plus a small index key that lists all case ids so we can implement "list all":

```python
# packages/common/src/ccm_common/dapr_client.py
class CaseRepository:
    def save(self, case: Case) -> None:
        with DaprClient() as client:
            client.save_state(
                store_name=self.store,                       # "casemgmt-statestore"
                key=constants.case_state_key(case.case_id),  # "case:ab12..."
                value=case.model_dump_json(),
            )
            self._add_to_index(client, case.case_id)

    def get(self, case_id: str) -> Case | None:
        with DaprClient() as client:
            item = client.get_state(store_name=self.store,
                                    key=constants.case_state_key(case_id))
        return Case.model_validate_json(item.data) if item.data else None

    def list(self) -> list[Case]:
        keys = [constants.case_state_key(cid) for cid in self._read_index()]
        with DaprClient() as client:
            resp = client.get_bulk_state(store_name=self.store, keys=keys)
        return [Case.model_validate_json(i.data) for i in resp.items if i.data]
```

The component — note the extra `actorStateStore: "true"` flag, which is what
lets this **same** store back Dapr Workflow (workflows are built on actors):

```yaml
apiVersion: dapr.io/v1alpha1
kind: Component
metadata:
  name: casemgmt-statestore
spec:
  type: state.redis
  version: v1
  metadata:
    - name: redisHost
      value: "ccm-case-management-redis:6379"
    - name: redisPassword
      value: ""
    - name: actorStateStore      # required for Workflow
      value: "true"
```

> **Gotcha we hit:** `get_bulk_state(...)` returns a `BulkStatesResponse`
> object, not a plain list — iterate `resp.items`, not `resp`. Easy to miss.

Dapr state also supports **ETags** (optimistic concurrency) and **transactions**.
This demo keeps it simple with last-write-wins, which is fine because the
workflow serialises writes per case.

### 5.3 Service invocation — calling other apps by name

When one service needs a **synchronous** answer from another, it uses service
invocation. You address the target by its **app-id**, not a hostname or IP —
Dapr handles name resolution, mTLS, and retries. The frontend reads cases this
way:

```python
# packages/frontend/src/ccm_frontend/client.py
def list_cases() -> list[Case]:
    with DaprClient() as client:
        resp = client.invoke_method(
            app_id=settings.case_service_app_id,  # "case-service"
            method_name="cases",                  # GET /cases on that app
            data=b"",
            http_verb="GET",
        )
    return [Case.model_validate(i) for i in json.loads(resp.data or b"[]")]
```

And the **workflow** calls the `agent` the same way to run triage:

```python
# packages/common/src/ccm_common/dapr_client.py
def invoke(app_id: str, method: str, data, http_verb: str = "POST") -> bytes:
    with DaprClient() as client:
        resp = client.invoke_method(
            app_id=app_id, method_name=method,
            data=data.model_dump_json(),
            content_type="application/json", http_verb=http_verb,
        )
        return resp.data
```

There is **no component YAML** for service invocation — it is built into the
sidecars. You just need both apps to have a `dapr.io/app-id`. Compare this with
service invocation in raw Kubernetes: no `Service` DNS juggling, and you get
mTLS and retries for free.

### 5.4 Input bindings — mail arrives on a schedule

The `mail-ingestion` service demonstrates an **input binding**: Dapr calls
*your* app when an external event happens. Here the "external event" is a **cron
timer**. Dapr invokes an HTTP route named after the binding (`POST /mail-poll`)
on each tick:

```python
# packages/mail_ingestion/src/ccm_mail_ingestion/app.py
@app.post("/mail-poll")                 # route name == binding name
def mail_poll() -> dict[str, str | int]:
    mail = _mailbox.poll()              # read one mock email
    if mail is None:
        return {"status": "empty", "pending": _mailbox.pending()}
    case_id = _publish_mail(mail)       # publish onto "case.intake"
    return {"status": "ingested", "case_id": case_id, "pending": _mailbox.pending()}
```

The binding component — the `schedule` is the only knob, and `scopes` restricts
the trigger to just this app so no other service gets the tick:

```yaml
apiVersion: dapr.io/v1alpha1
kind: Component
metadata:
  name: mail-poll                       # must match the HTTP route
spec:
  type: bindings.cron
  version: v1
  metadata:
    - name: schedule
      value: "@every 15s"
scopes:
  - mail-ingestion                      # only this app-id is triggered
```

Cron is the simplest binding, but the pattern generalises: swap the component
`type` for `bindings.kafka`, `bindings.aws.s3`, `bindings.twilio.sms`, an IMAP
mailbox, etc., and the **same** `/mail-poll` handler fires — your code never
learns a vendor SDK. **Output** bindings work in the other direction
(`client.invoke_binding(...)` to send an email or drop a file).

### 5.5 Secrets — the OpenAI API key

The `agent` needs an OpenAI key. Rather than reading it from a hardcoded place,
it goes through the Dapr **secret store** API, which abstracts *where* the secret
actually lives (Kubernetes Secret, Vault, AWS/GCP/Azure secret managers, a local
file for dev):

```python
# packages/common/src/ccm_common/dapr_client.py
def get_secret(secret_name: str, key: str, settings=None) -> str | None:
    settings = settings or get_settings()
    with DaprClient() as client:
        resp = client.get_secret(store_name=settings.secretstore_name,  # "casemgmt-secrets"
                                 key=secret_name)
    return resp.secret.get(key)
```

The agent prefers an injected env var and falls back to the store, so it works
both locally and in-cluster:

```python
# packages/agent/src/ccm_agent/triage.py
def _resolve_api_key(self) -> str:
    if self.settings.openai_api_key:                 # env var wins
        return self.settings.openai_api_key
    return get_secret(                               # else Dapr secret store
        self.settings.openai_secret_name,
        self.settings.openai_secret_key,
    )
```

In Kubernetes the store is simply the cluster's own Secret API:

```yaml
apiVersion: dapr.io/v1alpha1
kind: Component
metadata:
  name: casemgmt-secrets
spec:
  type: secretstores.kubernetes
  version: v1
  metadata:
    - name: defaultNamespace
      value: "case-management"
```

For local development the very same code reads from a JSON file instead, just by
pointing the component at `secretstores.local.file`. **Same API, different
backend** — the recurring Dapr theme.

### 5.6 Workflow — orchestrating the case lifecycle

This is the heart of the system. Dapr **Workflow** lets you write orchestration
as ordinary code (a Python generator), while Dapr makes it **durable**: it
persists progress after each step, so if the pod crashes mid-way, the workflow
**resumes** where it left off by replaying the function.

The orchestrator:

```python
# packages/case_service/src/ccm_case_service/workflow.py
wfr = WorkflowRuntime()

_triage_retry = RetryPolicy(
    first_retry_interval=timedelta(seconds=2),
    max_number_of_attempts=4,
    backoff_coefficient=2.0,
    max_retry_interval=timedelta(seconds=30),
)

@wfr.workflow(name="case_lifecycle")
def case_lifecycle(ctx: DaprWorkflowContext, wf_input: dict):
    case_id = wf_input["case_id"]

    yield ctx.call_activity(persist_case, input=wf_input)

    triage = yield ctx.call_activity(
        triage_case, input=wf_input, retry_policy=_triage_retry,   # auto-retry
    )

    yield ctx.call_activity(apply_triage, input={"case_id": case_id, "triage": triage})
    yield ctx.call_activity(route_case,   input={"case_id": case_id})
    final_status = yield ctx.call_activity(finalize_case, input={"case_id": case_id})

    return {"case_id": case_id, "status": final_status}
```

Each `yield ctx.call_activity(...)` durably records a step. **Activities** are
where the side effects live — the workflow body itself must be deterministic and
replay-safe (no clocks, no random, no direct I/O). Two representative
activities:

```python
@wfr.activity(name="persist_case")
def persist_case(ctx: WorkflowActivityContext, wf_input: dict) -> str:
    case = Case.from_intake(IntakeEvent.model_validate(wf_input))
    case.workflow_instance_id = ctx.workflow_id
    case.status = CaseStatus.TRIAGING
    _repo.save(case)                      # state building block
    return case.case_id

@wfr.activity(name="triage_case")
def triage_case(ctx: WorkflowActivityContext, wf_input: dict) -> dict:
    event = IntakeEvent.model_validate(wf_input)
    raw = invoke(app_id=constants.APPID_AGENT, method="triage", data=event)  # service invocation
    return TriageResult.model_validate_json(raw).model_dump(mode="json")
```

The runtime is started with the FastAPI app lifespan:

```python
# packages/case_service/src/ccm_case_service/app.py
@asynccontextmanager
async def lifespan(_: FastAPI):
    wfr.start()          # register + run the workflow/activities
    yield
    wfr.shutdown()
```

And you can inspect any instance's status (the `instance_id` is the `case_id`):

```python
@app.get("/cases/{case_id}/workflow")
def get_workflow(case_id: str):
    state = DaprWorkflowClient().get_workflow_state(case_id)
    return {"instance_id": case_id, "runtime_status": str(state.runtime_status)}
```

**Why Workflow instead of just chaining pub/sub messages?** Three reasons:

1. **Durability & replay** — progress survives crashes without you writing
   checkpoints.
2. **Built-in retries** — the flaky, network-bound `triage_case` step gets an
   exponential-backoff `RetryPolicy` in one line.
3. **Readability** — the whole lifecycle reads top-to-bottom as normal code,
   instead of being scattered across many message handlers.

Workflow is backed by Dapr **actors**, which is why the state store needed
`actorStateStore: "true"` and why the cluster runs a **placement** service.

## 6. Deploying with Helm

The app ships as a single container image (each service is selected by its start
command) and one **Helm umbrella chart** under `charts/case-management`. The
chart renders, for every service: a `Deployment`, a `Service`, the Dapr
**Component** manifests, a bundled Redis, and a `Secret` for the OpenAI key.

### The Dapr annotations that inject the sidecar

Dapr is opt-in **per pod** via annotations on the pod template. The chart loops
over the services and stamps these on each `Deployment`:

```yaml
# charts/case-management/templates/deployments.yaml (excerpt)
template:
  metadata:
    annotations:
      dapr.io/enabled: "true"
      dapr.io/app-id: {{ $svc.appId | quote }}      # e.g. "case-service"
      dapr.io/app-port: {{ $root.Values.appPort | quote }}   # 8000
      dapr.io/app-protocol: "http"
      dapr.io/enable-api-logging: "true"
```

`dapr.io/enabled: "true"` is what tells the **Dapr sidecar-injector** (a
mutating webhook in the cluster) to add the `daprd` container to the pod — this
is why every application pod shows up as `2/2 Running`. The `app-id` is the name
other services use for invocation; `app-port` tells the sidecar where to deliver
subscriptions and binding triggers.

### Components as templates

The building-block components live in `templates/components.yaml`, so their
Redis host is wired to the chart's own Redis service name via a helper:

```yaml
metadata:
  - name: redisHost
    value: {{ include "cm.redisHost" . | quote }}   # "<release>-...-redis:6379"
```

Because they are chart templates, component names stay in sync with the Python
constants (`casemgmt-pubsub`, `casemgmt-statestore`, `casemgmt-secrets`,
`mail-poll`) and everything is created/destroyed together with the release.

### The commands

The README has the full set; the essentials:

```bash
# Prerequisites: OrbStack (Kubernetes), then install the Dapr control plane once
dapr init -k

# Build the image (OrbStack shares it with the cluster; no registry needed)
make image

# Deploy, passing the OpenAI key into the chart's Secret
export OPENAI_API_KEY=sk-...
make deploy      # helm upgrade --install ... --set openai.apiKey=$OPENAI_API_KEY

# See the sidecars (pods are 2/2) and the components
kubectl -n case-management get pods
kubectl -n case-management get components
```

Providing the two agent settings is just Helm values:

```bash
helm upgrade --install ccm charts/case-management -n case-management \
  --set openai.apiKey=sk-REAL-KEY \
  --set openai.model=gpt-4o-mini
```

`openai.apiKey` is written into a Kubernetes `Secret` and injected into the
`agent` pod as `OPENAI_API_KEY`; `openai.model` becomes the `OPENAI_MODEL` env
var. (Changing the key on a running release needs a
`kubectl rollout restart deploy/…-agent` to pick up the new env.)

## 7. How a single case flows through the system

Putting the building blocks together, here is the life of one case that arrived
by email:

1. **Cron input binding** fires `POST /mail-poll` on `mail-ingestion`.
2. `mail-ingestion` **publishes** an `IntakeEvent` to `case.intake` (pub/sub).
3. `case-service` is **subscribed**; its handler **schedules a Workflow** with
   `instance_id = case_id`.
4. The workflow runs its activities in order:
   - `persist_case` → **saves state** (`status: triaging`).
   - `triage_case` → **service-invokes** the `agent`, which calls OpenAI (the key
     came from the **secret store**), with automatic **retries**.
   - `apply_triage` / `route_case` → **update state**, and **publish**
     `case.updated`.
   - `finalize_case` → resolves or holds for a human, **updates state**.
5. The **frontend** lists cases by **service-invoking** `case-service`, so the UI
   reflects each state transition.

Six Dapr building blocks, one coherent flow, and the application code never
imported a Redis or OpenAI-transport or service-discovery library for the
plumbing.

## 8. Lessons learned & gotchas

- **Pods go `2/2`.** If a pod stays `1/1`, the sidecar wasn't injected — check
  the `dapr.io/enabled` annotation and that the namespace/injector is healthy.
- **Workflow needs `actorStateStore: "true"`** on the state component, and the
  **placement** service running. Forgetting the flag yields cryptic actor
  errors.
- **`get_bulk_state` returns an object**, not a list — use `resp.items`.
- **Pub/sub is at-least-once.** Design consumers to be idempotent; here the
  `case_id`-as-`instance_id` trick makes duplicate deliveries harmless.
- **Binding route name = component name.** The cron component is `mail-poll`, so
  the handler must be `POST /mail-poll`.
- **Keep workflow bodies deterministic.** All I/O, time and randomness belong in
  activities, never in the orchestrator function, because it gets replayed.
- **Local vs. cluster is just components.** Redis + local file secret store on
  the laptop; Redis + Kubernetes secret store in-cluster — zero code changes.

## 9. Further reading

- Dapr docs — building blocks overview: <https://docs.dapr.io/developing-applications/building-blocks/>
- Dapr Workflow: <https://docs.dapr.io/developing-applications/building-blocks/workflow/>
- Pub/Sub & CloudEvents: <https://docs.dapr.io/developing-applications/building-blocks/pubsub/>
- Bindings: <https://docs.dapr.io/developing-applications/building-blocks/bindings/>
- Secrets management: <https://docs.dapr.io/developing-applications/building-blocks/secrets/>
- Running Dapr on Kubernetes: <https://docs.dapr.io/operations/hosting/kubernetes/>

---

*Next post in the series: the developer experience around this app — the uv
workspace, the single multi-service image, the `Makefile`, running everything
locally with `dapr run -f`, and the HTMX frontend.*
