# Engineering overview

How NovaFlow works, why it is built this way, and where it is weak. Setup and
features are in the [README](../README.md).

## Motivation

A brand's rules are easy to write and slow to enforce: no rival logos, no
forbidden claims, a notice that must appear. Checking them means scrubbing
through footage. A vision model can help, but it is confident when it is wrong.
NovaFlow therefore treats every model answer as a claim that needs evidence, and
keeps a person in charge of every change.

## Architecture

```mermaid
flowchart TB
    U[Browser] --> N[Next.js frontend]
    U -- session cookie and CSRF token --> A[FastAPI]
    U -- signed upload, one key and size --> S[(S3-compatible storage<br/>videos, frames, outputs)]
    A --> M[(MongoDB<br/>accounts, policies, jobs, results)]
    A --> S
    M -- job claimed under a lease --> W[Worker]
    W --> S
    W --> F[FFmpeg / OpenCV]
    W --> R[RapidOCR / Whisper]
    W --> L[Ollama: Qwen 3.5 4B]
    W -. optional, never run live .-> Z[Amazon Nova on Bedrock]
```

Two processes share one Python codebase: an API that accepts work and answers
quickly, and a worker that does the slow part.

## Pipeline

| Step | What happens | Code |
| :-- | :-- | :-- |
| Upload | The browser sends the file to storage under a signed policy. The server copies it to a key the browser cannot write, and pins its identity | [`video_uploads.py`](../backend/video_uploads.py) |
| Claim | A worker claims the job, renews a lease, and carries a token with every write | [`pipeline.py`](../backend/pipeline.py) |
| Sample | One frame a second, plus moments where listed wording was read between frames | [`extractor.py`](../backend/extractor.py) |
| Read | Text recognition on frames; speech transcription | [`media_text.py`](../backend/media_text.py) |
| Judge | The model checks changed frames against the policy; the answer is parsed strictly | [`local_llm.py`](../backend/local_llm.py), [`detections.py`](../backend/detections.py) |
| Group | Findings become issues by rule, reading, place and scene cut | [`issues.py`](../backend/issues.py) |
| Publish | Results become visible in one write, only if every frame was checked | [`frame_store.py`](../backend/frame_store.py) |

Details: [video pipeline](architecture/VIDEO_PIPELINE.md).

## Approval and verification

1. A finding becomes a proposal. A person can change its method, region and time.
2. Approval names one exact revision. An edit after that needs a new approval.
3. FFmpeg renders a **new** file. The original is never written to.
4. The new file is analysed under the same policy version as the original.
5. Only [`verification.py`](../backend/verification.py) can set a verdict, and
   only from that second analysis. Missing evidence gives "could not tell",
   never a pass.

The assisted review follows the same idea. The local model proposes a step from
a fixed list; code validates it; anything that runs a model or creates something
stops for approval ([`agent.py`](../backend/agent.py)).

## Decisions and trade-offs

| Decision | Why | Cost |
| :-- | :-- | :-- |
| Local open-weight models by default ([ADR 0021](architecture/decisions/0021-local-vision-language-analysis.md)) | No per-video cost, and videos stay on the machine | Slow, and a 4B model makes mistakes |
| Text evidence before model opinion ([0032](architecture/decisions/0032-evidence-first-issues-and-exact-corrections.md)) | The model once "saw" a notice that was not there | Small or stylised lettering can be misread |
| MongoDB as the job queue ([0006](architecture/decisions/0006-data-store-responsibilities.md)) | One durable store; no message broker to run | Jobs are polled; an interrupted job may run again |
| Results published per attempt ([0009](architecture/decisions/0009-frame-results-in-mongodb.md)) | A failed re-run cannot replace a good result | More rows and a cleanup step |
| Server-side sessions, not signed tokens ([0007](architecture/decisions/0007-server-side-sessions.md)) | Signing out really ends a session | A database read on each request |
| Immutable policy versions ([0010](architecture/decisions/0010-versioned-brand-policies.md)) | An old result keeps its meaning | Every change is a new version |
| Concealment, not repainting ([0014](architecture/decisions/0014-owner-corrected-remediation.md)) | Predictable and easy to check | Visible hard edges |

All 33 records: [architecture/decisions/](architecture/decisions/).

## Choosing and measuring models

`qwen3.5:4b` was kept because the smaller candidate failed. On 24 end cards it
gave 24 valid answers, against 10 from `qwen3-vl:2b-instruct`
([ADR 0031](architecture/decisions/0031-model-benchmark-qwen3-vl-2b.md)). Exact
wording was moved from the model to text recognition, which was both faster and
exact on that set.

Evaluation uses adverts made for the purpose and licensed photographs, scored by
scripts, with raw outputs kept in [evaluation/](evaluation/):

- 10 adverts, 12 violations: 12 found, no false alarm. One clip prompted a fix,
  so 11 count as unseen. With so few events, the 95% interval still starts at 0.76.
- 34 photographs, one rival brand: precision 0.86, recall 1.00. The three false
  alarms had no readable name, so each asks for confirmation.
- 16 correction verdicts: 15 right, including corrections made to fail.

Method and every known miss: [quality report](quality/PRODUCT_QUALITY_REPORT.md).

## Problems solved

| Problem | Cause | Fix |
| :-- | :-- | :-- |
| A half-second claim was missed | It fell between two sampled frames | Text recognition alone also looks four times a second for listed wording |
| The advertiser's own can was flagged as a rival | The model's opinion was enough | Allowed names are read on the item, and the finding is set aside with the reason |
| A blurred can was still recognised | Hiding the name does not hide the product | The check reports the failure and suggests a solid mask |
| A mask followed the background, not the moving item | Tracking began at a different moment from the finding | The region and start time now come from the same sighting |
| The worker failed on every database call after the first | The database client was tied to a closed event loop, and test fakes hid it | One long-lived loop, and tests on the real path |

The first four were found by running the real model, not by the
automated tests. Full list: [defect register](quality/DEFECTS.md).

## Limits and next steps

**Limits:** small evaluation sets with no real advert footage; one rival brand
on real pictures; sub-second logos without text can be missed; English only; one
video at a time on a laptop; no cloud path tested live; no screen-reader check by
a person.

**Next, in order of value:** measure on licensed real adverts and more brands;
run a larger model on a proper GPU and compare; verify email addresses before any
open sign-up; validate the AWS path under an agreed budget.
