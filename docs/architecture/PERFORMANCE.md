# Performance measurements

Local measurements on one development machine (Windows 11, `mongo:7` in Docker
Desktop, production Next.js build, single uvicorn process). **They say nothing
about production scale**; they exist to catch unbounded work and regressions.

## Upgrade Phase 2 (2026-12-14)

### Backend (30 runs each; median / p95)

| Operation | Median | p95 |
| :-- | :-- | :-- |
| Argon2id hash alone (64 MiB, t=3, p=4) | 63 ms | - |
| Sign-up (hash + insert + session) | 93 ms | 124 ms |
| Sign-in (lookup + verify + session) | 87 ms | 106 ms |
| Session check `GET /auth/session` | 5.9 ms | 7.0 ms |
| Project create | 7.9 ms | 8.6 ms |
| Project list, 30 projects, page of 20 | 8.4 ms | 11.2 ms |
| Project detail | 7.6 ms | 8.8 ms |
| List, 2,000-project owner, first page | 8.7 ms | 13.8 ms |
| List, 2,000-project owner, cursor page 2 (50) | 9.2 ms | 13.7 ms |
| List, 2,000-project owner, name sort | 8.5 ms | 9.9 ms |
| Search, 2,000-project owner | 16.0 ms | 17.6 ms |
| Summary counts, 2,000-project owner | 15.8 ms | 17.5 ms |

`explain()`: a page examines 21 keys / 21 documents; search examines all 2,000
of that owner's documents (the documented linear cost) and none of anyone else's.

Concurrency fix found by the browser suite: Argon2id ran on the event loop, so
parallel sign-ups queued behind each other and stalled every request. It now
runs in the thread pool; 8 concurrent sign-ups take 0.13-0.20 s each, and a
liveness probe during a hash answers immediately (regression test).

### Frontend (Lighthouse 12.8.2, mobile, median of 3 valid runs)

| Page | Applied throttling | Default simulation | Phase 1 (applied / simulated) |
| :-- | :-- | :-- | :-- |
| Landing | 95 (LCP 2.34 s, TBT 86 ms, CLS 0) | 92 (LCP 3.16 s) | 94 / 88 |
| Status | 96 (LCP 1.80 s, CLS 0.011) | 87 (LCP 3.99 s) | 93 / 86 |
| Sign-in | 98 (LCP 1.80 s, CLS 0) | 90 (LCP 3.62 s) | new |

Every page now renders per request (nonce CSP). Server time to first byte
measured with curl: landing 12 ms, sign-in 10 ms, status 10 ms (median of 15).
Lighthouse's applied-throttling TTFB (562 ms) is its simulated network.

JavaScript transferred on a cold load (compressed): landing 168 KiB, sign-in
187 KiB, status 229 KiB, dashboard 230 KiB, projects 245 KiB. (Phase 1 recorded
198 / 218 KiB for landing / status by a different method.) TanStack Query and
the session layer are the main additions on application pages.

Signed-in pages were not run through Lighthouse (it cannot carry the session).

## Upgrade Phase 3 measurements (2026-12-18, local only)

Windows 11 development host; API and one worker as separate processes;
MongoDB `mongo:7` in Docker; Moto S3; **fixture provider, so no model latency
is included**. A 60-second 1280x720 H.264 clip with audio (1.4 MB). These are
local figures, not production throughput.

| Measurement | Result |
| :-- | :-- |
| Upload start (`POST /projects/{id}/videos`, record + presign) | median 11.5 ms, max 14.9 ms |
| Browser-equivalent POST to storage (Moto, 1.4 MB) | median 18 ms |
| Finalize (HEAD, copy, read-back, record) | median 108 ms, max 115 ms |
| Claim latency (queued -> extracting) | 1.3 s for the first job (worker start + 1 s poll) |
| Fetch + probe + extract + store 60 frames (queued -> analyzing) | 2.2-3.8 s per job |
| Analysis + publication of 60 frames (fixture, concurrency 2) | 0.26-0.30 s |
| Three jobs, one worker, end to end | 10.7 s |
| `/health/live` while three jobs ran (12,819 requests) | p50 2.7 ms, p95 4.0 ms, max 104 ms |
| Worker process tree peak memory (incl. FFmpeg child) | 96 MB |
| Peak temporary disk per job | 3-6 MB |
| `GET /videos/{id}/findings` (60 frames, 21 findings) | p50 16 ms, p95 40 ms |
| `GET /projects/{id}/videos` | p50 24 ms, p95 26 ms |
| Decoded JS per page (dashboard / project / workspace) | 718 / 731 / 724 KB |

A first run showed a 2 s outlier on `/health/live`; repeating against
`127.0.0.1` removed it (Windows resolves `localhost` to IPv6 first), so it was
the client, not the API. Real Bedrock latency (seconds per frame) will dominate
analysis time and is unmeasured until the cloud validation run.

## Upgrade Phase 4 measurements (2026-12-19, local MongoDB 7, 200 runs each)

Prompt growth (characters of system instructions; ~4 characters per token):

| Policy | Characters |
| :-- | --: |
| Baseline (`baseline-v1`) | 1,669 |
| 1 rule, 60-character description | 2,165 |
| 5 rules, 120 | 3,201 |
| 10 rules, 200 | 5,221 |
| 30 rules, 100 | 8,701 |
| 18 rules, 400 | 11,413 |
| Hard cap (validation refuses more) | 14,000 |

Query latency (100 policies x 5 versions in the account; p50 / p95):
`list_owned` 9.3 / 12.5 ms; `get_owned` 1.5 / 1.9 ms; `list_versions`
1.8 / 2.7 ms; `get_version` (worker load) 1.4 / 1.7 ms; `projects_using`
1.3 / 1.6 ms; `project_policy_pin` (added to every submission) 1.4 / 1.9 ms.
