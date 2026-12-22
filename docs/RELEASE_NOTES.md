# NovaFlow release notes (DRAFT, not tagged)

Proposed version: **0.9.0**, a pre-1.0 release (see LICENSING_AND_VERSIONING.md). Nothing
is tagged or published until the owner approves.

## Highlights

- **Local-first hybrid AI ($0).**
  - The default analysis model is `qwen3.5:4b` on Ollama (ADR 0021).
  - Amazon Nova through Bedrock stays a billed, opt-in cloud mode, and has
    never been live-verified.
- **Model-driven review workflows.** The local model proposes each tool call.
  Deterministic validation, approvals and budgets decide (ADR 0022).
- **Persistent local storage.** SeaweedFS (S3-compatible, encrypted at rest)
  replaces the in-memory emulator (ADR 0023).
- **Real evaluation** (ADR 0024):
  - synthetic scenes: detection 33/33;
  - real Wikimedia photographs: detection F1 0.86, mean IoU 0.74;
  - planner: 14/14 correct final steps;
  - OCR character error rate 0.0; transcription word error rate 3%.
- **Tracking corrections.** A correction can follow a moving object, and the
  build is refused where tracking fails (ADR 0025).
- **Browser playback copies** for uploads browsers cannot decode (ADR 0027).
- **Local replacement-image generation** (LCM Dreamshaper v7, ONNX, CPU),
  verified with real inference and the full workflow (ADR 0026).
- **Spoken-phrase normalization**, so "twelve" matches "12" and "flavour"
  matches "flavor" (ADR 0020 addendum).
- **Bounded resources:** smaller context window, idle model unload,
  exact-duplicate frame reuse, and recovery hints (ADR 0028).

## Verified (2026-12-21 and 2026-12-22)

- **Backend:** 1,775 deterministic tests passed (real MongoDB and FFmpeg),
  plus the real local-model tests.
- **Frontend:** 273 unit tests passed.
- **CI:** all nine CI and Security jobs green on the release candidate commit.
- **End to end:** `scripts/local_ai_journey.py` passed on the Compose stack
  with real local inference. `scripts/compose_smoke.py` passed, killing a
  worker and restarting every stateful service.
- **Backup and restore:** MongoDB dump restored with identical counts;
  SeaweedFS volume restored and an encrypted object read back.
- **Accessibility:**
  - 15 pages with 0 axe WCAG 2.2 A/AA violations in Microsoft Edge.
  - Keyboard: every stop has a visible focus indicator (the video ring was
    fixed).
  - No overflow under forced colours, WCAG 1.4.12 text spacing or 320 px
    reflow (docs/ACCESSIBILITY_CHECKS.md).
- **Image generation** with the real model: 14/14 tests, and the full
  workflow inside the stack.

## Known limitations

- Local image generation (ADR 0026) is verified but slow (about 36 s per
  image on CPU, 5.6 GB peak) and cannot render text.
- The local model confuses similar soda brands. It flagged 3 of 6 decoys in
  real-v1, so brand findings need human confirmation.
- The evaluation sets are small (43 synthetic frames, 19 real photographs).
  The results are indicative, not real-world accuracy.
- Local inference takes about 15-27 s per frame on the development laptop.
- AWS mode, S3 and Bedrock have never been exercised against live services.
- Owner-only items remain open: credential rotation and revocation
  (docs/operations/OWNER_CREDENTIAL_ACTIONS.md), adopting the prepared
  licence (docs/proposed/), the tag, and a screen-reader pass.
