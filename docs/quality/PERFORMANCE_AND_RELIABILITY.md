# Performance and reliability (quality audit, 2026-12-22)

> **Update 2026-12-24:** [PRODUCT_QUALITY_REPORT.md](PRODUCT_QUALITY_REPORT.md) has
> current timings, memory and API latency.

**Host:** one Windows 11 laptop (Ryzen 5 5600H). Ollama offloads about 62% of
`qwen3.5:4b` to the integrated Radeon GPU (`ollama ps`: "38%/62% CPU/GPU",
corrected 2026-12-23; earlier text said CPU-only). Docker Desktop, the local
Compose stack (single API process, single worker).

These numbers describe **this host and this configuration only**. They must
not be extrapolated to production scale.

## API latency (`backend/loadcheck.py`, 400 requests per endpoint, 0 server errors)

| Endpoint | c=1 p50 / p95 / p99 ms | c=20 p50 / p95 / p99 ms | c=20 req/s |
| :-- | :-- | :-- | --: |
| `/health/live` | 7.4 / 8.9 / 10.0 | 98 / 411 / 508 | 135 |
| `/auth/session` | 8.1 / 11.4 / 14.6 | 103 / 369 / 504 | 135 |
| `/projects` | 8.5 / 10.1 / 12.3 | 107 / 358 / 525 | 140 |
| `/projects/{id}/videos` | 8.7 / 14.1 / 20.0 | 115 / 387 / 561 | 123 |
| `/projects/{id}/analytics` | 12.4 / 14.7 / 17.2 | 119 / 372 / 513 | 123 |
| `/policies` | 10.4 / 13.4 / 15.6 | 94 / 317 / 535 | 152 |

At concurrency 20, throughput levels off at about 120-150 requests/s. That
is the limit of one Uvicorn process; latency grows by queueing, not by
errors.

## Page load (production build, Edge, desktop 1920x1080, `frontend/scripts/ui-crawl.mjs`)

| | DOMContentLoaded | load |
| :-- | --: | --: |
| Landing `/` | 304 ms | 327 ms |
| Authenticated pages (13 routes) | 99-168 ms | 116-198 ms |

The UI crawl recorded **0 console errors, page errors, failed requests or
unexpected HTTP errors** across 60 page visits at 390, 820, 1366 and
1920 px.

## AI latency (local CPU model)

| Work | Measured |
| :-- | :-- |
| One frame, `qwen3.5:4b`, 896 px, local-box-v3 | mean 26.8 s, p95 46.3 s (real-v1) |
| The same with the second look (shipped default) | mean 40.9 s, p95 69.7 s on this finding-dense set; frames without findings pay nothing |
| Image generation, 512 px | 26-44 s per image, peak about 5.6 GB |

Analysis is compute-bound: one worker processes one frame at a time. CPU-only
figures (no GPU) are in `docs/operations/FINAL_DEPLOYMENT_ARCHITECTURE.md`. Use
`LOCAL_SECOND_LOOK=false` to trade the evidence for speed.

## Reliability

| Scenario | Result |
| :-- | :-- |
| Worker SIGKILLed mid-analysis, 30 s lease (`compose_smoke.py`) | reclaimed, completed on attempt 2: **PASS** |
| Same, default 300 s lease, instrumented | reclaimed 5 min 3 s after the kill, completed: **PASS** |
| Same, after the D-011 fix | **PASS**; `/health/worker` never reported 0 live workers in 80 samples |
| Restart of mongo, s3, api, worker and frontend | account, project, video, result and media bytes all intact (range and full reads): **PASS** in every run |
| Clean clone, own volumes and secrets | smoke **PASS**, API probe 52/52 |
| One earlier run at the 300 s lease | reclaimed after about 28 min: the host was **asleep** from 12:55:24 to 13:19:16 (Windows Kernel-Power 42 / Power-Troubleshooter 1); reclaimed 7 s after wake (D-008, closed) |
| MongoDB unreachable | readiness 503 and session routes 503 (not 401); the integration browser suite covers this with an API whose MongoDB is down (earlier rounds) |
| Model unavailable | a frame fails with a recoverable `LOCAL_MODEL_*` code and a recovery hint (`test_local_analysis`, ADR 0028) |
| Queue full | 503 `queue_full`, from an atomic global pool (`job_slots`) |

**Known limits:**
- Execution is at-least-once: an interrupted job re-runs from the start.
- Delivery is polled every 5 s.
- One API process and one worker, so there is no horizontal-scale evidence.

## Verdict

**Reliability: CONDITIONAL PASS.** Recovery and persistence work in every
instrumented run. The one failure was the host sleeping (D-008), and
nothing has run on real infrastructure.
