# Deployment options: costs and requirements (2026-12-21)

**Nothing here has been provisioned.** No AWS account was queried and
authorized spend is $0. This document prepares an owner decision.
DEPLOYMENT.md holds the production topology, release and rollback
procedure.

## 0. Price sources and what changed since Phase 12

Unless marked otherwise, every AWS price below was read from the **official
AWS Price List bulk API** for us-east-1:
`pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<service>/current/us-east-1/index.json`.
The publication dates were 2026-12-10 to 2026-12-14; Rekognition and App
Runner were 2026-09-11. "Official page" means the provider's own pricing
page, read on 2026-12-21. Estimates assume 730 hours per month, on-demand
pricing, and exclude tax and free tiers.

| Item | Price | Source |
| :-- | :-- | :-- |
| Fargate x86 | $0.04048 per vCPU-hour, $0.004445 per GB-hour | Price List (AmazonECS) |
| Fargate ARM (Graviton) | $0.03238 per vCPU-hour, $0.00356 per GB-hour | Price List |
| Application Load Balancer | $0.0225 per hour + $0.008 per LCU-hour | Price List (AWSELB) |
| Public IPv4 address | $0.005 per hour | Price List (AmazonVPC) |
| NAT gateway | $0.045 per hour + $0.045 per GB | Official VPC page. The rate shown was **Ohio**; the us-east-1 line was not legible, but it is the same rate in the Phase 12 research. **Confirm in the console.** |
| Lightsail Linux, public IPv4 | $12 (2 GB), $24 (4 GB, 2 vCPU, 80 GB SSD, 4 TB transfer), $44 (8 GB, 2 vCPU, 160 GB, 5 TB) per month | Official page; Price List hourly $0.01612, $0.03225, $0.05913 |
| S3 Standard | $0.023 per GB-month; $0.005 per 1,000 PUT/COPY/POST/LIST; $0.0004 per 1,000 GET | Price List (AmazonS3) |
| Secrets Manager | $0.40 per secret-month + $0.05 per 10,000 calls | Price List |
| ECR storage | $0.10 per GB-month | Price List |
| MongoDB Atlas | Free M0: $0, 512 MB, "best for learning". Flex: $0.01/h, **up to $30/month**, 5 GB. Dedicated: from $0.08/h, about **$56.94/month** | Official mongodb.com/pricing. MongoDB rates M10/M20 "pre-production and small, non-critical workloads" |
| **App Runner** | **Closed to new customers since 2026-04-30** (official notice) | Not an option |
| AWS Free Tier (new accounts) | $100 in credits plus up to $100 earned, for 6 months. The page does not state whether credits cover Bedrock | Official aws.amazon.com/free |

### Bedrock and AI services (Price List, us-east-1, on-demand standard)

| Model or service | Price | Notes |
| :-- | :-- | :-- |
| Nova Pro v1 (`amazon.nova-pro-v1:0`) | $0.0008 per 1K input, $0.0032 per 1K output | The code default. Lifecycle Active |
| Nova Lite v1 (`amazon.nova-lite-v1:0`) | $0.00006 per 1K input, $0.00024 per 1K output | Active, image input supported, in-region us-east-1 (model card) |
| Nova Micro v1 | $0.000035 / $0.00014 | **Text only**: cannot analyse frames |
| Nova 2 Lite | in-region $0.00033 / $0.00275; global profile $0.0003 / $0.0025 | Not in-region in us-east-1 (Phase 12): use the `us.` or global profile. 230 tokens per image |
| Nova 2 Pro | in-region $0.001375 per 1K image or text input, $0.011 per 1K output | |
| Nova 2 Omni | $0.0003 per 1K input, $0.0028 per 1K text output, **$0.044 per 1K output image tokens** | Image generation exists. Inpainting support is **unverified** |
| **Nova Canvas** | was $0.04 to $0.08 per image | **Reached end of life 2026-09-30**: calls fail with `ResourceNotFoundException` (official model card) |
| Titan Text Embeddings V2 | $0.00002 per 1K tokens | Not needed: local embeddings (ADR 0019) |
| Amazon Transcribe | $0.0001 per second ($0.006 per minute) | Not needed: local transcription (ADR 0020) |
| Textract DetectDocumentText | $1.50 per 1,000 pages | Not needed: local OCR (ADR 0020) |

