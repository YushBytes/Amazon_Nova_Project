# ADR 0020: Local on-screen text recognition and speech transcription

- Status: **Accepted** (agent). On 2026-12-21 the owner asked for free
  remaining engineering work to be finished without reducing scope. This
  closes the OCR and transcription item that ADR 0013 and the Phase 7 ledger
  left "blocked (owner)".
- Spend: **$0.** Both engines run on the application host.

## Context

Phase 7 measured sound and silence but stated that speech is not
transcribed and that on-screen text is read only by the vision model. Audio
policy rules (`audio_content`) were stored and always reported "not checked".
PROMPTS.md Phase 7 asks for OCR and audio "where verified provider/tool
support exists".

## Options considered (prices: AWS Price List, us-east-1, 2026-12)

| Need | Option | Cost | Verdict |
| :-- | :-- | :-- | :-- |
| OCR | Amazon Textract DetectDocumentText | $1.50 per 1,000 pages | Not chosen. It is paid and built for documents, and every frame would leave the host. |
| OCR | Amazon Rekognition DetectText (images) | about $0.001 per image | Not chosen. It is paid and needs cloud authorization. |
| OCR | Tesseract (CLI) | free | Not chosen. It needs a system binary installed on every host, including the Windows development machine. |
| OCR | **RapidOCR 3.10.1 (Apache-2.0) + PP-OCRv6 small** | free | **Chosen.** The models are bundled inside the wheel, so the hash-locked dependency pins the model bytes. It runs on the onnxruntime already present for ADR 0019, and uses OpenCV *headless*, so no libGL is needed. |
| Speech | Amazon Transcribe | $0.0001 per second ($0.006 per minute) | Not chosen. It is paid and audio would leave the host. |
| Speech | Nova 2 Sonic or Omni audio input | per token | Not chosen. It is paid and was not evaluated for transcription. |
| Speech | **faster-whisper 1.2.1 (MIT) + Whisper base.en (MIT)** | free | **Chosen.** CTranslate2 int8 on CPU. The model is fetched at a pinned revision and every file is SHA-256-verified. |

## Decision

1. **`media_text.py`** is the only module that touches the two engines.
   - OCR returns `{text, confidence, box}` per line. The box uses the
     normalized `[ymin, xmin, ymax, xmax]` 0-1000 form that every finding
     uses. Lines below 0.6 confidence are dropped. A frame is capped at 40
     lines of 200 characters.
   - Transcription decodes audio with **FFmpeg**, already a prerequisite,
     into 16 kHz mono floats. PyAV never opens user media: its current
     release also broke faster-whisper's decoder. Voice-activity detection
     drops silence, so silence yields no segments rather than invented
     words. Output is capped at 400 segments. It is **English only**, and the
     UI says so.
2. **Pipeline.** OCR runs on every newly analysed frame, beside the vision
   model, and its output is stored on the frame row (`ocr_status`,
   `ocr_text`, `ocr_engine`). The OCR engine id is part of the frame **reuse
   fingerprint**, and a reused frame copies its text. Transcription runs
   once per attempt after the audio-activity measurement. Neither engine
   can fail an analysis. Every result carries a status: `read` or `failed`
   per frame, and `transcribed`, `no_audio`, `disabled` or `failed` for the
   transcript.
3. **Published result.** `transcript` holds the segments with times.
   `on_screen_text` holds the distinct lines across frames, each with
   first and last seen time and a frame count, capped at 200 items and
   flagged when truncated. Results from before this ADR carry neither, and
   the UI says that text recognition "did not run for this result".
4. **Audio rules become checkable.** `audio_content` rules gain optional
   `phrases` (up to 10, 2-80 characters, de-duplicated) and `phrase_mode`
   (`prohibited` by default, or `required`). The check is
   **deterministic**: case-insensitive exact whole-word sequences in the
   transcript, with no stemming, synonyms or fuzzy matching, so any outcome
   can be reproduced from the transcript text. Outcomes reuse the existing
   statuses. A prohibited phrase gives `findings` or `no_findings`; a
   required phrase gives `observed` or `not_observed`. Each detail says
   that transcription can miss or mishear words. A rule with no phrases,
   or a result without a transcript (no audio, disabled or failed), is
   `not_checked` with the reason. Nothing reports `passed`. The new fields
   are stored only when set, so a rule saved before this ADR keeps its
   exact content hash and no spurious "unpublished changes" appear.
