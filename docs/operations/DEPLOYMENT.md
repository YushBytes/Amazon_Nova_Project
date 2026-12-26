# Deployment (upgrade Phase 12, ADR 0018)

**Status: plan only. The application is not deployed.** (The static project
page is online: <https://yushbytes.github.io/Amazon_Nova_Project/>.) No cloud write is authorized.
Spend ceiling is $0 until the owner approves a specific plan. Before any
deployment the owner must approve the plan and ceiling in this document.
Credentials were answered on 2026-12-26 (docs/security/AUTHENTICATION.md §7).

## 1. Local stack (Docker Compose)

```bash
docker compose up --build          # http://localhost:3000
docker compose down                # keep data
docker compose down -v             # discard the local MongoDB volume
```

Services: `mongo` (mongo:7), `s3` (Moto 5.2.7, the same emulator the tests
use), `s3-init` (creates the bucket once), `api`, `worker` (same image,
`python worker.py`), `frontend`. Analysis uses the scripted test provider,
which is labelled in the UI as "Test provider - not Amazon Nova". The backend
refuses Moto (`S3_ENDPOINT_URL`) and the fixture provider when
`NOVAFLOW_ENV=production`, so this file can never act as a production
configuration.

Images:
- `backend/Dockerfile`: python:3.11-slim plus FFmpeg. Dependencies install
  from the hashed lock. The image runs as non-root uid 10001 and has a
  liveness HEALTHCHECK. Tests and local data are excluded (`.dockerignore`).
- `frontend/Dockerfile`: a two-stage Node 24 build. `NEXT_PUBLIC_*` values
  are build arguments and are public by design; never put a secret in them.
  The runtime image holds production dependencies only and runs as `node`.

Ports are published on `127.0.0.1` only. `S3_PUBLIC_ENDPOINT_URL` (dev only,
refused in production) makes the API sign upload URLs for `localhost:5000`,
the address the browser can reach. The API itself talks to `s3:5000`.

**Verified locally (2026-12-19, Docker 29.8.0):**
- Both images build. Every service is up; `/health/live`, `/health/ready`
  and `/health/worker` all return 200, with `live_workers: 1`.
- The API and worker run as uid 10001 and the frontend as `node`. The image
  contains no `.env`, tests or dev requirements, and its build history has
  no secrets. MongoDB is not published. The frontend sends a nonce CSP,
  `X-Frame-Options: DENY`, `nosniff`, a referrer policy and a permissions
  policy, and the API returns `X-Request-ID`.
- `python scripts/compose_smoke.py`, with `ANALYSIS_FIXTURE_DELAY_MS=1500
  JOB_LEASE_SECONDS=30` set on `up`: sign-up, then an upload straight to the
  emulator, then analysis. A `docker kill` of the worker mid-analysis (2
  frames in) was followed by a restart; the job was recovered and completed
  (attempt 2, `recovered_count` 1). After restarting mongo, api, worker and
  frontend, a fresh sign-in finds the project, video and result. **PASS.**
- The real-backend browser suite ran against the containers
  (`docker compose -f compose.yaml -f compose.test.yaml up -d`; the suite runs
  its own host workers on the published test MongoDB port): **39 passed**.
  That covers sign-up through policies, guideline retrieval, workflows,
  correction, verification and reports. That run predates the quality
  sweep added afterwards.
- The quality sweep (pages at 320, 768 and 1280 px) found and fixed two
  defects: a tab row overflowing at 320 px, and an unfocusable scroll region.
  On its final local run, 13 distinct pages passed every check (axe clean,
  no sideways scroll, LCP at most 312 ms, CLS at most 0.055). Two caveats:
  - The document reader was not covered, because the test read the URL before
    navigation finished. Fixed, and it now waits for the URL.
  - The run then failed while closing the browser with `ENOSPC`: the host disk
    was full.

  The corrected sweep is verified in CI, not locally.

**Limit of the local stack:** Moto keeps objects in memory, so restarting the
`s3` service loses uploaded media. MongoDB data survives in the `mongo-data`
volume. Real S3 is durable.

## 2. Proposed production topology (not provisioned)

Recommended option, kept deliberately simple: **AWS ECS on Fargate** in one
region, provided Bedrock Nova is available there (to be verified).

| Component | Choice | Why |
| :-- | :-- | :-- |
| API | ECS Fargate service, 2 tasks behind an ALB (HTTPS, ACM certificate) | Stateless; sessions and rate limits are in MongoDB (ADR 0007, 0017) |
| Worker | ECS Fargate service, 1+ tasks, no inbound traffic | Polls MongoDB under a lease, so it needs no queue service (§9 q9) and does not fit Lambda |
| Frontend | ECS Fargate service (same ALB, host rule) | `next start`; nonce CSP is generated per request, so no static export |
| Database | MongoDB Atlas (dedicated tier, private endpoint/peering) or a self-managed replica set | System of record (ADR 0006). DocumentDB is **not** assumed compatible; it would need testing first |
| Media | S3 bucket from `infra/cloudformation/storage.yaml` (public-access block, SSE, versioning, TLS-only, lifecycle) | Already written; never deployed |
| AI | Bedrock Converse, `BEDROCK_MODEL_ID` set to a regional inference profile where required | §9 q6 is still open |
| Secrets | AWS Secrets Manager → ECS task secrets (`JWT_SECRET_KEY`, `MONGODB_URL`) | Nothing in images, build args or the repository |
| IAM | Task roles from `infra/iam_policy_least_privilege.json` (placeholders substituted) | One role per service; the frontend has no AWS permissions |
| Network | VPC with private subnets for tasks; ALB in public subnets; S3 and Bedrock reached through VPC endpoints or NAT | No public task IPs |
| Logs / alarms | CloudWatch Logs (`LOG_FORMAT=json`), alarms per ADR 0017's alerting table | |

Rejected: Kubernetes (operational weight for three services), Lambda for the
worker (long leases), and SQS (the MongoDB queue already gives claim, lease
and fencing; see PIPELINE_ARCHITECTURE §8.6).

Required production settings: `NOVAFLOW_ENV=production`, `JWT_SECRET_KEY`,
`S3_BUCKET_NAME`, `CORS_ALLOWED_ORIGINS` (the frontend origin), and
`PROJECT_STORE_CUTOVER` and `FRAME_STORE_CUTOVER` (declared). Also set
`RATE_LIMIT_BACKEND=mongodb` (the default) and `TRUSTED_PROXY_COUNT=1` behind
the ALB. Serve the frontend and API under one registrable domain (for example
`app.` and `api.`), so the `SameSite=Strict` session cookie and the CSRF
origin check work.

## 3. Release, migration and rollback

1. CI builds both images on a tagged commit, then pushes them to ECR by
   immutable digest. A deploy job runs only on manual approval in a GitHub
   environment.
2. `python db_init.py` runs once as a one-off task. Index creation is
   non-destructive and skips on duplicates (CLAUDE.md §5).
3. Run `migrate_projects.py` / `migrate_frames.py` in dry-run mode first.
   Run them for real only on explicit owner approval, then declare the
   cutover variables.
4. Deploy with an ECS rolling update and circuit breaker. Rollback means
   redeploying the previous task-definition revision, since images are
   immutable.
5. Backups: Atlas continuous backup, or `mongodump` on a schedule; S3
   versioning. A restore must be rehearsed before go-live.

## 4. Cost model (researched 2026-12-19; no AWS account was queried)

> **Superseded in part (2026-12-21):** DEPLOYMENT_OPTIONS.md re-prices every
> item from the official AWS Price List, including the two figures marked
> secondary below (Nova Pro v1 confirmed; Nova 2 Lite is $0.00033/$0.00275
> in-region, $0.0003/$0.0025 global). It costs three options, and records
> that App Runner is closed to new customers and Nova Canvas is retired.

Every price below carries its source and a confidence label:
**official** means read on the provider's own page or docs, and
**secondary** means the official table did not load, so the figure comes
from consistent third-party summaries. Re-check secondary figures in the AWS
console before approving a budget. All are us-east-1 on-demand prices,
730 hours per month, before tax and free tiers.

| Item | Price | Source |
| :-- | :-- | :-- |
| Fargate Linux/x86 vCPU | $0.000011244 per vCPU-second (= $0.04048 per hour) | official, aws.amazon.com/fargate/pricing |
| Fargate Linux/x86 memory | $0.000001235 per GB-second (= $0.004446 per hour) | official, same page |
| Application Load Balancer | $0.0225 per hour + $0.008 per LCU-hour | official page, via search summary |
| NAT gateway | $0.045 per hour + $0.045 per GB processed | official page, via search summary |
| MongoDB Atlas M10 (2 vCPU, 2 GB, burstable) | $0.08 per hour, about $57 per month; backups and transfer extra | mongodb.com/pricing, via search summary |
| Bedrock Nova Pro v1 | $0.80 per 1M input tokens, $3.20 per 1M output tokens | **secondary** |
| Bedrock Nova 2 Lite | $0.30 per 1M input, $2.50 per 1M output | **secondary** (one source) |
| S3, CloudWatch Logs, public IPv4, Secrets Manager | not verified; small at this scale | - |

**Model availability (official, Bedrock docs):**
- **Nova Pro** (`amazon.nova-pro-v1:0`): lifecycle **Active**, image input supported, 300K context, 10K maximum output. In us-east-1 it is available in-region and through the geo profile `us.amazon.nova-pro-v1:0`. Its EOL is stated only as "no sooner than 12/4/2025", a date already passed. Retirement can therefore be announced at any time with the stated legacy period of at least 6 months, so watch the model card.
- **Nova 2 Lite**: in us-east-1 it is **not available in-region**, only through geo and global profiles, so it needs the `us.` or global prefix.
- Choosing the default model is still §9 q6 and is the owner's decision.

**Fixed infrastructure, minimal production footprint:**

| Component | Sizing | Per month |
| :-- | :-- | --: |
| API | 2 tasks × 0.5 vCPU / 1 GB | $36.04 |
| Worker | 1 task × 1 vCPU / 2 GB | $36.04 |
| Frontend | 1 task × 0.5 vCPU / 1 GB | $18.02 |
| ALB | 1 load balancer, about 1 LCU average | $22.27 |
| NAT gateway | 1 gateway (single AZ), 10 GB | $33.30 |
| MongoDB Atlas | M10 | $58.40 |
| **Subtotal** | | **≈ $204** |

The subtotal excludes the unverified items, Atlas backups and data transfer.
Saving options, not yet costed: an S3 gateway endpoint instead of NAT for S3
traffic, Graviton (ARM) Fargate, and Fargate Spot for the worker.

**Bedrock, which scales with usage.** Per analysed frame with Nova Pro v1:
- Input: a 1280 px frame is about 1,800 image tokens (from AWS's Nova v1
  resolution table), plus about 700 tokens of instructions, so about 2,500
  input tokens.
- Output: about 400 tokens is typical; the cap is 1,000
  (`BEDROCK_MAX_OUTPUT_TOKENS`).
- Cost: **≈ $0.0033 per frame** typical, $0.0052 at the output cap.
- At 1 fps, a one-minute video is about 60 frames, so **≈ $0.20 per video**
  ($0.31 at the cap). Each retry is billed again: the worst case multiplies by
  `AWS_MAX_ATTEMPTS` × `BEDROCK_MAX_ATTEMPTS`.

| Usage (one-minute videos per month) | Bedrock | Total with fixed infrastructure |
| --: | --: | --: |
| 100 | ≈ $20 | ≈ $224 |
| 1,000 | ≈ $200 | ≈ $404 |
| 10,000 | ≈ $2,000 | ≈ $2,204, plus more workers and a larger Atlas tier |

Nova 2 Lite bills a flat 230 tokens per image (official Nova 2 docs). At its
secondary prices that is about $0.0013 per frame, roughly 60% less, but it is
a model change that needs an evaluation run first (Phase 9 harness).

These are **estimates for planning, not quotes**: token counts are derived,
not measured, because no real Bedrock call has ever been made (spend $0).
The first authorized cloud step should measure real `inputTokens` and
`outputTokens` on a few frames (CLOUD_VALIDATION_PLAN.md). Those values are
recorded per frame by the pipeline.

Teardown: delete the ECS services and cluster, the ALB, NAT and VPC, then the
Atlas cluster after a final backup. Empty the S3 bucket only with owner
approval (its policy retains versions).

## 5. Acceptance state

| Item | State |
| :-- | :-- |
| Compose file, images, smoke, recovery, persistence, browser suite | **Integration-tested locally** (§1) |
| Cost model, model availability | Researched; secondary prices flagged (§4) |
| Live deployment, TLS, deployed browser journey | **Blocked**: needs owner authorization, a spend ceiling and credential remediation |
