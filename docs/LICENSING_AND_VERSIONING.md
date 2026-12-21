# Licence and versioning recommendation (owner decision)

**Nothing here is applied.** No LICENSE file is added and no tag is
created without the owner's explicit approval (CLAUDE.md §11.0.13).

## Recommendation: Apache License 2.0 for the NovaFlow source

- It is permissive, includes an explicit patent grant, and is common for
  portfolio and AI projects.
- It is compatible with every direct dependency checked: FastAPI (MIT),
  PyMongo (Apache-2.0), boto3 (Apache-2.0), pydantic (MIT), onnxruntime
  (MIT), fastembed (Apache-2.0), RapidOCR (Apache-2.0), faster-whisper
  (MIT), OpenCV (Apache-2.0), numpy (BSD), Next.js and React (MIT), Radix
  (MIT), TanStack Query (MIT).

MIT would also work. Apache-2.0 is preferred for its patent clause.

## Things the licence does not cover (record in README/NOTICE)

| Component | Licence | Note |
| :-- | :-- | :-- |
| `qwen3.5:4b` weights | Apache-2.0 (`ollama show --license`) | Pulled by the user; never redistributed |
| bge-small-en-v1.5 | MIT | Downloaded at image build |
| Whisper base.en | MIT | Downloaded at image build |
| LCM Dreamshaper v7 (optional) | MIT on its model card. Its base model, Dreamshaper, is published under CreativeML OpenRAIL-M, whose use restrictions should be assumed to apply | Never redistributed |
| SeaweedFS | Apache-2.0 | Separate container |
| MongoDB server | SSPL | Separate container, unmodified; no redistribution |
| FFmpeg in the backend image | LGPL/GPL (Debian build) | Publishing the image means meeting the GPL source-offer terms. The repository itself contains no FFmpeg |
| real-v1 photographs | CC BY / CC BY-SA / CC0 / PD per image | Not redistributed; fetched with attribution in the manifest |

## Versioning

- Semantic Versioning. Recommended first tag: **v0.9.0**. The software is
  feature-complete for local mode but not production-ready: AWS is
  unverified, credentials are open and image generation is unverified.
- **v1.0.0** after the owner-only items close, live cloud validation is done
  (or AWS mode is explicitly scoped out), and the evaluation is broadened.
