# Zero-cost deployment feasibility (researched 2026-12-23)

Nothing was provisioned, no tunnel was opened and no paid call was made.
Provider facts come from the official pages linked below, read on
2026-12-23. Free tiers change often, so re-check before acting. "Not
stated" means the official page was silent.

## 1. What NovaFlow actually needs (measured on this host)

| Component | Measured | Hard requirement |
| :-- | :-- | :-- |
| Frontend (Next.js 16) | 107 MiB idle | **Per-request server rendering**: a CSP nonce in `proxy.ts`, so no static export |
| API (FastAPI) | 83 MiB idle; **5.73 GiB peak** during optional image generation | Long-lived process; the session cookie is `SameSite=Strict` and host-only, so the frontend and API must be **same-site** |
| Worker | 249 MiB idle; OCR, Whisper and embeddings load on use | **Always-on** polling process with FFmpeg, multi-minute jobs and leases |
| Local model `qwen3.5:4b` | 4.2B parameters, Q4_K_M, 3.3 GB on disk, **3.2-3.4 GB resident** (ADR 0028) | 26.8 s mean / 46.3 s p95 per frame on a 12-thread laptop (40.9 s with second look) |
| Image model (optional) | 3.9 GB of files, 26-44 s per image | about 6 GB free RAM |
| MongoDB | 333 MiB RAM; 341 MB data volume (development data) | TTL indexes, conditional writes, shared rate limits |
| Object storage | SeaweedFS, 138 MiB | **Presigned POST** with a `content-length-range` policy (D-002), SSE header, conditional copy; uploads up to 100 MiB |

**Code constraints that matter for any cheap deployment:**
- `config.load_s3_endpoint_url` **refuses a custom S3 endpoint in
  production**, so a self-hosted store needs a reviewed production opt-in.
- The Origin guard plus the CSRF token plus the strict cookie mean the
  frontend, API and upload endpoint should share **one origin**, behind a
  reverse proxy.

## 2. Provider findings (free tiers only)

