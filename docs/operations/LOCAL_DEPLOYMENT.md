# Local deployment: zero cost, real local AI

The whole product runs on one machine, with no AWS account, no API key and
no paid service. This is the default mode. The AWS mode (Amazon Nova, Amazon
S3) is unchanged and documented in DEPLOYMENT.md and DEPLOYMENT_OPTIONS.md.

| Capability | Local mode | Notes |
| :-- | :-- | :-- |
| Frame analysis | `qwen3.5:4b` vision-language model on the host's Ollama | ADR 0021 |
| Workflow planning | the same model proposes, fixed rules validate | ADR 0022 |
| Media storage | SeaweedFS, S3-compatible, persistent, encrypted at rest | ADR 0023 |
| Guideline search | bge-small-en-v1.5 embeddings + BM25 (baked into the image) | ADR 0019 |
| On-screen text and speech | RapidOCR + Whisper base.en (baked into the image) | ADR 0020 |
| Object tracking | Median Flow optical flow (OpenCV) | ADR 0025 |
| Replacement images | LCM Dreamshaper v7, ONNX, CPU (optional 4.1 GB download) | ADR 0026 |
| Accounts, projects, jobs | MongoDB 7 (persistent volume) | |

## 1. Requirements (measured on the development host)

- **Measured host:** Ryzen 5 5600H (6 cores), 15.3 GB RAM, Radeon RX 5500M
  4 GB, Windows 11 with Docker Desktop (VM: 7.4 GB, 12 vCPU).
- **Docker** with Compose v2.
- **Ollama** 0.40 or later on the host. It uses the GPU where it can (60% of
  `qwen3.5:4b` on the RX 5500M through Vulkan), otherwise the CPU.
- **Memory.** Ollama holds about 3.4 GB while a model is loaded. The
  containers hold about 3 GB at rest. Image generation adds about 4 GB while
  it runs, and is released afterwards unless `IMAGE_MODEL_KEEP_LOADED=true`.
- **Disk.**

  | Item | Size |
  | :-- | --: |
  | `qwen3.5:4b` | 3.4 GB |
  | Backend image (embedding and Whisper models baked in) | 2.3 GB |
  | Frontend image | about 0.3 GB |
  | Optional image model | 4.1 GB |
  | Your media | its own size |

- **Speed on this host.**

  | Task | Time |
  | :-- | :-- |
  | Analysing one frame | 8-35 s (a 4 s clip at 1 fps is about 1 minute) |
  | Planning one workflow step | 3-10 s |
  | One 512x512 image (CPU) | not yet measured on this host; see ADR 0026 |

## 2. First run

```bash
git clone https://github.com/YushBytes/Amazon_Nova_Project.git && cd Amazon_Nova_Project
python scripts/init_local_env.py   # random secrets into .env (git-ignored), never printed
ollama pull qwen3.5:4b             # the local model
docker compose up --build -d       # MongoDB, SeaweedFS, API, worker, frontend
```

Then open <http://localhost:3000>, create an account, create a project and
upload a video. Every port is bound to `127.0.0.1` only.

Optional, local image generation (4.1 GB, SHA-256-verified when loaded):

```bash
python scripts/fetch_image_model.py ./.models/lcm-dreamshaper-v7-onnx   # resumable, SHA-256-verified
# (or `python backend/local_image.py --fetch` into the Hugging Face cache)
# Set NOVAFLOW_MODELS_DIR in .env if the files live elsewhere.
# Verified 2026-12-22 (ADR 0026): about 36 s per image, peak 5.6 GB.
```

## 3. Check it is healthy

```bash
docker compose ps                                  # api healthy; s3-init exited 0
curl -s localhost:8000/health/ready                # MongoDB + storage + worker
curl -s localhost:8000/health/worker               # live_workers >= 1
python scripts/s3_conformance.py http://localhost:5000   # needs the NOVAFLOW_S3_* values as AWS_* env
```

In the UI, a video's details say **"Analysed by: Local model ·
qwen3.5:4b@d8b0f5e9760c"**. A run with the test provider says "Test
provider" instead.

## 4. Stop, start, update

```bash
docker compose stop            # keeps every volume
docker compose start
docker compose up --build -d   # after pulling new code
docker compose down            # removes containers; volumes stay
```

`docker compose down -v` **deletes all data** (accounts, projects and
media). Do not use it unless that is what you want.

## 5. Back up and restore

State lives in three places. Back up all three together.

| What | Where | Back up with |
| :-- | :-- | :-- |
| Accounts, projects, jobs, results | volume `novaflow_mongo-data` | `docker compose exec mongo mongodump --archive=/tmp/db.archive && docker compose cp mongo:/tmp/db.archive ./backup/` |
| Uploaded and corrected media | volume `novaflow_s3-data` | `docker compose stop s3 && docker run --rm -v novaflow_s3-data:/d -v "$PWD/backup":/b alpine tar czf /b/s3-data.tgz -C /d . && docker compose start s3` |
| Secrets, including the storage encryption key | `.env` | copy it somewhere private; **without `NOVAFLOW_S3_SSE_KEY` the media cannot be decrypted** |

