# ADR 0032: Evidence-first issues, brand context and exact corrections

- **Status:** accepted (2026-12-24)
- **Extends:** ADR 0012 (review workflows), 0014 (corrections), 0015
  (verification), 0030 (text rules and issues)

## Context

An owner's 18-second advert with known ground truth exposed these defects:

| Observed | Root cause |
| :-- | :-- |
| A correction for 4-8 s left the rival can visible until 9 s, and verification failed | The window came from the last *sighting*; nothing knew the can stayed until the next cut |
| Evidence "at 8 s" was the picture at 8.46 s | FFmpeg `fps=1` rounds to the nearest frame, so samples were about half a second late |
| The advertiser's own names were flagged as competitors, with invented relationships | The model had no advertiser context, and the prompt invited a guess |
| One can became two issues; a five-second claim was reported at one instant | Close-up reading fragments ("ALCOLA") split the track; on-screen text was not used as per-frame evidence |
| Severities changed from frame to frame | The model's per-frame estimate was shown even when a rule sets the severity |
| A disclaimer that never appears was "seen" by the model | The model's word was accepted where text recognition could answer |

## Decision

1. **Sampling is exact.** `fps=N:round=up` returns the picture at each whole
   second. Scene cuts are measured per frame and published with the result.
2. **Text is evidence, per frame** (`text_evidence.py`). A listed phrase that
   is *read* on a frame is attached to the overlapping finding, or becomes a
   finding of its own. Matching is exact after look-alike folding (`I/l/1`,
   `O/0`); a cropped name is "partial" and never proves a listed one. Nothing
   is removed. Recognised text is never an instruction to a model.
3. **The advertiser's names are project data** (`brand_names`). They are quoted
   as data in the general check, are allowed under every rule, and set a
   finding aside only when they were read there. The policy prompt is
   unchanged: adding them made the local model's boxes worse (IoU fell from
   above 0.5 to 0.47 on the reference test).
4. **The general check reports potential concerns.** Third-party branding is
   "needs confirmation" and says that no relationship is known.
5. **One issue per item.** Findings are tracked by rule, compatible reading,
   place or motion, and scene cuts. The rule's severity wins; a model severity
   is labelled as an estimate.
6. **A correction covers the exposure.** Each issue suggests a region and a
   window that reaches the cut, or the next clean sample. Windows are half-open
   `[start, end)` and frame-exact. The agent proposes once per issue.
7. **Verification names the situation**: still present, visible outside the
   corrected time, no longer detected, others remain, insufficient evidence,
   analysis failed. The same item within one sample of the window counts as a
   failure. A success covers one correction only.
8. **Unexamined is not clean.** A rule with nothing found in a truncated or
   partly unreadable video is `incomplete`.
9. **Unchanged frames are analysed once.** A frame is reused only when it is
   byte-identical, or when no 16-pixel block changed by more than 20 of 255
   *and* the text read is the same. Compared with the frame first analysed, so
   slow change cannot accumulate.

## Consequences

- Results from the old sampler are not reused (extractor version in the
  fingerprint). Existing results, corrections and reports still open.
- One frame per second still misses anything shorter than a second.
- A static window longer than 30 s is allowed (up to 300 s); tracking is not.