**Inference cost per analysed frame.** This is derived, not measured: no
Bedrock call has ever been made. A 1280 px frame is about 1,800 image tokens
on Nova v1, or 230 on Nova 2, plus about 700 instruction tokens and about
400 output tokens (the cap is 1,000).

| Model | Per frame | Per one-minute video (60 frames at 1 fps) | 100 videos | 1,000 videos |
| :-- | --: | --: | --: | --: |
| Nova Pro v1 | $0.0033 | $0.20 | $19.68 | $196.80 |
| Nova 2 Lite (in-region rate) | $0.0014 | $0.084 | $8.44 | $84.41 |
| Nova Lite v1 | $0.00025 | $0.015 | $1.48 | $14.76 |

Retries are billed again. The worst case multiplies by
`AWS_MAX_ATTEMPTS` x `BEDROCK_MAX_ATTEMPTS`. Adaptive sampling adds frames,
capped by `MAX_FRAMES_PER_VIDEO` (default 120). Lite v1 is 13x cheaper than
Pro, but **detection quality is unmeasured for both**. Phase 9's evaluation
harness must run on the real models before a default changes (§9 q6).

**OCR, transcription and semantic retrieval add $0** in every option. They
run on the host, at the cost of CPU and memory (ADR 0019, ADR 0020).

## Option A: minimum-cost portfolio demonstration

The goal is to prove the real path once and give viewers a reproducible demo
without leaving anything running.

| Part | What | Cost |
| :-- | :-- | --: |
| Demo for viewers | `docker compose up --build` from a fresh clone. Real FFmpeg, local OCR, transcription and embeddings, Moto storage and the **labelled** test provider. Plus screenshots and a recorded walkthrough in the README | **$0** |
| One live proof | CLOUD_VALIDATION_PLAN.md: one private bucket, a 10 s synthetic clip, at most 10 Nova Pro calls, then delete the bucket | **$0.07** worst case; ceiling $1 |
| Optional live demo session | The local stack pointed at real S3 and Bedrock for a recorded session, for example 20 one-minute clips | $0.30 (Nova Lite v1) to $3.94 (Nova Pro) |
| Running cost | Nothing stays provisioned. The bucket is emptied and deleted after the proof | **$0/month** |

- **Requires:** an AWS account (Free Tier credits may apply), Bedrock model
  access enabled for Nova in us-east-1, a least-privilege IAM principal per
  CLOUD_VALIDATION_PLAN.md §4, and an AWS Budget alert at the ceiling.
- **Proves:** the real S3 upload policy and the real Nova request/response,
  with measured token use per frame. **Does not provide:** a public URL, or
  any availability.
- **Engineering still needed:** none. The plan and code exist.

## Option B: budget-friendly, continuously available

One Lightsail instance runs the existing Compose services. The production
settings are below.

| Part | Choice | Per month |
| :-- | :-- | --: |
| Host | Lightsail 8 GB / 2 vCPU / 160 GB SSD / 5 TB transfer. 4 GB is too tight once the API and the worker each load the local models (about 0.5 to 1 GB per process) and FFmpeg runs | $44.00 |
| TLS | Caddy or Traefik container with Let's Encrypt | $0 |
| Database | Atlas Flex. Or self-hosted `mongo:7` on the host with scheduled `mongodump` to S3: $0 extra, but backups and upgrades become yours | $0 to $30 |
| Media | S3 bucket from `infra/cloudformation/storage.yaml`, a few GB | about $0.10 to $1 |
| Secrets | `.env` on the host (root-only, 600), or Secrets Manager with 2 secrets | $0 to $0.80 |
| DNS / domain | Any registrar. Route 53 hosted zone $0.50/month (not re-verified) | about $1 to $2 |
| **Fixed subtotal** | | **≈ $45 to $78** |
| Bedrock | Per use (table above) | e.g. 100 videos: $1.48 (Lite v1) to $19.68 (Pro) |