**Tested 2026-12-21:**

- A `mongodump --archive` streamed out of the `mongo` container and restored
  into a fresh `mongo:7` gave identical counts across seven collections.
- The `s3-data` volume archive (6.8 MB), restored into a fresh volume under
  a throwaway SeaweedFS with the same `.env` keys, served a stored video
  back with SSE AES256.
- On Windows Git Bash, stream the dump through stdout
  (`mongodump --archive > db.archive`). A `/tmp/...` argument is rewritten
  into a Windows path.

To restore:

1. Put `.env` back.
2. Extract the tarball into a fresh `novaflow_s3-data` volume.
3. Start the stack.
4. Run `mongorestore --archive` inside the `mongo` container.

## 5a. Measured performance (development host, `qwen3.5:4b`, 896 px)

| Work | Measured |
| :-- | :-- |
| Synthetic frame | mean 15.4-16.6 s, p95 23 s |
| Real photograph | mean 26.8 s, p95 46 s; more objects mean more output |
| 640 px frames | 12% faster but worse boxes; not the default |
| Planning step | mean 5.2 s |
| Byte-identical frames | analysed once per job (exact reuse) |
| OCR + transcription | 0.2-1 s per frame; transcription 0.45x real time |
| Image generation | 26-44 s per 512x512 image, model load 11-22 s, peak 5.6 GB (API container 5.73 GiB); give the Docker VM 8-10 GB |
| Resident memory | Ollama about 3.2-3.4 GB while loaded (unloads after `LOCAL_MODEL_KEEP_ALIVE`, default 5 min); containers about 3 GB |

On a 15 GB host with desktop applications open, free RAM fell to about
1.6 GB. Close heavy applications before long runs.

## 6. Recovery

- **A worker or the API crashes.** Jobs are leased, so the next worker
  resumes them. `docker compose restart worker` is safe.
- **Ollama is not running.** Frames fail with `OLLAMA_UNREACHABLE`, retryable
  once and then reported. The workflow planner falls back to the rules, and
  each step says so. Start Ollama, then use "Retry analysis".
- **The model is not pulled.** Frames fail with `MODEL_NOT_FOUND`
  (permanent). Run `ollama pull qwen3.5:4b`.
- **SeaweedFS answers 403 after editing `.env`.** The credentials changed.
  Restore the old values, or recreate the `s3-data` volume, which loses media.

## 7. Public demonstration: free options assessed (2026-12-21)

| Option | What the sources say | Verdict for NovaFlow |
| :-- | :-- | :-- |
| Hugging Face Spaces, CPU Basic | Official docs: 2 vCPU, 16 GB RAM, 50 GB **non-persistent** disk, sleeps after 48 h idle; persistent storage costs $5-100/month. Unverified community reports say the free tier was restricted or removed for Docker Spaces. | Not suitable. One container, no persistent disk for MongoDB or media, 2 vCPU for a 4B model (minutes per frame), and possibly not free for Docker Spaces. |
| Oracle Cloud Always Free, Ampere A1 | Official docs still show 3,000 OCPU-hours and 18,000 GB-hours a month. A July 2026 InfoQ report and community posts say it was halved to 2 OCPU / 12 GB. Idle instances (p95 CPU below 20% over 7 days) may be reclaimed. A card is required at sign-up. | The closest fit, but **not used**. It needs a payment card on file (a spend risk the owner has not authorized), the limits are disputed, and the ARM image is untested. |
| Render, Railway, Fly.io, Vercel free tiers | Hundreds of MB of RAM, no GPU, sleeping instances. | Cannot hold the models. |

**Conclusion.** There is no option that is continuously free, verified and
free of spend risk for this stack. A public instance would also need the
credential items in CLAUDE.md §1.2 resolved first. The supported
demonstration is this local deployment plus a recorded walkthrough. A local
run is not an always-available public service, and it is not described as one.

Sources: [Spaces overview](https://huggingface.co/docs/hub/en/spaces-overview),
[Spaces storage](https://huggingface.co/docs/hub/spaces-storage),
[Manage Spaces (sleep time)](https://huggingface.co/docs/huggingface_hub/guides/manage-spaces),
[CPU Basic forum report](https://discuss.huggingface.co/t/official-community-complaint-revert-free-cpu-basic-spaces-and-remove-anti-developer-sdk-restrictions/177703),
[Oracle Always Free resources](https://docs.oracle.com/iaas/Content/FreeTier/resourceref.htm),
[InfoQ, Oracle free tier limits](https://infoq.com/news/2026/07/oracle-cloud-free-tier-limits/).
