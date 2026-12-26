# Product quality report (2026-12-24)

> **Final build (ADR 0033), same day:** section 7 has the repeat runs after
> the text probe, invitations and operations tools were added. Where it
> differs from the sections above it, section 7 is current.

- **Baseline:** `c41229a`. **Decisions:** [ADR 0032](../architecture/decisions/0032-evidence-first-issues-and-exact-corrections.md).
- **Host:** one laptop (6-core Ryzen 5 5600H, 15 GB RAM, integrated Radeon GPU), `qwen3.5:4b@d8b0f5e9760c`, 38% CPU / 62% GPU.
- **Spend:** $0. No AWS or Bedrock call.
- Every AI figure is real local inference. Sets are small: evidence of behaviour, not a guarantee.

## 1. The owner's advert

18 s, silent, portrait. Ground truth: a RIVALCOLA can 4-9 s; "Guaranteed
accuracy" 9-14 s; "AI findings require human review" never shown; NovaFlow and
NOVA are the advertiser. This clip was used for tuning, so it is a regression
case, not an accuracy measurement.

| | Before | After |
| :-- | :-- | :-- |
| General check | 9 detections; NOVA and NovaFlow flagged as competitors; an invented Coca-Cola link | One potential concern: third-party branding "RIVALCOLA", 0:04-0:09, needs confirmation |
| Policy check | The can split in two; the claim at one instant; the model "saw" the missing notice | Exactly three issues: the can 0:04-0:09, the claim 0:09-0:14, the notice not found |
| Severity | Changed between frames | The policy's own, on every issue |
| Suggested correction | Ended at the last sighting (8 s) | 4.0-9.0 s, to the scene cut |
| Verification | Failed, without saying why | "No longer detected; others remain", and the remaining issues are correctable in turn |
| Model calls (policy) | 24 | 16 |

## 2. Held-out adverts

`scripts/advert_evaluation.py` renders 10 adverts with invented brands that
were never used for tuning, uploads them to the running stack and scores what
the API returns. The same script ran on the old build and the new one. Raw:
[before](../evaluation/adverts-v1-before.json), [after](../evaluation/adverts-v1-after.json),
[after, repeated](../evaluation/adverts-v1-after-repeat.json).

