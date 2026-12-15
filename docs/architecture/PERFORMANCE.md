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
