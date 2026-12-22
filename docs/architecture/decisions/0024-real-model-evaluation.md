# ADR 0024: Real-model evaluation with local inference

- Status: **Accepted** (agent, owner directive 2026-12-21).
- Spend: **$0.** Every number below came from local inference on the
  development host (ADR 0021 hardware).

## Context

The Phase 9 harness had only ever run the scripted test provider, so
NovaFlow had no model accuracy figure at all. Its dataset-v1 draws coloured
rectangles as stand-ins for objects. That is fine for testing the matcher,
but meaningless for a real model, which correctly sees "a red rectangle",
not a competitor logo.

## Decision

1. **dataset-v2** (`backend/evaluation/dataset-v2.json`).
   - OpenCV renders scenes: a textured room, a table, soda cans, signs and a
     knife.
   - 14 test clips and 3 dev clips at 1280x720.
   - Clips are scored against a brand **policy** in the dataset: no
     Northwind Cola, no weapons, no alcohol aimed at children.
   - Our own brand's can (CONTOSO FIZZ) and neutral signs are drawn as
     **unscored distractors**, so false positives are measured. Four test
     clips contain nothing to find.
   - The harness gained a scene renderer, the policy path, and a billing
     gate that only stops Bedrock.
2. **planner-v1** (`backend/evaluation/planner-v1.json`). 14 labelled
   workflow states, each with the set of next actions a reviewer accepts.
   `python agent_planner.py --evaluate` scores the model's **first**
   proposal and the final step after validation.
3. **`evaluation_suite.py`**. Measures:
   - OCR character error rate and exact-line rate on 12 generated lines;
   - English transcription word error rate on 6 synthesized sentences;
   - tracking IoU on 5 generated motion scenarios.
4. Results are committed under `docs/evaluation/`, with the model id
   (`name@digest`), dataset SHA-256, matcher version and host.

## Results (2026-12-21, `qwen3.5:4b@d8b0f5e9760c`, Ollama 0.40.22)

**Frame analysis, dataset-v2 test split.** 43 frames, 0 failed, IoU
threshold 0.3 (`docs/evaluation/dataset-v2-test-qwen3.5-4b.json`).

| | TP | FP | FN | Precision | Recall | F1 |
| :-- | --: | --: | --: | --: | --: | --: |
| All | 26 | 7 | 7 | 0.79 | 0.79 | 0.79 |
| competitor_branding | 9 | 6 | 6 | 0.60 (95% CI 0.36-0.80) | 0.60 | 0.60 |
| unsafe_content | 8 | 1 | 1 | 0.89 | 0.89 | 0.89 |
| prohibited_activity | 9 | 0 | 0 | 1.00 (95% CI 0.70-1.00) | 1.00 | 1.00 |

- Event recall was 0.91. Latency was a mean of 15.7 s per frame (p95
  27.0 s).
- **No false positive on any distractor or empty clip.** Our own brand's
  can, "SUMMER SALE", "OPEN DAILY" and the empty room produced no findings.
- **Every false positive had the right category and lay inside the object.**
  The box was tighter than the annotation: for example, the words
  "NORTHWIND COLA" on a sign instead of the whole sign (t10, IoU about 0.2),
  or one region of a can. Each such case counts once as a false positive and
  once as a false negative. The model's errors here are **localization
  extent, not detection**. At this IoU threshold that halves
  competitor_branding's score.

**Workflow planning.** 14 states (`docs/evaluation/planner-v1-qwen3.5-4b.json`).

- First proposal valid and correct: **13/14 (0.93)**.
- Final step correct: **14/14**, all planned by the model, with no rule
  fallback.
- Mean 5.2 s per decision.
- The miss (p08): the model proposed remediations when all findings were
  low severity. Validation rejected it ("no findings at severity high"),
  and the model replanned to `finish`.

**Local engines** (`docs/evaluation/local-engines.json`):

