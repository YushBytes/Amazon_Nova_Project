# Post-audit engineering closure (2026-12-22)

This continues the [quality audit](README.md); it does not repeat it. Each
section records only new execution evidence.

## 1. D-008 worker recovery: root cause proven, not a code defect

**Instrumentation added** (`backend/worker.py`, permanent):
- A non-job worker phase slower than 60 s is logged by name
  (`Worker phase workflow took 73s; recovery sweeps wait for it`).
- An event loop blocked for more than 5 s is logged.
- Tests: `test_a_slow_phase_is_logged_by_name` and
  `test_a_blocked_event_loop_is_logged`.

**Controlled replay** of the failing order (rebuild, API probe, then the
smoke test at the default 300 s lease):

| Time (UTC) | Event |
| :-- | :-- |
| 16:58:39 | probe 52/52 |
| about 16:59:20 | worker SIGKILLed mid-analysis |
| 17:04:22 | reclaimed, **5 min 1 s after the kill** |
| 17:05:05 | completed |

Smoke PASS. Neither instrument fired.

**Root cause of the original failure: the host was asleep.** The worker log
had no "Recovery sweep" line between 12:51 and 13:19:23. That line prints
whenever a sweep scans anything, so no sweep ran for 23 minutes. The
Windows System event log explains why:

```
12:55:24  Kernel-Power 42           The system is entering sleep. Sleep Reason: Button or Lid
13:19:12  Kernel-General 1          system time changed ... Time Delta: 1414779 ms
13:19:17  Power-Troubleshooter 1    Sleep Time 12:55:23  Wake Time 13:19:16
13:19:23  worker                    Reclaimed abandoned job ... (7 s after wake)
```

The lease lapsed while the host slept. The smoke script's wall-clock
deadline expired during the sleep. On wake, the worker's next sweep
reclaimed the job within 7 s. No code change is needed.

## 2. D-006 reviewer assistance through the running product

`scripts/second_look_journey.py`, run on the Compose stack with the local
`qwen3.5:4b`:
- **Clip:** 6 s built from three real-v1 photographs: diet Pepsi and Pepsi
  decoys, and a real Coca-Cola can.
- **Policy:** the real-v1 rules ("No Coca-Cola, Pepsi allowed").

| Run | LOCAL_SECOND_LOOK | State | Analysis | Findings | Close-up text |
| :-- | :-- | :-- | --: | :-- | :-- |
| on | true | completed | 57.3 s | 2 (Coca-Cola, 0:04 and 0:05) | "Coca-Cola", "Coca-Cola" |
| off | false | completed | 51.2 s | same 2 | none |
| repeat | false | completed | 51.3 s | same 2 | none |
| repeat | true | completed | 51.3 s | same 2 | "Coca-Cola", "Coca-Cola" |

Raw results: `docs/evaluation/second-look-stack-{on,off}.json`.

**In the browser (Edge):** selecting the 0:04 finding shows the row
*Close-up text "Coca-Cola" — what the model read on a close-up of the
region. Compare it with the rule.*

The screenshot is not committed: it contains a real-v1 photograph, and
those are never redistributed.

**Trade-off:**
- On this clip (one boxed finding per unique frame; repeated stills are
  reused, ADR 0028) the cost was **0-6 s on about 51 s (0-12%)**.
- On the finding-dense real-v1 photographs the cost was **+52% mean**
  (26.8 -> 40.9 s per frame).
- The cost scales with boxed, rule-attributed findings; frames without one
  pay nothing.
- The decoys were not flagged in this clip, so the "reads the true brand on
  a false finding" path stays evidenced by the real-v1 run (3/3), not by
  this one.

**D-013 found and fixed:** Compose never passed `LOCAL_SECOND_LOOK` to the
containers, so the documented switch did nothing in the stack. Fixed in
`compose.yaml`; the off runs above prove it now works.

## 3. Repository tree, inventory and size (measured)

```
Amazon Nova/                 tracked files (469 + 5 added by this closure)
├── .agent/          1      skills doc (video-audit)
├── .github/         2      ci.yml, security.yml
├── backend/       141      68 flat modules, tests/, evaluation/, Dockerfile, locks
├── docs/          128      current + historical (index: docs/README.md)
├── frontend/      179      Next.js app, e2e/, scripts/
├── infra/           2      cloudformation/storage.yaml, iam_policy_least_privilege.json
├── scripts/        10      setup, smoke, probes, journeys, preflight
└── root files      10      .env.example .gitattributes .gitignore .gitleaks.toml
                            AGENTS.md CLAUDE.md DESIGN.md PROMPTS.md README.md
                            compose.yaml compose.test.yaml
```

- **Root inventory:** 11 tracked root files (listed above) and 7
  directories. The old root prototype (`analyzer_nova.py`, `prompts.py`,
  `test_frame.jpg`) is gone.
