# ADR 0026: Local replacement-image generation

- Status: **Implemented; real-model verification PENDING.** The pinned
  model (4.1 GB) had not finished downloading on the development host at the
  time of writing; Hugging Face throughput fell to 30-650 KB/s. Until a real
  run passes `tests/test_image_generation.py -m requires_local_model`, this
  capability is **not** claimed as supported. The UI says generation is
  unavailable, with the reason.
- Spend: **$0.**

## Context

Nova Canvas, the planned provider, reached end of life on 2026-09-30.
Corrections could only use an owner-supplied image, blur or mask. The owner
asked for free local generation "where hardware permits", without paid APIs
or retired services.

## Options considered (host: Ryzen 5 5600H, RX 5500M 4 GB on Windows, 7.4 GB Docker VM)

| Option | Verdict |
| :-- | :-- |
| Ollama image models (Z-Image Turbo, FLUX.2 klein) | Not available. Launched macOS-only in January 2026; reports say it was withdrawn in 0.32.6; Windows support is not evidenced. Unofficial requirements are 12-16 GB of VRAM. |
| Stable Diffusion inpainting with diffusers and PyTorch | Over 2 GB of new dependencies (PyTorch), CPU inpainting at 20-50 steps, and a 4 GB GPU that PyTorch cannot use on Windows AMD. |
| SD-Turbo / SDXL-Turbo | Non-commercial research licence. |
| **LCM Dreamshaper v7, ONNX** (`TheyCallMeHex/LCM-Dreamshaper-V7-ONNX` at `4029a21`; MIT on its model card, as is the source `SimianLuo/LCM_Dreamshaper_v7`) | **Chosen.** It runs on the onnxruntime already pinned for ADR 0019/0020, with no new dependency. 4 denoising steps at 512x512, CPU only. |

## Decision

1. **`local_image.py`** owns a small pipeline:
   - a CLIP byte-level BPE tokenizer;
   - the ONNX text encoder, UNet and VAE decoder;
   - the LCM scheduler: boundary-condition scalings with sigma_data 0.5 and
     timestep scaling 10, timesteps [999, 759, 519, 279], and guidance
     embedding w = 7.

   Every weight file is pinned by the SHA-256 the hub publishes and verified
   before loading (fail closed).
2. **Provider.** `REMEDIATION_IMAGE_PROVIDER=local` selects
   `LocalImageProvider`.
   - `is_available` is a local file check only.
   - Output must pass `validate_image_bytes`.
   - The model is released after each generation unless
     `IMAGE_MODEL_KEEP_LOADED=true`, because the UNet is about 3.4 GB and the
     Docker VM is 7.4 GB.
3. **Workflow.** `POST /remediations/{id}/generate` with the owner's
   description:
   - It has the same preconditions as an upload: approved by this owner,
     finding still current, confidence gate passed.
   - The image goes through the same validated asset storage, as source
     `generated`, with provenance (provider, model id, instruction).
   - One generation runs at a time; a second gets 409.
   - It never builds anything. The owner previews the overlay and starts the
     build explicitly. `/execute` never generates.
4. **Honesty.** This is text-to-image: a **new** picture scaled over the
   region. It does not see the frame, does not inpaint and does not blend
   edges, and the UI and ADR say so.
5. **Deployment.** The weights are never baked into an image. They are
   mounted read-only at `/models` from `NOVAFLOW_MODELS_DIR`.

## Evidence so far

- Route and provider contract tests with a scripted generator (12 passing):
  provenance; state, ownership and length preconditions; non-image output
  refused; the busy slot; unavailable without the model; `/execute` never
  generating.
- Pipeline unit tests: the LCM schedule, the guidance embedding, missing or
  altered files refused.
- **Not yet run:** the real-model tests (CLIP tokenizer ids against known
  values; a valid, non-flat, seed-dependent 512x512 PNG) and CPU latency.
  When they pass, this ADR records the measurements and the status changes.

## Status update (2026-12-21, final closure)

Still **not verified**. Three download attempts were made with the Compose
stack stopped and no model loaded:

1. `huggingface_hub`: stalled at 0 bytes.
2. Parallel ranges: stopped by Claude Code's low-memory protection, with
   host free RAM at 1.6-2.3 GB.
3. `scripts/fetch_image_model.py` (resumable 64 MB parts, curl streaming, 6
   transfers, about 2.4 MB/s in bursts and 30-150 KB/s sustained): stopped
   again by the same protection. 196 MB of the 493 MB text encoder were
   kept as resumable parts.

The hf-mirror.com mirror was no faster. The tokenizer files are now pinned
by SHA-256.

**This is a host bandwidth and memory limit, not a code defect.** The
pipeline's real inference has never run, so latency, peak memory and image
quality are **unmeasured**. To finish:

```bash
docker compose stop            # free memory; volumes are kept
python scripts/fetch_image_model.py ./.models/lcm-dreamshaper-v7-onnx
cd backend && IMAGE_MODEL_DIR=../.models/lcm-dreamshaper-v7-onnx NOVAFLOW_REQUIRE_LOCAL_MODEL=1 \
  python -m pytest tests/test_image_generation.py -q
```

Then record the measurements here and in COMPLETION_MATRIX row 5.