### Frontend hosting
- **Vercel Hobby** ([plan](https://vercel.com/docs/plans/hobby), [limits](https://vercel.com/docs/limits)):
  - SSR and middleware supported;
  - 1M invocations, 4 h active CPU and 100 GB transfer a month;
  - paused for 30 days when exceeded, with no overage purchase.
  - Usable, but on its own domain it is **cross-site** to a separate API,
    which breaks the strict session cookie.
- **Netlify Free** ([credits](https://docs.netlify.com/manage/billing/billing-for-credit-based-plans/credit-based-pricing-plans/)):
  a 300-credit hard cap, about 15 GB of bandwidth or 30 GB-h of functions.
- **Cloudflare Workers Free** ([limits](https://developers.cloudflare.com/workers/platform/limits/)):
  10 ms CPU per request. The page itself says SSR "typically use[s]
  10-20 ms", so it is **unsuitable**.
- **GitHub Pages** ([limits](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)):
  static only. Fine for a portfolio case-study page, not for the app.

### Backend and worker hosting
- **Render Free** ([docs](https://render.com/docs/free)): 0.1 CPU and
  512 MB, sleeps after 15 min, background workers not free. **Unsuitable.**
- **Koyeb Free** ([FAQ](https://www.koyeb.com/docs/faqs/pricing)): 0.1 vCPU
  and 512 MB, scales to zero (cannot be disabled), card required.
  **Unsuitable.**
- **Railway Free** ([trial](https://docs.railway.com/reference/pricing/free-trial)):
  $5 of credit covers about 0.25 vCPU or 500 MB around the clock, then
  services stop. **Unsuitable** for the model.
- **Fly.io** ([free plan](https://docs.fly.io/about/free-trial)): $5 a month
  with a card. Above that the org moves to paid and is **billed**: a cost
  risk.
- **Cloud Run** ([pricing](https://cloud.google.com/run/pricing),
  [free tier](https://docs.cloud.google.com/free/docs/free-cloud-features)):
  - needs a billing account, and overage is billed;
  - the worker-pool allowance is about 0.15 vCPU and 0.28 GiB around the
    clock;
  - 2 vCPU and 4 GiB always-on is about $114 a month.
  - **Unsuitable at $0.**
- **Hugging Face Spaces** ([overview](https://huggingface.co/docs/hub/spaces-overview)):
  CPU Basic gives 2 vCPU and 16 GB, but **Docker Spaces need PRO
  ($9/month)**, and free hardware sleeps after 48 h. Not $0.
- **GitHub Codespaces** ([billing](https://docs.github.com/en/billing/managing-billing-for-your-products/managing-billing-for-github-codespaces/about-billing-for-github-codespaces)):
  - 120 core-hours a month, about 30 h on a 4-core machine;
  - usage is **blocked, not billed**, at the quota without a card;
  - a shared port is public and unauthenticated
    ([ports](https://docs.github.com/en/codespaces/developing-in-a-codespace/forwarding-ports-in-your-codespace)).
  - It is a development product: using it as a demo host is not checked
    against GitHub's terms.
- **Oracle Cloud Always Free** ([resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)):
  - Ampere A1 **2 OCPU and 12 GB** (1,500 OCPU-h and 9,000 GB-h a month);
  - 200 GB block storage, 10 TB egress;
  - **idle instances are reclaimed** when the 95th-percentile CPU, network
    and memory stay below 20% for 7 days;
  - capacity errors are possible, and the card requirement is not stated
    on the page.
  - **The only free host with enough RAM** for the model.

### Database and storage
- **MongoDB Atlas Free** ([limits](https://www.mongodb.com/docs/atlas/reference/free-shared-limitations/)):
  - 0.5 GB, 100 ops/s and 500 connections;
  - 10 GB in and out per 7 days, throttled rather than billed;
  - paused after 30 days with no connections; no backups.
  - **Suitable for a demo.** TTL index support is not stated on the page;
    test it before relying on it.
- **Cloudflare R2** ([pricing](https://developers.cloudflare.com/r2/pricing/)):
  - 10 GB, 1M Class A and 10M Class B operations a month, free egress;
    **billed above that**.
  - **No presigned POST** ([doc](https://developers.cloudflare.com/r2/api/s3/presigned-urls/)).
  - SSE-S3 headers are "Not Implemented"
    ([API](https://developers.cloudflare.com/r2/api/s3/api/)).
  - Needs upload-path code changes.
- **Backblaze B2** ([pricing](https://www.backblaze.com/cloud-storage/pricing),
  [S3 API](https://www.backblaze.com/docs/cloud-storage-s3-compatible-api)):
  10 GB free, but **no presigned POST**. Same code change as R2.
- **Supabase Free** ([limits](https://supabase.com/docs/guides/storage/uploads/file-limits)):
  50 MB maximum file size, which is **below the 100 MiB limit**, and
  projects pause after 1 week.
- **AWS new accounts** ([free](https://aws.amazon.com/free/)): up to $200 of
  credits over 6 months, then the account closes. Not a permanent home.

### Hosted AI inference (instead of the local model)

| Provider | Free allowance | Vision + JSON | Privacy for confidential video | Verdict |
| :-- | :-- | :-- | :-- | :-- |
| [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/platform/pricing/) | 10,000 neurons/day (about 2.3M text input tokens on Llama 3.2 11B Vision; image tokens not documented) | Llama 3.2 11B Vision, Llama 4 Scout, Mistral Small 3.1; per-model JSON support **not verified**; **no Qwen-VL** | "does not use Customer Content ... to train" ([data](https://developers.cloudflare.com/workers-ai/platform/data-usage/)) | Best free fallback, but a **new provider adapter and a different model** (owner decision) |
| [Gemini API free](https://aistudio.google.com/docs/pricing) | per-project, shown in AI Studio | yes | free tier: "Content used to improve our products"; human reviewers may read inputs ([terms](https://aistudio.google.com/docs/terms)) | **Rejected** for confidential video |
| [Groq](https://console.groq.com/docs/rate-limits) | free limits not extracted (the page lists Developer limits) | qwen3.8-27b, max 3 images per request | no retention by default; abuse logs up to 30 days | Unverified |
| [OpenRouter :free](https://openrouter.ai/docs/api-reference/limits) | 50 requests/day (a 60-frame video needs 60) | which free models take images: not verified | depends on the upstream provider | **Unsuitable** volume |
| [Ollama Cloud](https://docs.ollama.com/cloud) | pay-per-token, no free credits | "Cloud models currently do not support structured outputs" | no logging or training | **Fails** the JSON-schema requirement |
| [HF Inference Providers](https://huggingface.co/docs/inference-providers/pricing) | free users: no monthly credits | - | - | Not free |
| [Amazon Bedrock](https://aws.amazon.com/bedrock/pricing/) | no free tier for Nova | yes | AWS terms | Paid (stays optional) |

**No free GPU** is usable for an always-on backend:
- ZeroGPU hosts only Gradio Spaces;
- Codespaces and Oracle Always Free list no GPU.

### Tunnels and authenticated demos
- **Cloudflare Quick Tunnel**
  ([doc](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)):
  - $0, with no account or domain needed;
  - an email allow-list (`--allowed-mail`, cloudflared 2026.9.2 or later)
    gives a one-time PIN login;
  - a random hostname on every run, no uptime guarantee, 200 in-flight
    requests, no SSE.
  - **Best fit for scheduled live demos.**
- **Cloudflare named Tunnel + Access** ([tunnel](https://developers.cloudflare.com/tunnel/get-started/),
  [plans](https://www.cloudflare.com/plans/zero-trust-services/)):
  - Zero Trust Free is $0 for up to 50 users, and the hostname stays stable;
  - **requires a domain on Cloudflare**, which is a registrar cost and so
    not $0.
  - Free-plan request bodies are capped at **100 MB**
    ([413](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/4xx-client-error/error-413/)),
    which is **below the 100 MiB (104.9 MB) upload limit**.
- **Tailscale Funnel** ([doc](https://tailscale.com/kb/1223/funnel)): public,
  with no viewer authentication, in beta; the Personal plan is
  "non-commercial use".
- **ngrok Free** ([limits](https://ngrok.com/docs/pricing-limits/free-plan-limits.md)):
  - 1 GB a month of transfer and 20,000 requests, then all endpoints return
    403;
  - a browser interstitial page.
  - One video upload uses a tenth of the month. **Unsuitable.**

## 3. Architectures compared

| | **A. Complete $0 cloud** (Oracle A1 + Atlas M0) | **B. Laptop backend, authenticated tunnel** | **C. Portfolio page + recorded genuine results + scheduled live sessions (C = static page + B on demand)** | **D. Paid cloud** (comparison only) |
| :-- | :-- | :-- | :-- | :-- |
| Monthly cost | $0 if Oracle accepts the account; a card may be requested for verification (not stated) | $0 with a Quick Tunnel; a domain is needed for a stable hostname (registrar fee) | $0 | about **$45-78 + inference** (Lightsail Compose) or about **$216** (full AWS), from DEPLOYMENT_OPTIONS.md; a GPU or Cloud Run CPU for the local model costs more (about $114 for 2 vCPU/4 GiB always-on) |
| Features | all, including image generation (12 GB) | all | all during live sessions; recordings in between | all |
| Genuine AI | yes, `qwen3.5:4b` on **2 ARM cores**: per-frame time unmeasured, expected several times slower than the laptop | yes, the laptop's model, measured above | yes live; recordings are genuine and dated | yes (Nova, billed; or self-hosted Qwen) |
| Laptop offline | stays up, unless idle-reclaimed | **down** | page up, app down | up |
| Performance | unknown until benchmarked | the measured laptop figures; uploads limited by home upstream | same as B | best |
| Security | public VM to harden (TLS, firewall, OS patching); production mode needs the self-hosted-S3 opt-in | email-OTP gate in front of the app's own auth; nothing listens publicly when the tunnel is closed | smallest exposure | managed IAM/TLS; the most to configure |
| Maintenance | high: OS, Docker, backups, capacity and reclamation | low: start or stop a tunnel per session | lowest | medium-high |
| Code changes | arm64 image build verification; production opt-in for a self-hosted S3 endpoint; same-origin reverse proxy | same-origin reverse proxy (Compose profile); upload cap at or below 95 MiB behind Cloudflare; Secure-cookie and proxy settings; S3 production opt-in **or** an explicitly "demo" development mode | B's changes + a static case-study page | deployment definitions (§9 q9); none to the app logic |
| Provider limits | idle reclamation (an idle demo **will** sit below 20%), capacity errors, terms not verified | Quick Tunnel: random URL each run, no uptime guarantee, 200 concurrent requests | as B | billing |
| Recruiter suitability | good if fast enough; risky if reclaimed before a visit | good for **booked** live demos; no unattended visits | **best overall**: always-available evidence plus booked live proof | best, but not $0 |

**Fully functional deployment vs portfolio demonstration.**
- Only **A** and **D** give an always-available working app, and A at $0
  is unproven: 2-core speed, reclamation and account acceptance are all
  open.
- **B** is the full product, but only while the laptop runs.
- **C** is a portfolio demonstration. Its hosted part must contain only
  real recordings and documents, labelled with date and commit, never a
  simulated app.

## 4. Recommendation

1. **Adopt C now ($0).**
   - A static case-study page (GitHub Pages or the README) with a recorded
     walkthrough of real runs, screenshots and the measured evaluation.
   - Plus **B for booked live sessions**: the laptop stack behind one
     Cloudflare Quick Tunnel, using an email allow-list for the invited
     reviewers.
2. **Changes needed before B** (implement only after approval):
   - a same-origin reverse-proxy Compose profile (`/` frontend, `/api`
     API, `/s3` uploads), so one tunnel and the strict cookie both work;
   - an explicit, reviewed production opt-in for the self-hosted S3
     endpoint, preserving the POST policy and SSE, so the demo runs with
     production hardening, not development defaults;
   - `MAX_UPLOAD_BYTES` at or below 95 MiB behind Cloudflare;
   - `TRUSTED_PROXY_COUNT=1`;
   - `scripts/preflight.py` must pass in the demo configuration.
3. **Optional experiment toward A:** if you can create an Oracle account,
   first benchmark one frame of `qwen3.5:4b` on A1 (2 OCPU). Commit to A
   only if latency is acceptable and the reclamation risk is managed.
4. **D only with a budget decision.** Amazon Nova stays an optional,
   billed path.

## 5. Security status and remaining blockers

**Local key (verified 2026-12-23, never displayed):**
- `NOVAFLOW_JWT_SECRET_KEY` is 64 characters, not blocklisted, roughly
  336 bits by a character-frequency estimate;
- the running API and worker hold the same key (digest comparison);
- preflight under production rules: 0 refused, nothing echoed.

**Historical key:** not configured anywhere checked on this machine:
- process, user and system environment variables;
- 29 Docker containers and 42 images;
- 488 project files;
- 22 home dotfiles and `.config` entries.

It appears only in the intended blocklist, its test, three historical
audit documents and a git-ignored pytest cache. Environments elsewhere
(other machines, past hosting, password managers) can only be confirmed by
you: see OWNER_CREDENTIAL_ACTIONS.md.

**21st.dev:** no API key is configured on this machine (`~/.claude.json`
mentions the OAuth plugin, with no key field). Revocation on 21st.dev is
yours to do.

**Deployment blockers** (beyond CLOSURE.md §6):
- the two code changes in §4.2;
- an architecture decision;
- for A, an Oracle account and the benchmark;
- for a stable hostname, a domain.
