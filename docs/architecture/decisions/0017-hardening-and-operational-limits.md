# ADR 0017 — Hardening: shared rate limits, backpressure, observability, dependencies

- Status: **Accepted** (agent, under the owner's delegated authority of
  2026-12-19), upgrade Phase 11. No deployment.

## Decisions

1. **Shared rate limits** (`shared_limits.py`). Credential limits (per
   address) and the per-account login-failure budget count in MongoDB
   `rate_limits`: fixed windows, atomic `$inc` upsert, SHA-256 keys (no IP or
   login stored), TTL cleanup. `RATE_LIMIT_BACKEND=mongodb` is the production
   default; production refuses `memory` unless
   `RATE_LIMIT_ALLOW_MEMORY_IN_PRODUCTION=true` (single process). A store
   outage degrades to the per-process limiter, never to no limit.
   Trade-off: a fixed window allows up to 2x the limit across a boundary.
   Verified: 30 concurrent requests against 10/minute on real MongoDB -> 10.
2. **Backpressure.** `pipeline.submit` refuses new analyses with 503
   `queue_full` and `Retry-After: 60` while `MAX_QUEUED_JOBS` (default 500)
   jobs are queued globally; checked before a slot is taken. Soft bound
   (concurrent submits can overshoot by their count); the per-account slot cap
   stays the hard atomic bound.
3. **Observability.** `X-Request-ID` on every response (a safe incoming id is
   kept; anything else replaced), attached to every log record;
   `LOG_FORMAT=json` emits one JSON object per line (time, level, logger,
   request_id, message; exceptions by type only). No new data is logged.
4. **Dependencies.**
   - Motor removed: `db.py` uses PyMongo's `AsyncMongoClient` (Motor is
     deprecated upstream). Full suite including real-MongoDB, aggregation and
     worker-process tests passes. A dead event loop's client is released, not
     closed (async close cannot run on a closed loop; dev inline mode only).
   - FastAPI 0.146.0 -> 0.168.3: the OpenTelemetry deprecation warning
     present since upgrade Phase 1 is gone (fixed by the upgrade, not
     suppressed). pip-audit: no known vulnerabilities in either lock.
   - ESLint stays on 10.17.0 (supported). ESLint 9 would satisfy the peer
     ranges of Next's bundled plugins but is out of support; the mismatch is
     upstream (plugins not yet declaring ESLint 10) and lint runs cleanly.

## Measured (this host, one uvicorn process, local MongoDB 7; 2026-12-19)

`python loadcheck.py --requests 400 --concurrency 1,20` (shared limiter on):

| Endpoint | c=1 p50 / p95 / p99 ms | c=20 p50 / p95 / p99 ms | c=20 req/s |
| :-- | :-- | :-- | --: |
| /health/live | 2.9 / 4.0 / 4.6 | 60.5 / 313.9 / 364.3 | 204 |
| /auth/session | 6.9 / 10.9 / 16.5 | 107.3 / 340.5 / 489.4 | 136 |
| /projects | 8.4 / 10.9 / 14.1 | 92.7 / 287.5 / 365.1 | 163 |
| /projects/{id}/videos | 9.8 / 13.6 / 15.9 | 88.2 / 300.8 / 409.4 | 158 |
| /projects/{id}/analytics | 10.0 / 12.7 / 13.9 | 103.5 / 339.3 / 475.6 | 144 |
| /policies | 8.1 / 10.2 / 11.5 | 92.9 / 273.8 / 388.6 | 166 |

Zero server errors. One process saturates at roughly 140-200 req/s on this
laptop; beyond that, latency grows rather than failing. Scale horizontally
(several API processes - now safe for rate limits) rather than extrapolating.

Fault (MongoDB stopped, then restarted): readiness 503 within its bounded
timeout; liveness stays 200 (it never touches the database); sign-in 503
`auth_unavailable`, not 500 or a false "wrong password"; ready again 2.5 s
after the database returned.

## Operational limits and alerting design (no alerting system deployed)

| Signal | Source | Alert when |
| :-- | :-- | :-- |
| Readiness | `GET /health/ready` | non-200 for 2 consecutive minutes |
| Live workers | `GET /health/worker` `live_workers` | 0 for 2 minutes while queued > 0 |
| Queue depth | `/health/worker` counts | > 80% of `MAX_QUEUED_JOBS` |
| 429 / 503 rate | logs (`Rate limit exceeded`, `queue_full`) | sustained spike vs baseline |
| Failed jobs | `/health/worker` counts | failed share of completed > 10% per hour |
| Bedrock spend | provider usage on jobs | daily tokens over the owner's budget |

Logs carry no payloads (passwords, tokens, analysis text, media URLs); alerts
should key on counts and request ids only.
