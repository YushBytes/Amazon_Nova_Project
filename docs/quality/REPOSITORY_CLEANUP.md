# Repository cleanup (quality audit, 2026-12-22)

**Baseline:** `6e791c1`, 458 tracked files.

**Rule followed:** remove only what is proven unused. History, ADRs,
migrations, tests and data stay.

## Before and after (tracked files)

```
                    6e791c1   after
backend/              142      140   -safety.py, -s3_trigger.py
docs/                 112      113+  +evaluation run, +quality/ (this audit)
frontend/             178      179   +scripts/ui-crawl.mjs
scripts/                7        8   +audit_api.py
infra/, .github/        4        4
root files             15       12   -analyzer_nova.py, -prompts.py, -test_frame.jpg
total                 458      456 (before docs/quality)
```

## Removed, with evidence

| Item | Why it was safe | Guard |
| :-- | :-- | :-- |
| `backend/safety.py` | Never imported. It built a raw module-level boto3 client, which the project forbids | `test_dependencies.py`; the bare-client test allowlist was shrunk |
| `backend/s3_trigger.py` | An unreferenced Lambda stub with no deployment definition | `test_dependencies.py` |
| root `analyzer_nova.py`, `prompts.py` | Superseded prototype; `python backend/analysis_provider.py IMAGE --bedrock` replaces it | CLAUDE.md §2.1 |
| root `test_frame.jpg` | A third-party promotional image with unclear rights, used only by the prototype | - |
| `strands-agents` dependency | Never imported; ADR 0012 rejected it | locks regenerated: runtime 90 -> 73 packages |
| `BEDROCK_GUARDRAIL_*` in `.env.example` | Read only by the deleted `safety.py` | - |

Each removal is recoverable from history (`git show 6e791c1:<path>`).

## Kept deliberately

- Historical audits and roadmaps (`PROJECT_AUDIT.md`, `RELEASE_CHECKLIST.md`,
  `IMPLEMENTATION_ROADMAP.md`, `planning.md`) are dated engineering records.
  `AI_ARCHITECTURE.md` is marked historical, with pointers to ADRs 0019-0028.
- `migrate_frames.py`, `migrate_projects.py` and `recover_jobs.py` are
  active operator tools with tests.
- The flat `backend/` module layout (68 modules) is a working architecture
  with one owner per collection. Moving files would churn imports and
  history for no behavioural gain.

## Ignore coverage (verified with `git status --ignored`)

These are ignored and never tracked:
- `.env`, `.venv/`, `node_modules/`, `.next/`;
- coverage data, `graphify-out/`, `.claude/`, `__pycache__/`;
- `tsconfig.tsbuildinfo`.

`backend/.dockerignore` keeps tests, caches and local data out of images.

## Line endings (D-012)

`.gitattributes` now normalizes text to LF on checkout. This changed no
content and makes fresh Windows clones pass the format check.
