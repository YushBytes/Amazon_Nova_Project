# Open-weight model research and shortlist (2026-12-23)

The question was which open-weight models could make NovaFlow more accurate,
faster or cheaper to run **for the weaknesses it actually has**. A model was
shortlisted only if it addresses a measured problem.

The measured problems, from ADR 0024 and the customer audit:

1. Required on-screen text is judged by the vision model, which "sees"
   absent disclaimers.
2. Brand confusion on look-alikes: real-photo precision 0.68-0.80.
3. Loose boxes on synthetic scenes: mean IoU 0.48.
4. Latency on this host: about 15-30 s per frame, more with the close-up look.

The host is a Ryzen 5 5600H with 15.3 GB RAM and a Radeon RX 5500M (4 GB,
Vulkan through Ollama; no CUDA). Licences were read from the official model
cards or packaged licence files on 2026-12-23. They are recorded as found,
and they are not legal advice.

## Candidates

| Candidate | Licence (weights) | Size | What it would address | Decision |
| :-- | :-- | :-- | :-- | :-- |
| **RapidOCR / PP-OCRv6** (already shipped, ADR 0020) | Apache-2.0 | ~15 MB | Problem 1: read required or prohibited text exactly | **Used for text rules (ADR 0030).** Measured: 0/12 missing disclaimers passed (the model passed 7/12), 0.46 s per card. No new dependency. |
| **qwen3.5:4b** (current, ADR 0021) | Apache-2.0 (Ollama package) | 3.3 GB Q4_K_M | General vision judgment, close-up reading | **Kept** as the default and the benchmark. |
| **qwen3-vl:2b** (Ollama; thinking and instruct tags) | Apache-2.0 (Ollama licence file) | ~2.0 GB | Problem 4: speed and memory | **Benchmarked, rejected** (ADR 0031): 0/24 and 10/24 valid structured answers (output ran past its limit) against 24/24 for the 4B model. |
| Florence-2 base/large (Microsoft) | MIT | 0.23B / 0.77B | OCR, phrase grounding (tighter boxes) | **Not adopted.** OCR is already exact locally. Grounding would need PyTorch and transformers with `trust_remote_code` (over 1 GB of new dependencies) for an unmeasured box gain. Re-assess if box accuracy becomes the priority. |
| Grounding DINO tiny (IDEA-Research) | Apache-2.0 | ~172M | Problem 3: open-vocabulary boxes from the model's text | **Deferred.** Same PyTorch cost. Boxes are not today's customer-facing bottleneck: real-photo IoU is 0.74, and issues carry evidence frames. |
| OWLv2 base (Google) | Apache-2.0 | ~155M | Reference-image (one-shot) brand detection | **Deferred.** The decisive question is whether customers will upload brand references; no customer evidence exists. The allowed and prohibited **names** design (ADR 0030) covers the measured failure with zero new weight. |
| SigLIP 2 base (Google) | Apache-2.0 | ~375M | Logo similarity to reference images | Deferred, same reason as OWLv2. |
| Moondream 2 (2025-06-21) | Apache-2.0 | ~1.9B | Small VLM with point/detect | Not benchmarked. qwen3-vl:2b covers the same size class through the runtime already in use. |
| Moondream 3 preview | **BSL 1.1** + use grant (no third-party service) | 9B MoE | - | **Rejected:** the licence restricts offering it as a service. |
| YOLO-World / Ultralytics models | **GPL-3.0 / AGPL-3.0** | - | Open-vocabulary detection | **Rejected:** copyleft (AGPL network clause), or a commercial licence needed. |
| RF-DETR (Roboflow) | Apache-2.0 for N/S/M/L | 30-130M | Fast closed-set detection | **Rejected:** needs labelled training data per brand, which we do not have, and it is not open-vocabulary. |
| MobileSAM | Apache-2.0 | ~40 MB | Segmentation masks | **Rejected:** corrections are box blur/mask/overlay, and tracking already measures IoU 0.92-0.996 (ADR 0025). No customer-visible gain. |

"Free weights" is not "free inference". Every candidate above runs locally.
No hosted inference (Hugging Face Inference, GitHub Models) was used or
considered for a mandatory path.

## Sources

- Florence-2: https://huggingface.co/microsoft/Florence-2-base
- Grounding DINO tiny: https://huggingface.co/IDEA-Research/grounding-dino-tiny
- OWLv2: https://huggingface.co/google/owlv2-base-patch16-ensemble
- SigLIP 2: https://huggingface.co/google/siglip2-base-patch16-224
- Moondream 2: https://huggingface.co/vikhyatk/moondream2
- Moondream 3 licence: https://huggingface.co/moondream/moondream3-preview
- Qwen3-VL on Ollama (licence file per tag): https://ollama.com/library/qwen3-vl:2b
- RF-DETR licensing: https://roboflow.com/model-licenses/rf-detr
- YOLO-World licence: https://www.github.com/AILab-CVC/YOLO-World ; Ultralytics: https://ultralytics.com/licenses