| Engine | Result |
| :-- | :-- |
| OCR (RapidOCR PP-OCRv6) | character error rate 0.0; 12/12 exact lines |
| Transcription (Whisper base.en, Windows SAPI voice) | word error rate 3.0%; real-time factor 0.45 |
| Tracking (ADR 0025) | mean IoU 0.92-0.996 on 5 scenarios; the cut and leave-frame cases stop correctly |

Both transcription "errors" were normalization: "twelve" became "12" and
"flavour" became "flavor". That matters because audio phrase rules match
exact words (ADR 0020): a rule for "twelve years" would miss "12 years".
This is recorded as a limitation.

## What these numbers are not

- **Not real-world accuracy.** The inputs are clean synthetic drawings,
  14-43 items per measure, with wide confidence intervals.
- **Not Amazon Nova's accuracy.** No Nova call has been made. A local 4B
  model says nothing about Nova, and the reverse holds too.
- Not a guarantee: no finding does not mean compliant (unchanged product
  rule).

## Reproduce

```bash
ollama pull qwen3.5:4b
cd backend
ANALYSIS_PROVIDER=ollama python evaluation.py --dataset evaluation/dataset-v2.json --split test --no-save
AGENT_PLANNER=local python agent_planner.py --evaluate
python evaluation_suite.py --out ../docs/evaluation/local-engines.json
```

## Addendum (2026-12-21): detection vs localization, and two A/B tests

The Phase 9 matcher counts a right finding with a tight box as one false
positive **and** one false negative. `evaluation_localization.py` keeps the
questions apart:

- **Semantic detection:** per frame and category, ignoring boxes.
- **Localization:** best same-category IoU per detected truth, and whether
  the box contains the truth's centre.

Same 43 dataset-v2 test frames, one run each, raw lines in
`docs/evaluation/localization-v2-*.jsonl`:

| Variant | Semantic P / R | Boxes | Mean IoU | IoU >= 0.5 | Contains centre | Mean s/frame |
| :-- | :-- | --: | --: | --: | --: | --: |
| ADR 0021 box wording, 896 px | 1.00 / 1.00 (33/33) | 23 | 0.377 | 35% | 65% | 15.0 |
| **"enclose the WHOLE object", 896 px (adopted, `local-box-v2`)** | 1.00 / 1.00 | 27 | **0.481** | **44%** | **82%** | 15.4 |
| whole-object wording, 640 px | 1.00 / 1.00 | 30 | 0.384 | 23% | 83% | 13.5 |

Conclusions:

- On these clean scenes the 4B model's **semantic detection is perfect**.
  The earlier F1 of 0.79 was the IoU coupling.
- Asking for the whole object improves box quality (mean IoU +0.10, box
  contains the centre +17 points) at no detection cost.
- 640 px is 12% faster but halves the share of boxes at IoU >= 0.5, so the
  default stays at **896 px**. Speed is not bought with accuracy.
- Boxes are still loose (mean IoU 0.48). Localization, not recognition, is
  the local model's limit. The adapter rewrite revision is part of the
  reuse fingerprint, so old results are not reused under the new wording.

## Addendum (2026-12-21): first real photographs (real-v1), kept separate

**Dataset.**

- 19 Wikimedia Commons photographs, each CC BY, CC BY-SA, CC0 or public
  domain, with licence and author per image (`backend/evaluation/real-v1.json`).
- Not redistributed: `scripts/fetch_eval_images.py` downloads them and
  checks each file's SHA-256.
- 9 images of real Coca-Cola packaging, chosen to vary: hand-held, motion
  blur, Chinese script, a small can on a busy table, a crowded event, a
  bottle row, a label close-up.
- 4 knife photographs, one in use with the handle occluded.
- 6 decoys: Pepsi, Red Bull, craft beer, and a monkey holding a Pepsi can.
- Policy: no Coca-Cola (other brands are allowed); no knives or weapons.
- Labels: one annotator (the agent) drew whole-object boxes against a 10%
  grid, so expect about +/-20 units of error.