- **Working tree:** 12.3 MB tracked (images 8.0 MB, text 4.3 MB).
- **Local `.git`:** 34 MB (27.2 MiB of loose objects, unpacked).
- **GitHub:** 11,469 KB as reported by the API.
- **Largest file:** `docs/screenshots/final-review/review-desktop-06-finding-selected.png` (removed 2026-12-26, it showed an old interface),
  1.3 MB.
- **Cleanup evidence:** [REPOSITORY_CLEANUP.md](REPOSITORY_CLEANUP.md),
  458 -> 456 tracked files before the audit documents; locks went from 90
  to 73 runtime packages.

## 4. Security preparation (all independently executable items done)

**Read-only GitHub posture:**
- no Actions secrets or variables;
- secret scanning enabled with push protection, **0 alerts**;
- the full-history gitleaks job passes.

**The 21st.dev key is not in the Git history.** Every diff was searched and
no key material was found. The exposure happened outside Git, so
revocation is the only remedy.

**`scripts/preflight.py` (new)** runs all 76 configuration loaders the API
and worker run at startup, prints every refusal, and never prints a value.
Measured:
- **bare production:** exactly 4 refusals (`JWT_SECRET_KEY`,
  `S3_BUCKET_NAME`, `PROJECT_STORE_CUTOVER`, `FRAME_STORE_CUTOVER`);
- **complete production configuration:** 0 refused;
- **all 12 blocklisted keys:** refused, and none of the long values is
  echoed (`backend/tests/test_preflight.py`).

**Owner instructions:**
[OWNER_CREDENTIAL_ACTIONS.md](../operations/OWNER_CREDENTIAL_ACTIONS.md)
now includes this verification step and the posture table.

## 5. Dependency licensing: uncertainty resolved

Rescan of the 73-package runtime lock, recorded in
[LICENSING_AND_VERSIONING.md](../LICENSING_AND_VERSIONING.md):

| Item | Resolution |
| :-- | :-- |
| `py-rust-stemmers` (PyPI metadata empty) | **MIT**. The wheel bundles a LICENSE (© 2024 qdrant); upstream reports MIT; the embedded CycloneDX SBOM lists only permissive Rust crates |
| `ffmpeg-python` (licence field empty) | **Apache-2.0** (classifier + upstream) |
| `httpx2-jsfetch` | BSD-3-Clause; emscripten-only marker, never installed |
| MPL-2.0 | named: `certifi`, `tqdm` (used unmodified) |
| 48 optional npm platform binaries (were "unknown") | all declared in the lock file: MIT 21, Apache-2.0 13, and 14 LGPL-3.0-or-later (libvips, dynamically loaded by `sharp`) |
| LCM Dreamshaper v7 lineage | ONNX and LCM are MIT. Dreamshaper 7 and SD 1.5 are **CreativeML OpenRAIL-M**. Whether its use restrictions survive distillation is a **legal** question: applied conservatively (no weight redistribution) |
| `qwen3.5:4b` (kept as default) | Apache-2.0 (`ollama show --license`) |

No application licence was adopted.

## 6. Deployment configuration and exact public-deployment blockers

**Verified offline:**
- `docker compose config`: valid, base and test overlay.
- The image ships FFmpeg 7.1.6 and ffprobe, and runs as uid 10001
  (non-root) with a liveness health check.
- `actionlint` passes on both workflows.
- IAM policy is valid JSON: 8 statements, and the only wildcard is the
  explicit deny on non-TLS transport.
- **`cfn-lint` (first run ever) found D-014,** two errors that would have
  made a real deployment fail. Both are fixed (exit 6 -> 0), and CI now
  runs cfn-lint 1.64.0.

**Exact remaining blockers to a public deployment, in order:**

1. **Credentials (owner).** Confirm `JWT_SECRET_KEY` rotation and 21st.dev
   key revocation (OWNER_CREDENTIAL_ACTIONS.md §1-2).
2. **Licence (owner).** The repository is all-rights-reserved until one is
   adopted.
3. **Cloud authorization (owner).** The spend ceiling is $0. Any AWS
   resource, Bedrock call or hosting needs an approved plan
   (`docs/operations/CLOUD_VALIDATION_PLAN.md`).
4. **Deployment target (owner, CLAUDE.md §9 q9).** No task, service or
   container definition exists for the API and the worker (two
   processes, one image).
5. **Production configuration not provisioned.** `scripts/preflight.py`
   refuses 4 settings in a bare production environment. Also required:
   - a managed `MONGODB_URL`;
   - `CORS_ALLOWED_ORIGINS` for the real domain;
   - `TRUSTED_PROXY_COUNT` behind a load balancer;
   - TLS and a domain;
   - substituting the 14 `${...}` placeholders in the IAM policy.
6. **Analysis provider.** Choose one:
   - `ollama`: needs a host with the model, reachable on a private
     address; there is no free continuous option;
   - `bedrock`: billed, never called, default model id undecided
     (§9 q6).
7. **Storage never deployed.** The template is now lint-clean but has never
   been created in an account, so S3 policy enforcement is unverified on
   real AWS.
8. **Release gates (owner).** Manual screen-reader and Windows High
   Contrast checks, walkthrough approval, and any tag or release.
