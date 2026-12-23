# Deployment reassessment after the optimization program (2026-12-24)

Question: has a genuinely usable, continuously available **zero-cost**
deployment become feasible? Everything here comes from measurements on the
development host unless it is marked as an estimate.

## What one analysis costs in resources (measured)

Host: Ryzen 5 5600H, 15.3 GB RAM, Radeon RX 5500M 4 GB. Ollama 0.40.22 on
Vulkan placed `qwen3.5:4b` 38% on the CPU and 62% on the GPU.

| Measure | Value | Source |
| :-- | :-- | :-- |
| Processing time per second of video (1 fps sampling) | **~16 s** (74 s for an 8 s advert, 271 s for 17 s) | `docs/product/VALIDATION.md` |
| Per frame on real photographs, with the close-up second look | mean 30.6 s, p95 52.9 s | real-v2 run, ADR 0030 |
| Per frame, end cards (no brand findings) | 13.9 s | text-rules-v1 |
| OCR per frame | 0.46 s | text-rules-v1 |
| Vision model resident | **3.2 GB** (`ollama ps`, 4,096-token context) | benchmark |
| Host memory during analysis | 12.3 GB -> **15.0 GB** of 15.3 GB, with the Docker stack and desktop apps running | benchmark sampler |
| Model storage | qwen3.5:4b 3.3 GB · Whisper base.en ~150 MB · bge-small ~130 MB · optional image model 3.9 GB | disk |

A 30-second advert takes **about 8 minutes** on this laptop, and only one
analysis runs at a time without memory pressure.

## Free hosting options against those numbers

| Option | Fit | Verdict |
| :-- | :-- | :-- |
| Free web-app tiers (512 MB-1 GB RAM) | Cannot hold a 3.2 GB model | Not feasible |
| Free CPU "Spaces" (about 2 vCPU / 16 GB, sleeps when idle, ephemeral disk) | Fits in memory. *Estimate, not measured:* 2 vCPUs with no GPU would be several times slower than this host, so a 30 s advert could take tens of minutes. No durable storage; cold starts after sleep. | Not usable as a product |
| Always-free ARM VM (4 cores / 24 GB) | Fits in memory, and ARM builds exist for Ollama and ONNX Runtime. **Not verified** here: the transcription and OCR stack on ARM, the throughput, and storage limits. It needs an account with card verification. | The only plausible free candidate. It needs owner authorization and a measured trial before any claim. |
| Hosted inference APIs ("free tiers") | Would send customer frames to a third party; rate limits make them unreliable | Rejected: privacy and reliability, and the zero-mandatory-API rule |

## Conclusion

A continuously available, genuinely usable zero-cost deployment is **not
feasible on verified evidence**. The model work in this program made the
output more accurate and clearer. It did not make inference cheaper:
qwen3-vl:2b did not replace the 4B model (ADR 0031). **The secure hybrid
architecture (ADR 0029) stays:** a public portfolio site, recorded genuine
demonstrations, and authorized live sessions on the owner's hardware with
isolated demo data.

Owner decisions that could change this: authorizing a trial on an
always-free ARM VM (no spend, but it needs an account), or a GPU-equipped
host.
