# NovaFlow system architecture (2026-12-13)

> **Historical. Superseded by the [engineering overview](../ENGINEERING_OVERVIEW.md).**
> DynamoDB, signed-token logins and the `/upload-reel`, `/jobs` and `/violations`
> routes below are gone, and everything listed as "planned" has been built.

Status: **Phase 1 audit, 2026-12-13**, at commit `bb4d48a`. Every statement
below was checked against source on that date. Where a claim rests on tests
with external services stubbed, it says so. **Nothing in this repository has
run against real AWS or Bedrock.**

Evidence labels follow CLAUDE.md §11.6: *Implemented* · *Locally tested* ·
*Mock-tested* · *Integration-tested* · *Live-service verified* · *Planned*.

Companion documents: [API contracts](API_CONTRACTS.md) ·
[Data architecture](DATA_ARCHITECTURE.md) · [AI architecture](AI_ARCHITECTURE.md) ·
[Decisions](decisions/).

---

## 1. What exists today

A Python modular monolith with two processes sharing one codebase and one
container image, plus storage on AWS. A **Next.js frontend** (upgrade Phase 1)
provides the public site and a live system-status page; it calls only the
three health endpoints so far (ADR 0002, `frontend/README.md`).

| Part | What it is | Evidence |
| :-- | :-- | :-- |
| Frontend (`frontend/`, Next.js 16.5) | Landing page; `/status` reads `/health/live`, `/health/ready`, `/health/worker` | Unit-tested (Vitest); browser-tested mocked (Playwright) and against the real local backend + MongoDB |
| API (`backend/app.py`, `uvicorn app:app`) | FastAPI, 32 operations on 31 paths | Mock-tested; real-MongoDB integration-tested |
| Worker (`backend/worker.py`) | Polls MongoDB for queued jobs and remediations, claims under a lease, runs them | Mock-tested; `--status` integration-tested against `mongo:7` |
| MongoDB | Accounts, video ownership + job state (the durable queue), remediation records | Integration-tested (39 tests, disposable `mongo:7`, local and CI) |
| S3 | Source videos, frame JPEGs, remediation assets, reconstructed outputs | Mock-tested only |
| DynamoDB | Per-frame analysis rows; project records | Mock-tested only |
| Bedrock (Amazon Nova Pro) | One `invoke_model` call per extracted frame | Mock-tested only. **Never called.** |
| FFmpeg / ffprobe | Frame extraction (1 fps), overlay reconstruction, probing | Integration-tested against FFmpeg 9.0.1 (46 tests) |

## 2. System context

```mermaid
flowchart LR
    user([Owner / reviewer<br/>browser · Next.js frontend])
    op([Operator])
    subgraph NovaFlow
        api[API process<br/>FastAPI]
        wk[Worker process<br/>polling, leased]
    end
    mongo[(MongoDB<br/>users · videos/jobs · remediations)]
    s3[(Amazon S3<br/>one media bucket)]
    ddb[(DynamoDB<br/>NovaFlowFrames · NovaFlowProjects)]
    br[[Amazon Bedrock<br/>Nova Pro]]
    ff[[FFmpeg / ffprobe<br/>local binary]]

    user -- HTTPS + JWT --> api
    op -->|"CLI: worker.py --status, recover_jobs.py"| mongo
    api --> mongo
    api --> s3
    api --> ddb
    wk --> mongo
    wk --> s3
    wk --> ddb
    wk --> br
    wk --> ff
```

`JOB_EXECUTION_MODE=inline` (the development default) runs jobs inside the API
process instead of the worker; `worker` (the production default) requires the
worker process. The API response contract is identical in both modes.

## 3. Components (backend modules)

```mermaid
flowchart TB
    subgraph HTTP["HTTP layer"]
        app[app.py<br/>core routes, health, error handler]
        authr[auth.py<br/>/auth/*, get_current_user, require_roles]
        projr[projects.py<br/>/projects/*]
        remr[remediation_routes.py<br/>/remediations/*]
        rl[rate_limit.py<br/>middleware]
        own[ownership.py<br/>require_video_owner]
    end
    subgraph Domain["Domain / state"]
        js[job_state.py]
        rs[remediation_state.py]
        det[detections.py<br/>model-output parsing]
        rem[remediation.py<br/>proposals, fingerprints]
        ver[verification.py<br/>only writer of verified]
    end
    subgraph Exec["Execution"]
        pipe[pipeline.py<br/>run_job]
        ext[extractor.py]
        ana[analyzer.py<br/>Bedrock]
        rex[remediation_executor.py]
        rec[reconstruction.py<br/>FFmpeg overlay]
        wk[worker.py]
    end
    subgraph Persist["Persistence + infra"]
        vr[video_repo.py]
        rr[remediation_repo.py]
        ss[source_store.py]
        ra[remediation_assets.py]
        db[db.py<br/>motor client per loop]
        awsc[aws_clients.py<br/>timeouts, retries]
        awsr[aws_resources.py<br/>names, prefixes]
        cfg[config.py]
    end

    app --> own --> vr
    app --> pipe
    remr --> rem --> rr
    remr --> rex
    wk --> pipe
    wk --> rex
    pipe --> ext --> ss
    pipe --> ana --> det
    rex --> rec
    rex --> ver
    pipe --> vr
    vr --> db
    rr --> db
    ss --> awsc
    ana --> awsc
    awsc --> awsr --> cfg
```