5. **Untrusted text.** Recognised text and transcripts are data. They are
   displayed and matched against owner-written phrases, never executed, and
   never added to the vision model's instructions. A test asserts the
   compiled instructions contain neither.
6. **UI.** The workspace has a "Speech and on-screen text" section in
   which every line is a button that seeks the video. Coverage states what
   ran and what it can miss. Engine scores are not shown, because they are
   not probabilities. In the policy editor, audio rules take one phrase per
   line plus a "When a phrase is heard" choice.
7. **Configuration.** `OCR_PROVIDER` and `TRANSCRIPTION_PROVIDER` take
   `local` (the default) or `none`. `TRANSCRIPTION_MODEL_DIR` and
   `TRANSCRIPTION_CACHE_DIR` are also available. The image bakes the
   verified Whisper files at build time (`HF_HUB_OFFLINE=1`). Tests
   default both engines to `none`, and the real-engine tests opt in. In CI,
   espeak-ng and a font synthesise the known speech and text, and a missing
   tool or model **fails** the run.

## Measured (tests/test_media_text.py, 2026-12-21)

- OCR reads "NORTHWIND COLA", drawn by FFmpeg on a 1280x720 frame, exactly.
  Its centred box is inside the expected region with confidence of at least
  0.6, and a blank frame yields no lines. In the built image it scored 1.0.
- Transcription of a synthesised sentence recovers "northwind cola", "best
  drink in the world" and "guaranteed" with timestamps inside the clip.
  Silence and a pure tone yield no segments. On the development host, 6 s
  of speech took about 1.5 s on CPU.
- End to end, through the pipeline with real FFmpeg, OCR and Whisper: no
  frame before the text appears at 1 s has text, the summary lists exactly
  that line, a prohibited phrase yields `findings`, a required phrase yields
  `observed`, and a rule without phrases is `not_checked`.

These are synthetic clips. They show that the engines run correctly, **not
real-world OCR or transcription accuracy**, which this ADR does not claim.

## Consequences

- The backend image grows from 1.42 GB to 2.33 GB: OpenCV, CTranslate2,
  PyAV and the 145 MB Whisper model. Worker memory rises by about 400 MB
  once both engines are loaded. Each frame costs about 0.2-1 s of CPU for
  OCR, bounded by the frame cap.
- Speech is checked by exact words only. Meaning-level audio judgments
  ("no medical claims") remain out of scope until a model is evaluated for
  them, which is an owner decision with a cost.
- Non-English speech is not transcribed. Multilingual Whisper models exist
  but are larger and untested here.

## Addendum (2026-12-21): phrase normalization `phrase-norm-v1`

Measured: Whisper writes "twelve" as "12" and "flavour" as "flavor", so
exact words missed equivalent speech. `media_text.normalize_words` now
applies the **same** deterministic rules to the policy phrase and the
transcript, which are then compared as exact whole-word sequences:

- Unicode NFKC and case-folding.
- Curly apostrophes become `'`. `&` becomes "and" and `%` becomes
  "percent". Hyphens, dashes and slashes split words. Thousands separators
  are removed ("1,000" becomes "1000").
- Number words become digits: "twenty-one" is "21", "one hundred and five"
  is "105", "a hundred" is "100". Ordinals up to the twentieth become
  "12th" and so on. Spoken digit strings stay separate ("one two three" is
  "1 2 3").
- A curated British-to-American list covers only words with one meaning
  ("flavour", "colour", "centre", "licence" and so on; not "tyre" or
  "cheque").

Not done, on purpose: stemming, synonyms and fuzzy or edit-distance
matching. "colas" does not match "cola", "cooler" does not match "colour",
and "twenty" does not match "21". Spoken years ("nineteen ninety nine")
become "19 99", not "1999". The original transcript is stored unchanged,
and each finding quotes the heard segment, so a normalized match is visible
as evidence. 12 positive and 7 negative cases are in
`tests/test_media_text.py`.
