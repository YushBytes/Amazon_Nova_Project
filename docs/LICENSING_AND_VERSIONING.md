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

MIT would also work and is shorter; Apache-2.0 is preferred for its patent
clause. With no licence, people may read the code on GitHub but not reuse it.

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

Semantic Versioning. **Proposed tag: v1.0.0**, a portfolio release. An earlier
version of this page proposed v0.9.0 until cloud validation was done. On
2026-12-26 the owner deferred cloud deployment, so 1.0 covers the local product
and the release notes say plainly that cloud paths are unverified.

## Repository name

**Recommended: rename `Amazon_Nova_Project` to `NovaFlow`.** The default model is
Qwen, Amazon Nova has never been run live, and the current name suggests an
Amazon project. The name was free on this account on 2026-12-26.

GitHub redirects old repository and `git` addresses, but **not the Pages site**:
its address becomes `https://yushbytes.github.io/NovaFlow/` and the old one stops
working. Rename before sharing the link widely.

## Release steps after approval

1. Licence: move `docs/proposed/LICENSE` and `NOTICE` to the root; update the
   licence lines in the README and the site footer.
2. Rename the repository, update the addresses in the README, `site/`,
   `frontend/lib/site.ts` and current docs, and set the website field.
3. Set the description and topics:
   - "Reviews video adverts against brand rules with local AI, shows the evidence,
     and verifies human-approved corrections."
   - `computer-vision`, `multimodal-ai`, `video-analysis`, `human-in-the-loop`,
     `ocr`, `rag`, `ollama`, `fastapi`, `nextjs`, `mongodb`, `ffmpeg`, `python`
4. Push, run the Pages workflow, and wait for all nine jobs.
5. Tag that commit `v1.0.0` and publish [RELEASE_NOTES.md](RELEASE_NOTES.md).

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
- **Verdict:** Apache-2.0 for NovaFlow's own source stays compatible. No
  application licence has been adopted (owner decision; the text is
  prepared in `docs/proposed/`).