The diagram shows principal dependencies only, not every import.

Graphify (code-only AST pass, 87 files, 3,624 nodes) found **no import
cycles**. Its most-connected hubs are the two state enums (`JobState`,
`RemediationState`), `reconstruct()`, `run_job()` and the worker claim path —
which matches the design: state machines are the spine of the system.

## 4. API and worker relationship

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant A as API
    participant M as MongoDB (videos)
    participant W as Worker
    participant S as S3
    participant B as Bedrock
    participant D as DynamoDB

    C->>A: POST /upload-reel (JWT, multipart)
    A->>S: put sources/{id}/source.{ext}
    A->>M: insert ownership + state=uploaded
    C->>A: POST /analyze/{id}
    A->>M: conditional update → queued (durable)
    A-->>C: 200 {status: queued, job}
    loop every WORKER_POLL_INTERVAL_SECONDS
        W->>M: claim (lease, claim_id fencing token)
    end
    W->>S: download source to temp dir
    W->>W: FFmpeg 1 fps → JPEG frames (pipe)
    W->>S: put frames/{id}/…
    W->>M: → extracting → analyzing
    loop per frame
        W->>B: invoke_model(Nova Pro, frame)
        W->>D: put frame row (detections | audit_failed)
    end
    W->>M: → completed (only after results persisted)
    C->>A: GET /jobs/{id}, GET /violations/{id}
```

Leases, fencing tokens, bounded attempts, exponential backoff (`not_before`)
and recovery sweeps are described in `docs/PIPELINE_ARCHITECTURE.md` and are
mock-tested. **No worker has run against real infrastructure, and no process
has been killed mid-job**, so crash recovery is verified as logic only.

## 5. Video processing workflow (job states)

```mermaid
stateDiagram-v2
    [*] --> uploaded
    uploaded --> queued: POST /analyze
    uploaded --> failed
    queued --> extracting: worker claim
    queued --> failed
    extracting --> analyzing
    extracting --> failed
    extracting --> queued: crash recovery only
    analyzing --> completed: all results persisted
    analyzing --> failed
    analyzing --> queued: crash recovery only
    completed --> queued: explicit retry
    failed --> queued: explicit retry (attempts left)
