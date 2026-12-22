# Licence and versioning recommendation (owner decision)

**Nothing here is applied.** The canonical Apache-2.0 text (SHA-256
`cfc7749b…3d30`, from apache.org) and a NOTICE draft are ready in
`docs/proposed/`. To adopt them, move both to the repository root. No LICENSE file is added and no tag is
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
  unverified and the credential actions are open.
- **v1.0.0** after the owner-only items close, live cloud validation is done
  (or AWS mode is explicitly scoped out), and the evaluation is broadened.

## Dependency licence scan (2026-12-22, installed metadata)

- **Python runtime lock:** 90 packages.
  - MIT 37, BSD 18, Apache-2.0 18; also ISC, MIT-0 and 0BSD.
  - One **MPL-2.0**, which is weak, file-level copyleft and fine to use
    unmodified.
  - Two have empty licence metadata:
    - `ffmpeg-python` (its classifier says Apache Software License);
    - `py-rust-stemmers`, a fastembed dependency, **not verified**: confirm
      its upstream licence before a binary distribution.
  - No GPL, AGPL or SSPL package.
- **npm production tree:** 147 packages.
  - MIT 88, Apache-2.0 7, ISC 3, BSD-3-Clause 1, 0BSD 1.
  - **CC-BY-4.0** 1 (browser-compatibility data; attribution).
  - `@img/sharp-win32-x64`: Apache-2.0 AND **LGPL-3.0-or-later** (libvips,
    dynamically loaded).
  - The 45 "unknown" entries are optional platform binaries for other
    operating systems. They are not installed on this host, so their
    metadata was not inspected; check them before distributing a build for
    those platforms.
  - No GPL, AGPL or SSPL package.
- **Verdict:** Apache-2.0 for NovaFlow's own source is compatible. The
  LGPL, MPL and CC-BY components are used as distributed, unmodified
  libraries or data, and the NOTICE draft covers attribution.