The final build ran the set a second time under a different policy name (the
name is part of the prompt, so the model's answers differ). Every rate below
was the same except region IoU, 0.47 then 0.46.

Covered: compliant ad, rival can, small poster, moving can, half-hidden name,
prohibited claim, missing notice, several violations at once, an unlisted
third brand, a half-second claim, three scenes, silence, speech.

| Policy check, 12 events in 10 clips | Before | After |
| :-- | --: | --: |
| Event precision (95% CI) | 0.85 (0.58-0.96) | **1.00** (0.74-1.00) |
| Event recall (95% CI) | 0.92 (0.65-0.99) | 0.92 (0.65-0.99) |
| Event F1 | 0.88 | **0.96** |
| False-positive rate, 19 clean rule checks | 5.3% | **0%** |
| One item reported as several issues | 1 | **0** |
| Mean time overlap | 0.70 | **0.82** |
| Mean region IoU | 0.36 | **0.47** |
| Frame precision / recall (31 positive frames) | 0.86 / 1.00 | 0.91 / 1.00 |
| Rule severity applied correctly | 100% | 100% |

| Other checks | Before | After |
| :-- | :-- | :-- |
| General check, compliant ad | The advertiser flagged | Nothing flagged |
| General check, rival can / unlisted brand | Two vague items each | One item each, named "ZESTRA" / "MERIDIAN", needs confirmation |
| Spoken "guaranteed results" (1 clip) | Found | Found |

**Known misses**
- The half-second claim (2.2-2.7 s) fell between samples. The old build caught
  a glimpse only because its samples were half a second late, and it reported
  the wrong time. At one frame per second, anything shorter than a second can
  be missed.
- Region overlap is moderate. Where the name was read, the box follows the
  words rather than the whole product; adjust it before approving.
- The model still marked the advertiser's can on three frames of one clip.
  They are set aside with the reason, not dropped, and are not issues.
- The model's answers move with the wording of the policy. One clip under a
  third name drew an extra model finding, which exposed a real defect: a
  rival's name read elsewhere had "confirmed" the advertiser's own can. Fixed,
  with a test; both runs re-scored unchanged.
- Brand recognition without readable text was not improved here. On real
  photographs the previous build had precision 0.86, recall 1.00; not repeated
  ([ADR 0030](../architecture/decisions/0030-text-rules-and-reviewable-issues.md),
  42 photographs).

## 3. Corrections and verification

Rendering, checked **frame by frame** on real FFmpeg output: mask, blur and
cover image, windows 4-9 s and 7.5-10 s. Every frame inside the window is
corrected, no frame outside it changes, and the rest of the picture stays
within re-encoding noise (6 of 6 tests).

Verdicts after a second real analysis:

| Correction | Expected | Result |
| :-- | :-- | :-- |
| Rival can masked for part of its time | Fail, and say why | "Visible outside the corrected time", with the timestamps |
| Same can, suggested time | No longer detected; the claim remains | Correct |
| The claim blurred in that corrected video | No longer detected; the missing notice remains | Correct, and the first correction is kept |
| Owner's advert: can masked 4.0-9.0 s | No longer detected; others remain | Correct |
| Owner's advert: claim blurred 9.0-14.0 s in that video | No longer detected; the missing notice remains | Correct |

The first three were run on both held-out passes, with the same verdicts.
The owner's final video was compared with the original frame by frame: 432 of
432 frames present, 120 of 120 corrected in each window, none outside
them, and at most 1.01 of 255 mean difference in the rest of the picture.


Verdicts correct: 8 of 8. The sample is far too small for an error rate.

## 4. Performance

| | Before | After |
| :-- | --: | --: |
| Model calls, 10 held-out adverts (62 s of video) | 62 | **30** (-52%) |
| Time for those 10 adverts | 746 s | **582 s**, repeat 469 s (-22% to -37%) |
| Owner's advert, policy check, in the stack | about 290 s | 265-270 s as a host process; 319 s in the stack while test suites ran beside it. **Not a clear gain** |
| Owner's advert, general check | 376 s | 169 s (host process, not the stack) |

Where the saving comes from: unchanged frames are analysed once (picture *and*
text must match), and a close-up is not re-read when text recognition has
already settled it. Coverage is unchanged: every sampled frame still gets a
result. One model answer takes 8-45 s, and that is what limits speed. Text
recognition costs about 0.7 s per frame.

| Final build, in the stack | Measured |
| :-- | --: |
| 6 s advert, model not loaded / loaded | 97 s / 71 s |
| Upload and accept a 6 s clip | 2-4 s |
| Correct, render and re-verify, 6 s held-out advert | 61-97 s |
| Correct, render and re-verify, 18 s owner advert | 231-292 s |
| API p50 / p95, one client | 8-12 ms / 10-15 ms |
| API p50 / p95, 20 clients (about 75 requests/s, no errors) | 180-212 ms / 594-671 ms |
| Peak memory: worker / database / storage / frontend / API | 347 / 316 / 141 / 119 / 89 MiB |
| Peak worker CPU | 9 of 12 threads (text recognition, FFmpeg) |
| Vision model | 3.2 GB, 38% CPU / 62% GPU |

API figures are slower than the 2026-12-22 run (p50 about 100 ms at 20
clients). The owner's other project was running at the same time; the cause is
measured in [CAPACITY.md](CAPACITY.md): the test client and Docker's path through
Windows, not the app. One worker analyses one video at a time; further uploads queue.

The model stays `qwen3.5:4b`; the smaller candidate failed its benchmark
([ADR 0031](../architecture/decisions/0031-model-benchmark-qwen3-vl-2b.md)).

## 5. Defects found and fixed in this round

| Defect | Regression test |
| :-- | :-- |
| Samples about 0.5 s late | `test_extractor.py` |
| Correction ended at the last sighting | `test_issues.py`, `test_remediation_edits.py` |
| Own brand flagged as a rival | `test_issues.py`, `test_text_evidence.py` |
| One item split into several issues | `test_issues.py` |
| Unchecked frames could look clean | `test_text_rules.py` |
| Verification could not say why it failed | `test_verification_evidence.py` |
| The page kept saying "Not analysed" after a review workflow ran the analysis | `workflows.test.tsx` |
| Another item's text "confirmed" the advertiser's own can | `test_issues.py` |
| The model calling the advertiser's can a rival, or noting "not visible", counted as an issue | `test_issues.py` |
| A rule read "Findings" when all of them had been set aside | `videos.test.tsx` |
| Phase badges, endpoint paths, internal budgets and ids in the product | `navigation.test.tsx`, page review |

## 6. Verification of the previous build (`eb4c2cb`)

| Check | Result |
| :-- | :-- |
| Backend, real MongoDB and FFmpeg required | 1,886 passed, 0 skipped |
| Real local models: vision, planner, image generation | 8 passed |
| Frontend unit tests; lint, format, types, build | 300 passed; clean |
| Browser, mocked API | 56 passed, 2 device-specific skips |
| Browser, real backend, scripted model | 40 passed |
| Browser, real model, the owner's advert, sign-up to report | Completed |
| Accessibility (axe, WCAG 2.2 A/AA), 15 pages at 3 widths | 1 rule flagged on phones: timeline marks closer than 24 px. The previous/next and time buttons are the full-size equivalent |
| API security probe, development and production mode | 52/52 and 52/52 |
| Demo proxy probe, loopback only | 28/28 |
| Worker killed mid-analysis; full restart | Recovered on attempt 2; all data intact |
| Database backup restored into an empty server | Every collection count equal |

Not checked: screen readers and Windows High Contrast by a person, Amazon Nova,
any cloud infrastructure, more than one worker.

## 7. Final build: brief text, repeats, photographs

**The half-second miss.** Its cause was sampling: the claim was on screen from
2.2 to 2.7 s and the model saw 2.0 and 3.0 s. Now, when a policy lists exact
wording, text recognition alone also looks four times a second, and a moment
with listed wording becomes an extra analysed frame ([ADR 0033](../architecture/decisions/0033-access-links-text-probe-and-operations.md)).
This was chosen because of that miss, so the clip that showed it no longer
counts as unseen evidence. The other nine were not looked at while building it.

| Policy check, 12 events in 10 clips | Previous build | Final build |
| :-- | --: | --: |
| Event precision (95% CI) | 1.00 (0.74-1.00) | 1.00 (0.76-1.00) |
| Event recall (95% CI) | 0.92 (0.65-0.99) | **1.00** (0.76-1.00) |
| Event F1 | 0.96 | **1.00** |
| Found / missed / false alarms | 11 / 1 / 0 | **12 / 0 / 0** |
| Events in the nine clips that did not drive the change | 11 of 11 | 11 of 11 |
| False-positive rate, 19 clean rule checks | 0% | 0% |
| Mean time overlap / mean region IoU | 0.82 / 0.47 | 0.79 / 0.45 |
| Frame precision / recall (31 positive frames) | 0.91 / 1.00 | 0.91 / 1.00 |
| Model calls | 30 | 31 |

A perfect score on 12 events means "at least about 0.76", not "never wrong".
The half-second claim was reported at 2.25-2.50 s (true: 2.2-2.7 s), and the
suggested correction runs from the last clean frame to the next, so it covers
the whole appearance. The run took 1,151 s because an unrelated training job was
using the laptop's processor and memory; it is not a speed figure
([raw](../evaluation/adverts-v1-2026-12-24-text-probe.json)).

Corrections in the same run: a mask that was deliberately too short failed; the
suggested time passed; a blur on that corrected video also passed and kept the
first correction. The failed one still had its item detected inside *and*
outside the corrected time, but the advice mentioned only the region. It now
names both, with a test.

**The recorded demonstration (a further 12 s synthetic advert).** All three
planted violations were found with the right times. The model also raised one
false alarm, a clinical claim during a scene that shows none. It is marked
"Needs your confirmation", and it is left in the recording.

Correcting the rival can showed two things:

| Attempt | Result |
| :-- | :-- |
| Blur | **Still visible.** The name was gone, but the model still recognised the red can |
| Solid mask | No longer detected; the other issues remain |

A failed blur now suggests a mask, and suggested regions have a wider margin,
because the first one left a strip of the can uncovered.

**The owner's advert, repeated on the final build.** The same three true
issues, no false alarm. The first attempt at correcting the can failed for a
wrong reason: on one covered frame the model wrote that a "NOVA" can "is not
RIVALCOLA branding". The issue list already set such self-denials aside; the
verdict did not. Both now use the same rule, a listed name read on the item
always overrides it, and the denial stays in the evidence. On the rebuilt
application the can (mask, 4-9 s) and then the claim (blur, 9-14 s, in the
corrected video) both passed. Checked frame by frame: 432 of 432 frames
present, 120 of 120 corrected in each window, nothing changed outside them, and
the original file is byte-identical.

Across both rounds 16 corrections were judged, and 15 verdicts were right. The
wrong one is the false failure above, right on the rerun. No correction that
had failed was ever reported as successful.

**Photographs, repeated.** 42 licensed photographs, one rival brand, same
scoring as before; 8 are ambiguous and not scored
([raw](../evaluation/real-v2-brand-check-2026-12-24.jsonl)).

| 34 scored photographs | Precision (95% CI) | Recall (95% CI) | F1 | False alarms | Misses |
| :-- | :-- | :-- | --: | --: | --: |
| Model alone | 0.72 (0.52-0.86) | 1.00 (0.82-1.00) | 0.84 | 7 | 0 |
| Issues shown to the reviewer | **0.86** (0.65-0.95) | **1.00** (0.82-1.00) | **0.92** | 3 | 0 |

Every photograph got the same verdict as in the previous run. Four false
alarms are set aside because an allowed name was read. The three left have no
readable name, so they say "needs confirmation". Mean 42 s a photograph, 95th
percentile 71 s.

**What these sets do and do not cover.** Covered: small and half-hidden
names, movement, three scenes, permitted and unlisted brands, clean adverts,
look-alike cans, and real photographs. Not covered: real advert footage, more
than one rival brand on real pictures, crowded or fast-cut edits, and
languages other than English. No representative real video with a licence that
allows this was available. A logo without readable text that is visible for
less than a second can still be missed. The model does not inspect every frame.

## 8. Verification of the final build

| Check | Result |
| :-- | :-- |
| Backend, real MongoDB and FFmpeg required | 1,909 passed, 0 skipped (1,915 on 2026-12-26, after D-015 and D-016) |
| Real local models: vision and planner | 6 passed |
| Real image generation | **2 skipped**: it needs about 4 GB of free memory and 1.7 GB was free. They passed on `eb4c2cb`, and that code has not changed |
| Frontend unit tests; lint, format, types, build | 306 passed; clean |
| Browser, mocked API | 58 passed, 2 device-specific skips |
| Browser, real backend, scripted model | 40 passed |
| Browser, real models | The recorded demonstration, from upload to report |
| Every page at four screen sizes | 64 visits, no error |
| Accessibility (axe, WCAG 2.2 A/AA), 15 pages at 3 widths | No violation. The timeline finding on phones is fixed |
| API security probe / demo proxy probe, production mode | 52/52 / 28/28 |
| Worker killed mid-analysis, then a full restart | Recovered on attempt 2; all data intact |
| Backup restored into new volumes, then started | Same sign-in, same issues, videos identical |
| Dependencies | JavaScript: 0 advisories. Python: 1, Pillow CVE-2026-137940, no fix published and the affected module is not used ([assessment](../security/DEPENDENCY_SECURITY.md)) |

Not checked: screen readers and Windows High Contrast by a person, Amazon Nova,
any cloud infrastructure, a real tunnel, more than one worker.