```

Source of truth: `backend/job_state.py` `_ALLOWED`. `completed` is set only by
`pipeline.run_job`'s final transition.

## 6. Defects found in this audit, and their status

| # | Finding | Status (2026-12-13) |
| :-- | :-- | :-- |
| 1 | **`POST /projects/{id}/chat` returned fabricated AI output** *(route retired in Phase 2, ADR 0008; tests named here were replaced)* — a hardcoded f-string claiming "the AI detected minor lighting issues"; no model call. Recorded as "Mocked (disguised)" in the 2026-10-18 audit while every `/projects` route 500'd; the Phase 2 fix made it reachable. | **Fixed (owner-approved).** Returns `501 {"detail": "Project chat is not implemented"}` *after* the participant check, so a non-participant still gets 404. Tests: `test_security_routes.py::test_participant_is_told_chat_is_not_implemented` (also asserts the invented phrases never return), `test_projects_routes.py::test_chat_is_not_implemented_for_a_participant` |
| 2 | **`POST /execute` was broken, not a stub**: `orchestrator.py` called Strands `Agent.run`, which does not exist (1.61.1 and 1.69.0) → 500 on every call. Purpose: planning *browser* steps. | **Fixed (owner-approved).** Returns `501 {"detail": "Agent execution is not implemented"}`; still requires a token (401 without). `orchestrator.py` deleted with the browser-automation scope (ADR 0005). Tests: `test_execute_is_not_implemented_for_an_authenticated_caller`, `test_execute_still_requires_authentication` |
| 3 | `POST /projects/` printed a DynamoDB write failure and **returned the project as if saved**; `GET /projects/marketplace` returned `[]` on any error. | **Fixed (owner-approved).** Both catch `BotoCoreError`/`ClientError` only and answer `502 {"detail": "Project store unavailable"}`, logging the traceback server-side. A genuinely empty marketplace is still `200 []`. Tests: `test_create_project_reports_a_failed_write`, `…_an_unreachable_store`, `test_marketplace_failure_is_not_an_empty_list` (×2), `test_an_empty_marketplace_is_still_a_success` |
| 4 | `orchestrator` and `automation` (Nova Act mock that reported every action as a success) were instantiated at API import; no route used `automation`. | **Fixed.** Both modules deleted; `test_dependencies.REMOVED_MODULES` keeps them deleted |
| 5 | Only 7 of 32 operations declare a `response_model`; error responses undeclared. OpenAPI cannot generate trustworthy client types. | Open — handled per slice from Phase 2 (ADR 0003). The two 501 routes now declare their 501 |
| 6 | Transitive Python dependencies were unpinned; CI and local resolved different versions. | **Fixed.** Universal hashed locks (ADR 0004, accepted) |
| 7 | CLAUDE.md §2.4 said 18 paths; there are 31. | **Fixed** in CLAUDE.md |
| 8 | **`POST /projects/{id}/review` returned raw exception text** (`detail=str(e)`) — botocore messages carry table names, ARNs and account ids. Found during the Phase 1 fixes. | **Fixed (owner-approved).** AWS errors → `502 {"detail": "Project store unavailable"}` with the traceback logged server-side; any other error reaches the app's catch-all → generic 500. Auth, role, ownership and status checks unchanged. Tests (both shown failing against the old code): `test_review_store_failure_is_sanitized`, `test_review_unexpected_failure_is_a_generic_500` |
| 9 | Every backend test run emits one `DeprecationWarning`: FastAPI 0.146.0's `fastapi/telemetry/_api.py` imports `opentelemetry._logs`, deprecated since OpenTelemetry 1.46 (locked at 1.46.1). Upstream cause, not NovaFlow code; FastAPI 0.168.0 no longer imports it. | **Accepted, kept visible** (owner decision): FastAPI is **not** upgraded only to silence it. Framework modernisation is scheduled for **Phase 11**, earlier only if a security or compatibility requirement demands it. Not filtered in `pytest.ini` |

## 7. Planned architecture (not implemented)

```mermaid
flowchart LR
    fe[Next.js frontend<br/>Phase 1 foundation] --> api
    subgraph Backend [Python modular monolith]
        api[API]
        pol[Policy engine<br/>Phase 4]
        kb[Document ingestion + retrieval<br/>Phase 5]
        ag[Agent workflows<br/>tool calling, Phase 6]
        mm[OCR · audio · tracking<br/>Phase 7]
        wk[Worker]
    end
    api --> pol
    api --> kb
    wk --> ag
    ag --> pol
    ag --> kb
    wk --> mm
    kb --> vec[(Vector index<br/>undecided — ADR pending)]
```

Everything in this diagram except the existing API and worker is **planned**.
See [AI architecture](AI_ARCHITECTURE.md) §5 for the agent design and the
open questions it depends on.

## 8. Decisions

| # | Decision | Outcome |
| :-- | :-- | :-- |
| D1 | Default Bedrock model id | **Keep it configurable** (`BEDROCK_MODEL_ID`, default `amazon.nova-pro-v1:0`); verify regional availability / inference profile in the target account **before** the first real integration (Phase 3). No catalogue call made in Phase 1 |
| D2 | Strands Agents | **Upgraded to 1.69.0** (admits `mcp` 2.3.0, clearing five GHSAs). **Retained for Phase 6, but reassessed before the agentic architecture is implemented** — if a direct Bedrock Converse tool-use loop suffices, it is removed then. Nothing imports it today |
| D3 | Nova Act / browser automation | **Permanently outside the current product scope** (owner decision, ADR 0005). `automation.py` and `orchestrator.py` deleted; `/execute` answers 501; `safety.py` kept |
| D4 | Vector retrieval | Deferred to **Phase 5**. Candidates: Bedrock Knowledge Bases (S3 Vectors / OpenSearch Serverless) vs MongoDB Atlas Vector Search, depending on the data-store decision |
| D5 | Deployment | **Proposed: ECS Fargate** (API service + worker service, one image), subject to cost and architecture review before anything is provisioned (Phase 12) |
| D6 | Worker event loop / DB lifecycle | **Phase 3** (owner decision): one long-lived event loop in the worker. The per-loop client fix stays until then |
| D7 | `/projects/*/chat` | **Fixed now** (501); **retired in Phase 2** (410, ADR 0008). A model-backed project assistant would be a new design |
| D8 | MongoDB vs DynamoDB | **Accepted (ADR 0006):** projects move to MongoDB in **Phase 2**; per-frame results stay in DynamoDB until **Phase 3** measures real requirements |
| D9 | Project routes: sync DynamoDB calls in `async` handlers, marketplace pagination, review check-then-write race | **Done in Phase 2**: projects moved to MongoDB with conditional writes; the marketplace was retired (ADR 0006, 0008) |
| D10 | `python-jose` → PyJWT | **Done in Phase 2**; pip-audit reports no known vulnerabilities |
| D11 | FastAPI / framework modernisation | **Phase 11**, unless security or compatibility forces it earlier (finding #9) |
