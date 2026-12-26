# NovaFlow

**Check a video ad against your brand's rules, fix what breaks them, and prove
the fix.** NovaFlow samples an ad's frames and runs a vision-language model,
text recognition and speech transcription on your own machine. It shows each
issue with the time, the place in the picture, the rule and the evidence. You
approve a blur, a mask or a cover image; it renders a **new** video and
analyses that video again to see whether the issue is gone.

**[See the project page](https://yushbytes.github.io/Amazon_Nova_Project/)** ·
**[Try me: review a sample advert](https://yushbytes.github.io/Amazon_Nova_Project/try.html)** ·
[Watch the recording](https://yushbytes.github.io/Amazon_Nova_Project/#recording) ·
[Measured results](https://yushbytes.github.io/Amazon_Nova_Project/#evaluation)

The project page is public and always on. "Try me" needs no account and
replays saved results of real local-AI runs; it is not live analysis. **The
application itself is not hosted**: run it on your own computer, below.

![A video result: the issue list, the player and the marked region](docs/screenshots/product/results-desktop.png)

- **Local and free by default.** `qwen3.5:4b` on Ollama, RapidOCR, Whisper and
  a small embedding model. No cloud account, no per-video cost.
- **Evidence before opinion.** Exact wording is checked against text that was
  actually read. A rule that could not be checked is never
  shown as passed.
- **A person decides.** Nothing is corrected without approval of that exact
  version, and the original upload is never changed.

## What it does

| Step | What you get |
| :-- | :-- |
| 1. Project | A private workspace. Add your own brand names so they are not mistaken for a rival's |
| 2. Brand policy | Versioned rules: what must not appear, what must appear, exact wording, allowed names, spoken phrases, file requirements |
| 3. Guidelines (optional) | Upload brand documents; results cite the matching passage |
| 4. Upload and analyse | One issue per item, with start and end time, region, severity, certainty and the reason |
| 5. Review workflow (optional) | A bounded assistant proposes the next steps; anything that creates or spends waits for approval |
| 6. Correct | Blur, solid mask or cover image, fixed or following a moving object, with a preview |
| 7. Verify | The corrected video is analysed again; the result says what was found, not "compliant" |
| 8. Report | An unalterable snapshot, printable or as CSV |

Without a policy, a project gets a general check for third-party branding,
unsafe content, offensive text and prohibited activity. Its findings are
*potential concerns*, not violations.

## Measured results

Real local model, `qwen3.5:4b`, on one laptop (6 cores, 15 GB RAM, integrated
Radeon GPU). All sets are small; read these as evidence of behaviour, not as an
accuracy guarantee.

| Check | Result |
| :-- | :-- |
| 10 synthetic adverts, 12 violations | all 12 found, 0 false alarms. One of the 12, a half-second claim, was missed by the previous build and prompted the fix, so only the other 11 are unseen evidence |
| One rival brand on 34 scored real photographs | precision 0.86 (0.65-0.95), recall 1.00 (0.82-1.00); same verdicts on a repeat run |
| Correction verdicts, including deliberate failures | 15 of 16 correct. The wrong one was a false failure, since fixed |
| Time | 6 s advert: 71 s. 18 s advert: 4.5-5.5 minutes |

Method, per-clip results and every known miss:
[`docs/quality/PRODUCT_QUALITY_REPORT.md`](docs/quality/PRODUCT_QUALITY_REPORT.md).
Speed, memory and how many people it can serve:
[`docs/quality/CAPACITY.md`](docs/quality/CAPACITY.md).

A two-minute [recording of the real application](https://yushbytes.github.io/Amazon_Nova_Project/#recording), with
captions, is on the project page.

**[Try me](https://yushbytes.github.io/Amazon_Nova_Project/try.html)** lets a visitor review the same sample advert
without signing in; the app has it on its home page too. It replays the saved results of real local-model runs
([`run.json`](site/media/try/run.json)); it does not run the AI.

## Quick start ($0)

Needs Docker Desktop (8 GB for its VM), Python 3.11+ and
[Ollama](https://ollama.com) 0.40+, and about 10 GB of disk.

```bash
python scripts/init_local_env.py   # random secrets into .env (git-ignored)
ollama pull qwen3.5:4b             # the vision model, about 3.4 GB
docker compose up --build -d       # then open http://localhost:3000
```

If the build stops with `invalid file request`, the folder is synced by
OneDrive, whose files Docker cannot read. Build from a copy, in PowerShell:

```powershell
$env:NOVAFLOW_BUILD_ROOT = python scripts/build_context.py; docker compose up --build -d
```

Everything binds to `127.0.0.1`, and nothing reaches AWS. Create an account,
then follow the setup steps on the project page. A fresh install has no users.
Optional local image generation: [`docs/operations/LOCAL_DEPLOYMENT.md`](docs/operations/LOCAL_DEPLOYMENT.md).
Health checks, backup, restore and rollback:
[`docs/operations/OPERATIONS.md`](docs/operations/OPERATIONS.md).

## Architecture

```
Browser ── Next.js frontend (:3000)
   │  HttpOnly session cookie + CSRF token; uploads go straight to storage
   ▼
FastAPI (:8000) ── accounts, projects, policies, uploads, results, reports
   │                accepts a job by writing it down, then answers
   ├── MongoDB ... records, job queue, frame results
   └── S3 API .... videos, frames, corrected outputs (SeaweedFS locally)
Worker ── claims jobs under a lease; a crashed worker's job is picked up again
   ├── FFmpeg ............. sampling, scene cuts, rendering corrections
   ├── RapidOCR, Whisper .. on-screen text, speech
   ├── Ollama ............. frame analysis, workflow planning
   └── OpenCV ............. tracking a moving region
```

| Layer | Technology |
| :-- | :-- |
| Frontend | Next.js 16, React 19, TypeScript (strict), Tailwind CSS 4, Radix UI, TanStack Query |
| Backend | Python, FastAPI, PyMongo (async), Pydantic, Argon2id, FFmpeg |
| AI | Qwen 3.5 4B (Ollama), RapidOCR, Whisper base.en, bge-small, Median Flow tracking, optional LCM image generation |
| Data | MongoDB 7, S3-compatible storage |
| Quality | pytest, Vitest, Playwright, axe, gitleaks, pip-audit, GitHub Actions |

**How an analysis works.** One frame per second (scene changes are an option).
Between those frames, text recognition alone looks four times a second for
wording the policy lists. Text is read first; unchanged frames are analysed once; the model checks each
remaining frame against the policy; its answers are validated and matched with
the text that was read; findings are grouped into issues that end at scene
cuts. Results become visible in one step, so a failed re-run never replaces a
good one. Decisions are recorded in
[`docs/architecture/decisions/`](docs/architecture/decisions/), most recently
[ADR 0032](docs/architecture/decisions/0032-evidence-first-issues-and-exact-corrections.md)
and [ADR 0033](docs/architecture/decisions/0033-access-links-text-probe-and-operations.md).

**Amazon Nova** (Bedrock) can replace the local model. That path is billed,
off by default, and has **never been run against the live service**; only its
request and response contract is tested.

## Security

Server-side revocable sessions, CSRF tokens and origin checks, ownership
checked on every route (404, never 403), Argon2id, shared rate limits, queue
limits, invitation-only sign-up in production, single-use recovery links,
uploads signed for one key and size, short-lived media links, a nonce
CSP. Text from documents, frames or speech is data and never selects a tool.
See [`docs/security/`](docs/security/) and
[`docs/quality/SECURITY_ASSESSMENT.md`](docs/quality/SECURITY_ASSESSMENT.md).

## Development and tests

```bash
uv pip sync backend/requirements-dev.lock      # hash-locked
cd backend && pytest                           # unit and FFmpeg tests
pytest -m requires_local_model                 # real models; not run in CI
cd ../frontend && npm ci && npm test           # Vitest
npm run test:e2e                               # Playwright, mocked API
npm run test:e2e:integration                   # Playwright, real backend
```

MongoDB tests need `MONGODB_TEST_URL` naming a disposable database, and
`NOVAFLOW_REQUIRE_INTEGRATION=1` turns a missing dependency into a failure, as
in CI. Against a running stack: `scripts/advert_evaluation.py` (accuracy),
`scripts/local_ai_journey.py` (whole journey), `scripts/audit_api.py`
(security), `scripts/compose_smoke.py` (kill, recover, persist).
Running parts by hand:
[`docs/operations/DEVELOPMENT_SETUP.md`](docs/operations/DEVELOPMENT_SETUP.md).
Settings: [`.env.example`](.env.example).

## Limits

- **It assists a reviewer; it does not certify.** No legal or regulatory
  review. An issue-free result means nothing was detected in the sampled
  frames.
- **One frame per second**: a logo or object visible for less than a second can
  be missed. Wording your policy lists is looked for more often.
- **Brand recognition is strongest when the name is readable.** Logos without
  text rely on a 4B model, which confused look-alike cans on real photographs.
- **Slow on a laptop**: several seconds per distinct frame, one video at a time.
- **English** for speech and guideline search. Text recognition can misread
  small or stylised lettering.
- **Corrections conceal; they do not repair.** Edges are hard, nothing is
  painted back in, and tracking stops rather than guesses.
- **No email service**: addresses are not verified, and a forgotten password
  needs a link from whoever runs the installation.
- **The application is not publicly deployed**; only the
  [project page](https://yushbytes.github.io/Amazon_Nova_Project/) is. What is verified, and what the owner must do
  first: [`docs/quality/DEPLOYMENT_READINESS.md`](docs/quality/DEPLOYMENT_READINESS.md).
  How: [`docs/operations/DEPLOYMENT_RUNBOOK.md`](docs/operations/DEPLOYMENT_RUNBOOK.md).

## Repository

| Path | Contents |
| :-- | :-- |
| `backend/` | API, worker, pipeline and tests |
| `frontend/` | Web application ([README](frontend/README.md)) |
| `scripts/` | Setup, demo, evaluation and audit tools |
| `infra/` | Demo proxy, and AWS templates that have never been deployed |
| `docs/` | [Documentation index](docs/README.md) |
| `DESIGN.md` | Visual specification |

No licence has been adopted yet, so all rights are reserved.
