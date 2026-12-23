# ADR 0030: Text-checked rules and reviewable issues

- Status: **Accepted** (agent, owner directive 2026-12-23: product optimization).
- Spend: **$0.** All measurements are local (`qwen3.5:4b@d8b0f5e9760c`,
  RapidOCR PP-OCRv6-small, Ryzen 5 5600H, 15.3 GB RAM, Radeon RX 5500M via Vulkan).

## Context

A browser audit (`docs/product/CUSTOMER_AUDIT.md`) found two product failures:

1. A "must appear" rule for the disclaimer "Terms apply" was reported **Seen**
   on an advert that never showed it. Required items were judged by the
   vision model alone, although local OCR had read every line exactly.
2. Results listed one card per sampled second, so one object for 3 s was 3
   identical "issues". Nothing said why a finding mattered, how sure the
   system was, or what to do.

The main measured real-photo weakness (ADR 0024) is brand confusion on
look-alikes: a Pepsi can called the prohibited Coca-Cola. The close-up
"second look" reads the decoy's name correctly, but its yes/no judgment was
unreliable, so it was shown as evidence only.

## Decision

1. **Listed text on visual rules.** "Must appear" and "Must not appear"
   rules may list exact text (`phrases`). When OCR ran, the outcome is
   decided by the recognised on-screen text, matched as whole words with the
   transcript normaliser (ADR 0020). A required text is **observed only if it
   was read**. If the model claims it saw the text, the outcome says so and
   asks for a check by eye; it never passes. Without OCR the model decides,
   and the outcome says the text was not checked. `checked_by` records which.
2. **Allowed names** (`allowed_phrases`, "must not appear" only), for
   example the advertiser's own brand. A brand finding whose close-up reads
   only an allowed name and no listed prohibited name is **set aside**. It is
   kept, shown in its own group, and never deleted. A close-up that reads a
   listed name marks the finding "confirmed by a close-up". Unreadable or
   unlisted text changes nothing.
3. **Issues** (`issues.py`, `GET /videos/{id}/issues`), derived at read time
   from stored frames and rule outcomes:
   - consecutive sampled frames of one rule in overlapping regions (IoU ≥ 0.1,
     gap ≤ 2 s) become one issue with a time range, and every finding stays
     listed;
   - a missing required item, a failed file rule, a prohibited or missing
     spoken phrase, and listed text read on screen with no visual finding
     are issues too;
   - "why it matters" is the customer's own rule text;
   - certainty is qualitative with its basis: `text_confirmed`,
     `close_up_confirmed`, `needs_confirmation`, `allowed_name_read`,
     `measured`, `transcript`;
   - the recommended action is a fixed template filled with observed times;
   - each issue shows the newest live correction of its findings.
4. Rules saved without the new fields keep their exact content hash.

## Evidence

**Required text, model vs recognised text** (`evaluation_text_rules.py`,
`docs/evaluation/text-rules-v1.json`). 24 synthetic end cards, 12 with the
disclaimer and 12 without, including look-alike wording. Sizes run from 16 px
to 44 px, with low-contrast grey, a busy background, blur σ ≤ 2.5 and three
fonts. One run each.

| Decision path | Disclaimer present, found | Missing disclaimer passed as present | Mean time per card |
| :-- | :-- | :-- | :-- |
| Vision model (`required_observed`) | 12/12 | **7/12** (95% CI 32-81%) | 12.25 s |
| **Recognised text (adopted)** | **12/12** | **0/12** (95% CI 0-24%) | 0.46 s |

The model "saw" the disclaimer on a card with no small print at all (a08).

**Brand names on the close-up reading** (real-v1, stored readings,
`scripts`-free offline replay). See the held-out check in the addendum below
before relying on it.

| Policy of use | Precision | Recall |
| :-- | :-- | :-- |
| Today (no use) | 9/11 = 0.82 | 9/9 |
| Drop a finding whose close-up shows other text (**rejected**) | 7/7 = 1.00 | 7/9 = 0.78 |
| Set aside only when an **allowed** name is read (adopted) | 9/9 = 1.00 | 9/9 |

The rejected variant drops personalised "Share a Coke" bottles and a blurred
logo. That is the silent recall loss the product must never trade for
precision. real-v1 was used to tune earlier prompts, so these numbers are
**not held-out evidence**.

## Rejected alternatives

- Replacing the vision model with a detector for text checks: OCR is already
  local, measured, 25x faster and exact.
- Letting the close-up yes/no judgment remove findings: measured unreliable
  (ADR 0024).
- Fuzzy text matching: it is not reproducible, and it confuses "Terms" with
  "Terms apply".

## Limits

- OCR misses small, stylised, moving or partly hidden text. A missing
  required text therefore reads "not found; check by eye", never "proven absent".
- Allowed names help only when the close-up reading is legible.
- Issues inherit every limit of the findings beneath them: sampled frames,
  model judgment, loose boxes.

## Addendum (2026-12-24): held-out check of the allowed-name set-aside

**Dataset.** `real-v2` (`backend/evaluation/real-v2.json`): 42 new Wikimedia
Commons photographs, collected after the decision above and **never used for
tuning**. 17 show Coca-Cola, 17 do not (five Pepsi settings including a
"Pepsi-Cola" cream soda, "Cola Gaza" in a Coke-like script, Sierra Mist,
ginger ale, an energy-drink wall, plain cans), and 8 ambiguous images are
analysed but not scored. Policy: no Coca-Cola (listed names "Coca-Cola",
"Coke"); allowed "Pepsi". Shipped path: `qwen3.5:4b`, local-box-v3 + close-up,
896 px. Raw rows: `docs/evaluation/real-v2-brand-check.jsonl`.

**Label correction, stated openly.** v035 (the energy-drink wall) was
labelled "no Coca-Cola". The run flagged it, and the close-up read
"Coca-Cola". A person then checked by eye and found small Coca-Cola cans in
the top-right corner. The label was wrong and is corrected in the manifest
(`label_corrections`). The JSONL keeps the run-time label, and both scores
are reported.

| Image-level, brand rule | Precision | Recall |
| :-- | :-- | :-- |
| Raw findings, run-time labels | 17/25 = 0.68 (95% CI 0.48-0.83) | 17/17 = 1.00 |
| Issues (set-aside), run-time labels | 17/21 = 0.81 (0.60-0.92) | 17/17 = 1.00 |
| Raw findings, corrected label | 18/25 = 0.72 (0.52-0.86) | 18/18 = 1.00 (0.82-1.00) |
| **Issues (set-aside), corrected label** | **18/21 = 0.86 (0.65-0.95)** | **18/18 = 1.00 (0.82-1.00)** |

- Four of the seven raw false positives were set aside, each because the
  close-up read the allowed name "Pepsi". **No true finding was set aside.**
- The remaining false positives: a partial read "PEP", which is not a whole
  word, so the finding is kept; a bottle with no close-up reading; and
  "Cola Gaza", which no rule allows and which is a fair look-alike for a
  person to judge.
- **The 0.90 precision target is not met.** At this sample size the
  interval still spans 0.65-0.95. Recall holds at 1.00, because set-aside
  never removes anything.
- Latency was a mean of 30.6 s per image (p95 52.9 s) on this host. That
  includes the close-up second look on every brand finding.