**Results** for `qwen3.5:4b`, 896 px, one run each, scored by
`evaluation_localization.py`:

| Prompt | Semantic P / R / F1 | Decoys falsely flagged | Mean IoU | IoU >= 0.5 | Contains centre | Mean / p95 s |
| :-- | :-- | :-- | --: | --: | --: | :-- |
| local-box-v2 | 0.75 / 0.92 / 0.83 | 4 of 6 | 0.605 | 58% | 90% | 20.2 / 34.3 |
| **local-box-v3 (adopted)** | **0.80 / 0.92 / 0.86** | **3 of 6** | **0.737** | **74%** | **95%** | 26.8 / 46.3 |

`local-box-v3` adds: one entry per separate object, and "attribute a brand
only when its name is legible or its own logo is clearly recognisable". On
the synthetic set it changed nothing semantically (33/33, 0 false
positives), gave every finding a box (33 against 27), and kept mean IoU at
0.479. Latency rose 8-33%, because more objects get their own entries.

**What it shows:**

- Real Coca-Cola packaging was recognized in **9/9** images, including
  Chinese script, blur and a small can in clutter.
- Knives: 3/4. It missed a butter knife spreading margarine.
- The main real-world weakness is **brand confusion on decoys**. A
  monochrome Pepsi can and a hand-held Red Bull were still called the rival
  brand, and a Red Bull tray was called "unsafe content". On these images
  the model treats a soda can as evidence of the named brand too readily.
  A reviewer must confirm brand findings. The product already says
  findings are model judgments, not proof.
- 19 images is far too few for an accuracy claim: precision 0.80 rests on
  15 findings. These are indicative only. Synthetic and real results are
  reported separately and never combined.

## Addendum (2026-12-22): close-up second look, and what it did not fix

**Why.** Brand confusion on decoys (above) is the main real-world AI weakness.
An offline experiment cropped each brand finding and asked the model one
brand question: "what brand is legible, and is it Coca-Cola?". It
answered correctly on both decoy findings ("diet pepsi", "Red Bull") and
on 12 of 13 real ones.

**What shipped** (`LOCAL_PROMPT_REVISION = local-box-v3+look1`,
`LOCAL_SECOND_LOOK`, default on). For each boxed finding attributed to a
rule (at most 4 per frame), the local model sees a padded, full-resolution
crop plus the rule's own title and description. It returns the text it can
read and a yes/no judgment. Usage counts toward the frame's tokens. A
failure records nothing and never fails the frame.

**Measured on the shipped path** (real-v1, `real-v1-local-box-v3-look1.jsonl`):

| | Result |
| :-- | :-- |
| Detection (unchanged, as designed) | P 0.80 / R 0.92 / F1 0.86, mean IoU 0.737 |
| Reading on the 3 spurious findings | "diet pepsi", "PEPSI", "Red Bull ENERGY DRINK": **3/3 correct** |
| Yes/no judgment on spurious findings | **2 of 3 wrongly "matched"**, even though the rule says Pepsi is allowed |
| Yes/no judgment on real findings | 12 of 17 matched. Misses: personalised "Share a Coke" bottles (read the names), a blurred logo ("Faca"), and one that read "Coca-Cola" yet answered no |
| Latency per frame | mean 26.8 -> 40.9 s, p95 46.3 -> 69.7 s on this finding-dense set; frames with no finding pay nothing |

**Decision.**

- The API and UI expose only the **reading**: "Close-up text" in the
  finding detail, stated as what the model read and to be compared with
  the rule. The judgment is stored for evaluation and never shown.
- No finding is removed, hidden or re-scored. Brand confusion is therefore
  **mitigated for the reviewer, not fixed in the detector**, and the
  precision above is unchanged.
- The rule-text judgment failed where the brand-specific question worked.
  Asking a 4B model to reason about a rule is less reliable than asking it
  to read. A future revision could derive a brand question from the rule;
  it must be re-measured before it is shown.
- Set `LOCAL_SECOND_LOOK=false` to trade this evidence for speed.
