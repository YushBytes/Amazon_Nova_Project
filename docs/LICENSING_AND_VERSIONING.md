# Licence, name and version

**Adopted by the owner on 2026-12-26:** Apache-2.0 ([LICENSE](../LICENSE),
[NOTICE](../NOTICE)), the repository name `NovaFlow`, and the release `v1.0.0`.

## Why Apache License 2.0

- It is permissive, includes an explicit patent grant, and is common for
  portfolio and AI projects.
- It is compatible with every direct dependency checked: FastAPI (MIT),
  PyMongo (Apache-2.0), boto3 (Apache-2.0), pydantic (MIT), onnxruntime
  (MIT), fastembed (Apache-2.0), RapidOCR (Apache-2.0), faster-whisper
  (MIT), OpenCV (Apache-2.0), numpy (BSD), Next.js and React (MIT), Radix
  (MIT), TanStack Query (MIT).

MIT would also have worked; Apache-2.0 was preferred for its patent clause.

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

## Version

Semantic Versioning. `v1.0.0` is a portfolio release: the local product is
complete, cloud deployment is deferred, and cloud paths are unverified.

## Repository name

Renamed from `Amazon_Nova_Project` on 2026-12-26: the default model is Qwen, and
Amazon Nova has never been run live. GitHub redirects old repository addresses.
The old Pages address stopped working. **Do not create a new repository with the
old name; that would break the redirects.**

## Dependency licence scan (2026-12-22)

- **Python runtime lock: 73 packages** (was 90 before `strands-agents` was
  dropped).
  - MIT 31 (+ MIT-0, MIT-CMU), BSD 17, Apache-2.0 15; also ISC, PSF-2.0 and
    the dual-licensed `python-dateutil` (BSD or Apache).
  - **MPL-2.0:** `certifi` (CA bundle) and `tqdm` (MPL-2.0 AND MIT). Weak,
    file-level copyleft; used unmodified, so no obligation beyond keeping
    the notices.
  - **Previously uncertain, now resolved:**
    - `py-rust-stemmers` 0.1.8 (PyPI metadata empty, no project URL). It
      is **MIT**: the wheel ships `dist-info/licenses/LICENSE` ("MIT License,
      Copyright (c) 2024 qdrant"), upstream `qdrant/py-rust-stemmers` reports
      MIT, and its `Cargo.toml` names the same package and version. Its
      embedded CycloneDX SBOM lists every statically linked Rust crate as
      MIT/Apache-2.0/BSD-3-Clause/Unicode-3.0/Apache-2.0 WITH
      LLVM-exception. All permissive.
    - `ffmpeg-python` 0.2.0 (license field empty): the PyPI classifier and
      upstream `kkroening/ffmpeg-python` both say **Apache-2.0**.
    - `httpx2-jsfetch` (BSD-3-Clause) is locked only for
      `sys_platform == 'emscripten'`, so it is never installed on a
      supported platform.
  - No GPL, AGPL or SSPL package.
- **npm production tree:** 147 packages; no GPL, AGPL or SSPL.
  - **CC-BY-4.0:** 1 (browser-compatibility data; attribution).
  - **The 48 optional platform binaries** (previously "45 unknown") all
    declare a licence in `package-lock.json`: MIT 21 and Apache-2.0 13.
    The other 14 carry **LGPL-3.0-or-later**: 10 `@img/sharp-libvips-*`
    builds, plus the 4 `sharp` builds that include libvips.
  - libvips is dynamically loaded by `sharp`, which is the usage LGPL
    permits. Only the build for the target platform is installed.
- **Models (downloaded by the user, never redistributed by NovaFlow):**
  - `qwen3.5:4b` (default, retained): Apache-2.0, per `ollama show --license`.
  - bge-small-en-v1.5 and Whisper base.en: MIT.
  - LCM Dreamshaper v7 ONNX (optional image generation): the ONNX
    conversion and the LCM model it came from are both declared MIT. The
    LCM model card says it was distilled from Lykon/dreamshaper-7, a
    fine-tune of Stable Diffusion 1.5, which is **CreativeML OpenRAIL-M**.
  - **Residual uncertainty (legal, not technical):** whether OpenRAIL-M's
    use restrictions survive distillation. NovaFlow applies them
    conservatively: no redistribution of weights, and generated images are
    reviewed before use (ADR 0026). Anyone redistributing the weights or a
    container that includes them should take legal advice.
- **Verdict:** Apache-2.0 for NovaFlow's own source is compatible.
