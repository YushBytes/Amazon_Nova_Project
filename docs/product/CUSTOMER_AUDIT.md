# Customer journey audit (2026-12-23)

A browser walk-through of the running local stack (Docker Compose, local
`qwen3.5:4b`, real OCR and transcription), as a brand reviewer with no AI
background would use it. Isolated test account; a 9-second three-scene test
advert (own brand, a rival brand, an end card **without** the required
"Terms apply" disclaimer); a two-rule brand policy. Screenshots are kept
outside the repository (they show only test data).

## What a customer can and cannot do today

| Task | Today | Problem |
| :-- | :-- | :-- |
| Create a project | Easy | - |
| Configure brand guidelines | Possible | Each rule asks for a "Category" typed as `lowercase_with_underscores`. There is no place to say *which brand names* are prohibited or allowed. |
| Upload an advert | Easy | - |
| Understand what is analysed | Partly | The coverage list is accurate but sits above the findings, before any answer. |
| Identify actual issues | Hard | One on-screen object for 3 s becomes **3 identical cards** (one per sampled second). There is no "N issues need attention" summary. |
| Why each issue matters | Missing | Cards show the model's sentence only. The rule's own text, which is what the customer wrote, is not shown with it. |
| Locate issues in the video | Good | The timeline markers and frame boxes work. |
| Understand uncertainty | Partly | It says "model judgment", but nothing tells the reviewer which findings are confirmed by exact evidence and which need a person. |
| Recommended corrective action | Missing | Corrections exist one level deeper, per finding, with no plain recommendation. |
| Approve / apply / verify corrections | Works | Verified end to end in the previous session. |
| Export a professional report | Weak | Counts only: no list of issues, no evidence frames, no per-rule outcomes, no actions or corrections. Model calls, tokens and "test-provider results" are shown at the top level. |

## Accuracy failure found in the walk-through

The rule **"Show the 'Terms apply' disclaimer"** was reported **Seen, first at
6.0 s**. The end card read "CONTOSO FIZZ - Taste the summer"; no disclaimer
appears anywhere. The local OCR read all four on-screen lines exactly. A
required *text* was judged by the vision model rather than checked against
the recognised text, so a missing disclaimer passed. For an advertiser this
is the most damaging kind of error: a false "all clear" on a mandatory item.

## Misleading or stale claims

- Homepage: "Policies & knowledge - PLANNED", and "Planned next: per-project
  brand policies, retrieval ..., agent workflows ..., audio and on-screen-text
  analysis. None of these exist yet." All of these ship.
- Homepage: "Review - BUILT (API)". A full review UI exists.
- Homepage "Evidence" section explains raw fields (`frame_number`,
  `bounding_box`) rather than what a reviewer gets.

## Industry workflow (public information, not market validation)

Ad-review practice (agency QA, broadcaster clearance, retailer brand
guidelines) consistently separates: mandatory items (legal lines,
disclaimers, end cards), prohibited items (rival or unlicensed marks,
restricted products), and a human sign-off with an audit trail. Reviewers
work from a list of issues with time ranges, not frame-by-frame detections.
No customer has been interviewed; nothing here claims demand.

## Priorities derived from this audit

1. Check required and prohibited on-screen **text** deterministically against
   OCR (fixes the false "Seen").
2. Let a rule name prohibited and allowed **brand names**, and use the
   close-up reading to confirm brand findings or flag an allowed brand.
3. Consolidate per-frame findings into **issues with time ranges**, each
   answering what, where, when, which rule, why, how certain, what to do,
   and review status.
4. Results page: summary first; engineering details collapsed.
5. Report: executive summary, issue list with evidence, per-rule outcomes,
   corrections and verification, limitations; integrity data collapsed.
6. Homepage: correct the stale claims.
