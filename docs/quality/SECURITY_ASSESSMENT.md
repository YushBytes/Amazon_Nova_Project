# Security assessment (quality audit, 2026-12-22)

> **Update 2026-12-24:** [PRODUCT_QUALITY_REPORT.md](PRODUCT_QUALITY_REPORT.md) has
> the re-run probes: 52/52 in development mode, 52/52 and 28/28 behind the production-mode proxy. Gitleaks found nothing in the full history; `npm audit` reports 0 for shipped packages; pip-audit reports one unreachable Pillow advisory ([detail](../security/DEPENDENCY_SECURITY.md)).

**Scope:** the running local Compose stack and the source tree.

**Method:**
- `scripts/audit_api.py`: 52 checks against the real HTTP API with fresh,
  isolated accounts;
- the backend security suites;
- the Security workflow (pip-audit, `npm audit --omit=dev`, gitleaks over
  the full history), which passed on `c3979b2`.

The design references are `docs/security/THREAT_MODEL.md`,
`AUTHENTICATION.md` and `docs/SECURITY_AUDIT.md`.

## Results against the running stack (52/52 after the D-002 fix)

| OWASP area | Checks (all PASS) |
| :-- | :-- |
| A01 Broken access control | 12 cross-tenant operations answer 404 (project read/patch/archive, documents, videos, reports, policy, knowledge search, video/findings/workflows/analysis); foreign remediations are not listed; a media token for one video cannot fetch another |
| A02 Cryptographic failures | session cookie is HttpOnly + SameSite=Strict; only the SHA-256 digest of the session token is stored (`test_security_auth`); the historical hardcoded JWT secret is refused in every environment (12 blocklisted values x 2 environments, earlier round) |
| A03 Injection | `{"$ne": ""}` in login -> 422; search text is literal (`.*` finds nothing); markup in names is stored literally and rendered escaped by React; CSV export is formula-safe (`test_reports`) |
| A04 Insecure design | spending agent steps need an approval bound to a state hash; tools are allowlisted; model and document text never select a tool |
| A05 Misconfiguration | nonce CSP with `frame-ancestors`, no `unsafe-eval`; `nosniff`; a foreign origin gets no CORS grant; API docs are off in production |
| A07 Authentication | identical answers for a wrong password and an unknown user; login throttled (429); a password change ends the other sessions; logout ends the session |
| A08 Integrity | uploads are signed to the declared size (D-002) and the exact size is re-checked at finalize; model files are SHA-256-verified at a pinned revision (fail closed) |
| A10 SSRF | `OLLAMA_URL` must be loopback, private or a single-label service name unless `OLLAMA_ALLOW_REMOTE=true` (`test_local_analysis`) |
| CSRF | an unsafe request without the session's CSRF token, or from a foreign Origin, is refused |
| Path traversal | `/uploads/..%2f..`, `/uploads/../../etc/passwd` and an unsigned media path are all refused |
| Uploads | bad extension, over-size declaration, non-PDF document refused; a malformed PDF ends `failed`; a non-video file fails with a safe message (no path, bucket or stack trace) |

## Defect found

**D-002** (Medium), fixed in `18811c2`. The presigned upload allowed any
body up to the global 100 MiB limit, whatever size had been declared.

## Residual risks, owner-only items

- **Exposed historical credentials.** Rotation of the historical
  `JWT_SECRET_KEY` value and revocation of the exposed 21st.dev API key are
  **not confirmed**: there is no evidence either way. See
  `docs/operations/OWNER_CREDENTIAL_ACTIONS.md`. Public deployment stays
  blocked until both are confirmed.
- **Media tokens travel in URLs**, so they can appear in browser history,
  `Referer` headers and proxy logs. Mitigations: short life, scoped to one
  video, redacted from this service's logs.
- **Upload validation does not prove a file is a safe video.** There is no
  content scanning.
- **Dependency advisories.** pip-audit and `npm audit --omit=dev` passed on
  `c3979b2`. Earlier assessed-but-not-exploitable advisories are in
  `docs/security/DEPENDENCY_SECURITY.md`.
- **Prompt injection.** The model sees untrusted frames, OCR text and
  transcripts. Its output is parsed strictly and cannot select tools, but a
  crafted frame could still bias a finding. Every finding is a model
  judgment that a person reviews.

## Verdict

**Security: CONDITIONAL PASS** for local use.

Every probed control holds. Public deployment depends on the owner
confirming credential rotation and revocation. No AWS IAM, bucket policy or
TLS configuration has been deployed or tested.
