# Final deployment architecture: Oracle feasibility and secure fallback (2026-12-23)

This builds on [ZERO_COST_DEPLOYMENT_FEASIBILITY.md](ZERO_COST_DEPLOYMENT_FEASIBILITY.md)
without repeating it. Nothing was provisioned, no account was created and
no tunnel was opened. Provider facts come from official pages read on
2026-12-23. Every measurement below was run on this machine.

## 1. Oracle Cloud Always Free: official facts

| Item | Official statement | Source |
| :-- | :-- | :-- |
| Eligibility from India | **Not stated** on the docs pages. The Free Tier FAQ and landing page returned HTTP 403 to our fetch, so this is unverified | [freetier.htm](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm) |
| Card | "most users need a mobile phone number and a credit card"; card "authorized for $1 USD" at sign-up; "will not be charged unless you upgrade". Debit, prepaid and virtual cards: not stated | [freetier.htm](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier.htm), [payment](https://docs.oracle.com/en-us/iaas/Content/Billing/Tasks/changingpaymentmethod.htm) |
| A1 allocation (Always Free) | 1,500 OCPU-h and 9,000 GB-h a month, "equivalent to 2 OCPUs and 12 GB of memory"; one VM or two 1-OCPU VMs | [Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) |
| A1 allocation (paid/trial) | "first 3,000 OCPU hours and 18,000 GB hours" (4 OCPU / 24 GB), but only for paid and trial tenancies. Upgrading needs a $100 authorization and makes overage billable | [arm.htm](https://docs.oracle.com/en-us/iaas/Content/Compute/References/arm.htm) |
| Region | Always Free compute must be in the **home region** | Always Free resources |
| Capacity | "out of host capacity" means "a temporary lack of Always Free shapes in your home region": **not guaranteed** | Always Free resources |
| Idle reclamation | idle if, over 7 days, CPU p95 < 20% **and** network < 20% **and** memory < 20% (A1); "may be reclaimed"; no notice period stated | Always Free resources |
| Storage | 200 GB block storage in total (boot volumes count; about 47-50 GB each); 20 GB object storage | Always Free resources |
| Network | 10 TB a month outbound; 1 flexible load balancer at 10 Mbps; 1 network load balancer; 150 certificates. The free LB terminating TLS is **not confirmed**. The number of free public IPs is not stated | Always Free resources, [public IPs](https://docs.oracle.com/en-us/iaas/Content/Network/Tasks/managingpublicIPs.htm) |
| Trial end | Always Free resources keep running. A1 above 2 OCPU / 12 GB is "disabled and then deleted after 30 days" unless upgraded | freetier.htm |
| OS images | Oracle Linux and Ubuntu are Always Free-eligible on A1 | Always Free resources, arm.htm |

## 2. ARM64 compatibility (verified by building and running, under emulation)

| Component | Result |
| :-- | :-- |
| Backend image (`linux/arm64`) | **Builds** from the hash-locked runtime lock: every wheel resolved for aarch64; models fetched at build time |
| Native libraries | 18/18 import on aarch64: numpy, OpenCV, ONNX Runtime, CTranslate2, faster-whisper, RapidOCR, fastembed, py-rust-stemmers, PyMongo, argon2, PyAV, Shapely, pyclipper, tokenizers, pypdf, boto3, FastAPI, PyJWT |
| FFmpeg / ffprobe | 7.1.6 (Debian arm64) |
| Embeddings (bge-small) | ran; the brand rule ranked above unrelated text (0.530 vs 0.469) |
| OCR (RapidOCR) | read "NOVAFLOW", "2026" |
| Whisper base.en | loaded and transcribed |
| Image generation (LCM ONNX) | files SHA-256-verified; all three sessions created; the text encoder produced a finite (1, 77, 768) tensor |
| Backend modules | `app`, `worker`, `pipeline`, `local_image`, `analysis_provider` import |
| Frontend image (`linux/arm64`) | **Builds**; Node 24.24; `sharp` loads libvips 8.18.8; serves `/` (200) with a nonce CSP |
| MongoDB 7, SeaweedFS 4.59, Ollama, node:24-slim, python:3.11-slim | all publish `linux/arm64` images |
| `qwen3.5:4b` | GGUF weights are architecture-independent, and Ollama publishes arm64. **Not run on real ARM hardware.** |

Emulated timings are meaningless and are not reported. A full 512 px image
generation was not run under emulation.

## 3. Resource requirements (measured on this host)

| | Measured |
| :-- | :-- |
| Services at peak during an analysis job | worker 445 MiB, MongoDB 308 MiB, SeaweedFS 182 MiB, frontend 111 MiB, API 95 MiB: **1.11 GiB** |
| Model resident | 3.1-3.2 GB (`ollama ps`) |
| Analysis total | **about 4.3 GB + OS**: fits 12 GB with room |
| Optional image generation | **+5.7 GiB peak**: with the model also resident about 10+ GB, too tight. Unload the model first, or disable generation on A1 |
| Disk | backend image 2.28 GB, frontend 1.03 GB, Mongo and SeaweedFS images about 1.2 GB each, model 3.3 GB, image model 3.9 GB: **about 13 GB** before data |

### Inference speed without a GPU

**Correction.** The laptop figures in earlier reports were **not**
CPU-only. `ollama ps` shows "38%/62% CPU/GPU": the integrated Radeon GPU
does most of the work. Oracle A1 has no GPU, so here is one real 896 px
frame, uncached, with `num_gpu: 0`, on the Ryzen 5 5600H:

| Configuration | Prompt processing | Generation | One frame |
| :-- | --: | --: | --: |
| Laptop default (with iGPU) | cached run | 12.95 tok/s | about 24 s |
| CPU only, 12 threads | 34.6 tok/s | 7.9 tok/s | 31.7 s (883 in / 47 out) |
| **CPU only, 2 threads** (proxy for 2 OCPU) | **16.3 tok/s** | **6.6 tok/s** | **93.5 s** (1,023 in / 200 out) |

**Estimate for A1:**
- 2 Ampere Neoverse-N1 cores are unlikely to beat 2 Zen 3 cores at this
  workload, so expect **about 1.5-3 minutes per analysed frame**, plus a
  close-up second look for each boxed finding.
- A 10-second clip at 1 fps is up to 10 unique frames, so **about 15-30
  minutes**. A 60-second clip takes **1.5-3 hours**.
- Image generation (26-44 s on the laptop's CPU) would take several
  minutes per image.
- Verify all of this with one benchmark on A1 before committing.

## 4. Oracle verdict

**Technically feasible at $0, practically limited, and not guaranteed.**
- Every component runs on ARM64, and the memory fits.
- It stays $0 only if you never upgrade, keep to one A1 VM within
  2 OCPU / 12 GB and 200 GB, and stay under 10 TB of egress.
- Analysis will be **slow**: minutes per frame, so short clips only, one
  job at a time.
- **Account eligibility from India is unverified** (the official FAQ was
  unreachable).
- A credit card with a $1 authorization is required; whether a debit card
  works is not stated.
- Capacity in your home region is not guaranteed.
- **Reclamation:** an idle VM is reclaimable. Keeping the model resident
  (`LOCAL_MODEL_KEEP_ALIVE=-1`) holds memory at about 5 GB of 12 (over
  20%). By the stated rule, an instance is idle only if **all three**
  metrics are under 20%, so it would not count as idle. That is an
  interpretation of the rule, not a guarantee. CPU must never be burned
  artificially.
- **HTTPS without buying a domain** has three options:
  - a Cloudflare Quick Tunnel from the VM (see §5);
  - a Let's Encrypt **IP-address certificate**, which needs the
    `shortlived` profile (about 6 days, so renewal must be automated) and
    an ACME client that supports profile selection
    ([profiles](https://letsencrypt.org/docs/profiles/)); this exposes the
    login page publicly;
  - a paid domain.

**Account setup checklist (yours, at oracle.com, when you choose to):**
1. A mobile number and a credit card that accepts a $1 authorization.
2. Choose the **home region** carefully (permanent); try the India
   regions first and expect capacity errors.
3. Stay on Free Tier: **do not upgrade** to Pay As You Go, because that
   needs a $100 authorization and makes overage billable.
4. Create one `VM.Standard.A1.Flex` with 2 OCPU / 12 GB, Ubuntu (aarch64),
   and a 100 GB boot volume.
5. Open **no** inbound ports except SSH from your own IP; reach the app
   only through the tunnel.

## 5. Secure access without a domain

| Option | Authentication | Domain needed | Fit |
| :-- | :-- | :-- | :-- |
| **Cloudflare Quick Tunnel + `--allowed-mail`** ([doc](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)) | **Email one-time PIN**, documented: "Use `--allowed-mail` to require email authentication." Needs cloudflared **2026.9.2+** | **No** | **Chosen.** Limits: hostname changes each run; "no uptime guarantee"; 200 in-flight requests; no SSE (NovaFlow polls, so no impact); "for testing and development"; the allow-list changes only on restart; needs an interactive browser |
| Cloudflare named Tunnel + Access ([doc](https://developers.cloudflare.com/cloudflare-one/applications/configure-apps/self-hosted-public-app/)) | Access OTP | **Yes**: "Domains must belong to an active zone"; Zero Trust onboarding asks for payment details ("you will not be charged") | Stable URL, but needs a domain (paid) |
| Tailscale node sharing ([doc](https://tailscale.com/kb/1084/sharing)) + Serve ([doc](https://tailscale.com/kb/1312/serve)) | Tailscale identity, tailnet-only | No | Secure, but each reviewer must install Tailscale and accept a share as a tailnet admin: too much friction for recruiters |
| Let's Encrypt IP certificate | the app's own login only | No | Public login page; 6-day certificates |

`cloudflared` ships Linux ARM64 builds
([downloads](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)),
so the same access layer works on the laptop and on Oracle.

## 6. Recommended final architecture

**One hardened "demo profile", deployable on two hosts, plus a permanent
portfolio page:**

```
Reviewer browser
   │  HTTPS, email one-time PIN (Cloudflare Quick Tunnel, --allowed-mail)
   ▼
cloudflared  ── outbound only; no inbound port is opened
   │
Caddy on 127.0.0.1:8080, one origin
   ├── /api/*              → api  (prefix stripped)  FastAPI, NOVAFLOW_ENV=production
   ├── /novaflow-local/*   → s3   (presigned POST uploads, SSE)  SeaweedFS
   └── /*                  → frontend (Next.js, nonce CSP)
api / worker → MongoDB, SeaweedFS (internal network, no published ports)
worker → Ollama qwen3.5:4b (loopback / internal only)
```

- **Host 1, laptop (available now):** scheduled live sessions. Fastest
  host: the integrated GPU assists, about 24 s per frame.
- **Host 2, Oracle A1 (optional, after you create the account):** always
  on, slow (minutes per frame), same profile.
- **Portfolio page (always on):**
  - GitHub Pages (enabling it is a repository setting, so it needs your
    approval);
  - recordings of real runs made from our own synthetic clips, labelled
    with date and commit (real-v1 photographs are never redistributed);
  - the measured results;
  - an honest availability note: "Live sessions by invitation; the app is
    online only during scheduled sessions", or "always on, slow" if Oracle
    is used.

**Security properties:**
- **Never exposed:** Mongo, SeaweedFS's admin and filer ports, Ollama, the
  API docs and the development server. Only Caddy is reachable, and only
  through the tunnel, behind email OTP and then the app's own login.
- **Production mode:**
  - `Secure`, `SameSite=Strict` host-only cookies;
  - the Origin guard plus CSRF token on the one origin;
  - Argon2id;
  - shared rate limits;
  - API docs off.
- **Isolated demo data:** a separate Compose project with its own volumes
  and fresh secrets from `init_local_env.py`.
- **Controlled shutdown:** the session script stops the tunnel first, then
  the stack, on Ctrl+C or when its time limit expires.

## 7. Required implementation changes (not started; need your approval)

1. **Frontend: same-origin API base.**
   - Accept a relative `NEXT_PUBLIC_API_URL=/api`, and same-origin uploads,
     so one build serves any tunnel hostname. `env.ts` currently rejects
     paths.
   - CSP `connect-src 'self'`; tests.
2. **Backend: explicit production opt-in for a self-hosted S3-compatible
   store.**
   - A flag such as `S3_SELF_HOSTED=true`, requiring an `https` public
     endpoint.
   - Keeps the POST policy, SSE and conditional copy.
   - Covered by preflight; tests and an ADR.
   - Today `config.load_s3_endpoint_url` refuses it in production.
3. **`compose.demo.yaml`** (overlay):
   - Caddy (official image, multi-arch) with the routing above;
   - `NOVAFLOW_ENV=production`, `MAX_UPLOAD_BYTES` = 95 MiB (Cloudflare's
     100 MB body cap), `TRUSTED_PROXY_COUNT` matched to cloudflared and
     Caddy, `LOCAL_MODEL_KEEP_ALIVE`;
   - no published ports except Caddy on loopback.
4. **`scripts/demo_session.py`:**
   - preflight, start, launch the Quick Tunnel with `--allowed-mail`, read
     the hostname, set `CORS_ALLOWED_ORIGINS`, `API_URL` and the public S3
     endpoint for that hostname, then restart the API;
   - print the URL; time limit; ordered shutdown;
   - it never prints secrets.
5. **Verification:**
   - the 52-check probe and the UI crawl through the proxy origin;
   - the smoke test on the demo profile;
   - an ARM64 run on A1 if Oracle is chosen.
6. **Portfolio page and recordings** (Playwright video of real runs on
   synthetic clips).
7. **On Oracle only:**
   - a native ARM64 build on the VM;
   - Ollama install and `ollama pull qwen3.5:4b`;
   - disable or schedule image generation to respect the 12 GB.

**No new paid dependency, no new AI provider, no product rewrite.**
Caddy and cloudflared are free, open-source infrastructure.

## 8. Remaining risks

- **Quick Tunnel:**
  - terms say "for testing and development";
  - the hostname changes each run, and the allow-list changes only on
    restart;
  - no uptime guarantee.
- **The Cloudflare 100 MB body cap** is documented for proxied zones; it
  is assumed (not confirmed) for Quick Tunnels, hence the 95 MiB cap.
- **Laptop host:**
  - offline whenever the laptop is;
  - **sleep must be disabled during a session**: D-008 was a lid-close
    sleep;
  - home upload bandwidth limits video playback.
- **Oracle:**
  - unverified India eligibility and card acceptance;
  - capacity and reclamation;
  - about 1.5-3 min per frame until benchmarked;
  - image generation memory.
- **Credentials:** confirmation that the historical JWT value was never
  used elsewhere, and the 21st.dev revocation, are still pending from you
  (OWNER_CREDENTIAL_ACTIONS.md).