- **Trade-offs:** one host means no high availability. A host failure is
  downtime until a snapshot is restored (Lightsail snapshots cost extra).
  Worker and API compete for 2 vCPUs. Suitable for a portfolio or a small
  pilot, not for production SLAs.
- **Engineering still needed (free):** a production Compose override that
  removes Moto and the fixture provider (both are refused in production
  anyway), adds the TLS proxy, sets `NOVAFLOW_ENV=production`, the
  `*_CUTOVER` declarations and `TRUSTED_PROXY_COUNT=1`, and binds only
  443/80. It also needs a backup cron. None of this can be verified without
  a host.

## Option C: full AWS production

This is the ECS Fargate topology in DEPLOYMENT.md §2. It is re-costed here
because the worker now holds the OCR and transcription models.

| Component | Sizing | Per month (x86) | ARM / Graviton |
| :-- | :-- | --: | --: |
| API | 2 tasks x 0.5 vCPU / 1 GB (holds the embedding model) | $36.04 | $28.84 |
| Worker | 1 task x 1 vCPU / 3 GB (OCR, Whisper, embeddings, FFmpeg) | $39.28 | $31.43 |
| Frontend | 1 task x 0.5 vCPU / 1 GB | $18.02 | $14.42 |
| ALB | 1, about 1 LCU average | $22.27 | $22.27 |
| ALB public IPv4 | 2 AZs | $7.30 | $7.30 |
| NAT gateway | 1 (single AZ), 10 GB | $33.30 | $33.30 |
| MongoDB Atlas | Dedicated (M10 class) | $56.94 | $56.94 |
| Secrets Manager | 2 secrets | $0.80 | $0.80 |
| ECR | about 3 GB of images | $0.30 | $0.30 |
| S3, CloudWatch Logs | small at this scale | about $2 to $5 | about $2 to $5 |
| **Fixed subtotal** | | **≈ $216 to $219** | **≈ $198 to $201** |
| Bedrock | per use | + $0.015 to $0.20 per one-minute video | same |

- **Savings to evaluate:** an S3 gateway endpoint (free) to keep media off
  the NAT, Fargate Spot for the worker (interruptions are safe: leases plus
  recovery), and Graviton. The Python wheels in use (onnxruntime,
  CTranslate2, OpenCV headless) publish aarch64 builds; an ARM image build
  has not been tested.
- **High availability:** 2 API tasks across 2 AZs, Atlas replication, and
  S3. The worker is recoverable rather than highly available: a lost task's
  lease expires and the next task resumes the job.
- **Requires:** owner authorization of this plan and a monthly ceiling,
  credential rotation and revocation (CLAUDE.md §1.2), a domain, ACM, Atlas
  network peering or a private endpoint, and the IAM roles from
  `infra/iam_policy_least_privilege.json` with placeholders substituted.
- **Engineering still needed (free, unverifiable without AWS):** an
  infrastructure-as-code stack for VPC, ECS, ALB and roles (only S3 storage
  exists as CloudFormation today), plus a CI deploy job gated by a GitHub
  environment approval.

## Recommendation

Start with **Option A** to measure real token use and the S3 policy at a
cost of cents. Re-price B and C from those measured tokens. Choose **B** for
a portfolio that stays online for about $45 to $78 a month plus inference,
and **C** only for real users. Keep Nova Pro v1 as the default until the
Phase 9 harness has compared it with Nova Lite v1 and Nova 2 Lite on the
real service.
