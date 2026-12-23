# Real-advert validation (2026-12-23/24)

Two short adverts went through the running local stack, with real local
inference (`qwen3.5:4b`), OCR and transcription, in a browser on an
isolated test account. One person checked every finding against the footage.

**Material.** Our own synthetic brand cards ("CONTOSO FIZZ"), plus two
held-out real-v2 photographs used under their licences and not
redistributed: a Coca-Cola can (pan and zoom, so the object moves) and a
Pepsi bottle. Voice-overs came from the local Windows speech synthesiser.
No customer material was used, and no customer has validated this.

**Policy.** "Contoso Fizz summer campaign" v1:
1. No competitor cola brands. Listed names: Coca-Cola, Coke. Allowed:
   Pepsi, Contoso Fizz.
2. Show the "Terms apply" disclaimer (required text).
3. No "guaranteed" in the voice-over (spoken phrase).
4. At most 30 seconds (file property).

## Results

| Advert | Ground truth | NovaFlow said | Correct? |
| :-- | :-- | :-- | :-- |
| **B, clean**: brand card, then an end card with "*Terms apply" (8 s) | No problem | No issues. Disclaimer read at 4.0 s. Voice-over transcribed exactly. Duration passes. | Yes |
| **A, problem**: brand card, Coca-Cola can at 4-9 s, Pepsi bottle at 9-13 s, end card without a disclaimer, "guaranteed" spoken (17 s) | Rival brand 4-9 s; missing disclaimer; prohibited claim | Rival brand **0:04-0:08**, confirmed by a close-up reading "Coca-Cola". **Required item not found**: disclaimer. **"guaranteed" heard**, with the quoted line. Duration passes. | Yes, after the fixes below |
| A: Pepsi bottle | Allowed brand | The model flagged it as a competitor. NovaFlow **set it aside** because the close-up read "PEPSI", an allowed name. It is kept and visible, not removed. | Model wrong; product right |

Processing time on this host: 74 s for the 8 s advert (8 frames) and 271 s
for the 17 s advert (17 frames, 2 reused). That is about 16 s per sampled
second of video.

## Corrections (the rival can, 4.0-8.9 s, "Follow the object")

| Attempt | Verification on the re-analysed output | By eye |
| :-- | :-- | :-- |
| Blur over the model's box | **Not resolved:** still detected in 5 of 5 covering frames | The box blur (radius capped at 20 px) leaves the logo readable on a large region |
| Solid mask over the model's box | **Not resolved:** 1 frame still matched | The mask hid the wordmark, but the rest of the red can and its lion-head print stayed visible. The model still recognised the brand. |
| Solid mask over the whole can | **Resolved:** "no longer detected at its place" | The whole can is covered |

Unrelated content was unchanged outside the region; the frames were
inspected. Tracking held through the whole window (42 positions). The
original upload was never modified. Each output is a new video.

**Verification was trustworthy in the direction that matters.** It refused
two inadequate corrections and accepted only the one that hid the object.
The lesson for reviewers: cover the whole object, not just the logo the
model boxed.

**Crash recovery, observed for real.** A container rebuild killed the
worker 9 s after it claimed the mask build. The recovery sweep reclaimed
the abandoned reconstruction after its lease expired ("Reclaimed an
abandoned reconstruction (attempt 1)") and completed it as attempt 2.

## Defects this run found, all fixed

1. A rival can followed by an allowed bottle became one "confirmed" issue
   spanning 0:04-0:12. Tracks now split when the close-up reading changes.
2. A missing disclaimer was labelled "Confirmed by text read on screen". It
   now reads "Not found in the text read on screen".
3. Issue titles came from a category slug ("Possible no competitor cola
   brands"). They now name the rule.
4. A text-checked rule was labelled "model judgment". It now reads "Listed
   text, read on screen".
5. After a failed verification, the panel said "try a new correction" with
   every control disabled. It now offers "Try another correction" and
   keeps the failed attempt on record.
6. The report listed corrected outputs as separate adverts and counted
   their issues again. Outputs now sit under their source.
7. Spoken-phrase issues showed "Soundtrack". New analyses show when the
   phrase was heard.

## Would a brand reviewer find this useful?

On these two adverts, yes. Every real problem was found and placed in
time. The look-alike brand was flagged for a person rather than counted as
an issue. The report reads as issues with reasons and actions. Remaining
caveats:

- Model descriptions can misstate the rule (it called Pepsi "explicitly
  listed as a competitor").
- The close-up reading, not the description, is what supports a brand
  finding.
- Two adverts on a 4B local model prove nothing about accuracy in general.
