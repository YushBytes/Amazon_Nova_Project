# ADR 0031: Keep qwen3.5:4b; qwen3-vl:2b rejected on measurement

- Status: **Accepted** (agent, 2026-12-24). Spend: **$0** (local inference).

## Context

The owner's targets included roughly 3x faster processing and 30% lower
peak memory. The cheapest lever is a smaller vision model behind the same
runtime and prompt, which needs no code change because it is selected by
`LOCAL_VISION_MODEL`. The research (`docs/product/MODEL_RESEARCH.md`)
shortlisted `qwen3-vl:2b` (Apache-2.0 licence file on every tag, about 2 GB).

## Method

Same host, same inputs, same shipped prompt and parser, greedy decoding.
`evaluation_text_rules.py` (24 end cards) was the screen. A model that
cannot answer these in the structured format is not worth the 42-photo
brand run.

## Results

| Model | Valid answers | Disclaimers seen (of 12) | Missing passed (of 12) | Resident | Mean per card |
| :-- | :-- | :-- | :-- | :-- | :-- |
| **qwen3.5:4b** (shipped) | **24/24** | 12 | 7 (vision judgment; OCR decides now, ADR 0030) | **3.2 GB** (38% CPU / 62% GPU) | **13.9 s** |
| qwen3-vl:2b (default tag = thinking) | 0/24 (all `TRUNCATED`) | 0 | 0 | about 2 GB | 26.9 s |
| qwen3-vl:2b-instruct | 10/24 (14 `TRUNCATED`) | 2 | 1 | 2.0 GB (100% GPU) | *not comparable, see below* |

- The default `qwen3-vl:2b` tag uses the thinking renderer. With thinking
  requested off, it still spent the whole 1,000-token budget on every card.
- The instruct tag also ran to the output limit on most cards. It did so on
  a card that contained the disclaimer, which the 4B model answers in under
  100 output tokens. These are model failures, not timeouts: the failure
  code is `TRUNCATED` with `stop=length`.
- **Timing caveat, stated openly.** The 2B-instruct runs overlapped other
  work on the same Ollama runtime. First a stray process from this
  benchmark ran the 4B model in parallel; that run was discarded. Later
  another project on the host used the runtime. Its latency (70 s per card
  in the final run) is therefore **not** a measurement of the model. The
  accuracy and failure counts stand, because decoding is greedy and the
  failures are format failures.
- The 4B rerun reproduced the earlier text-rules result exactly
  (12/12 seen, 7/12 missing passed, 24/24 valid).

## Decision

Keep `qwen3.5:4b` as the default local vision model. A 2B model would need
its own prompt revision, re-measured on every set (ADR 0024), before it
could be trusted. The memory saving (about 1.2 GB) does not justify losing
more than half the answers. **The 3x speed target is not met by model
substitution on this host.** The speed and clarity gains of this program
come from elsewhere: OCR for listed text (25x faster than the model per
card, and exact), reuse of duplicate frames (ADR 0028), and the second look
costing nothing on frames without findings.

Raw results: `docs/evaluation/text-rules-v1-qwen3-vl-2b-thinking.json`,
`docs/evaluation/text-rules-v1-qwen3-vl-2b-instruct.json` (timing fields
not comparable), and `docs/evaluation/text-rules-v1.json` (4B).
