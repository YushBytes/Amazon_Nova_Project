# Dependency security

Living record of dependency advisories, what was done about each, and any risk
that is knowingly accepted. **A green Security workflow does not mean zero
advisories:** the pip-audit step is `continue-on-error` and only reports.

## 1. Method

- Tool: `pip-audit 2.9.0` (same version CI pins). From upgrade Phase 1 it
  audits the hashed runtime lock, `backend/requirements.lock`, with
  `--disable-pip` — exactly the versions a deployment installs (ADR 0004).
  The audit of §2 was taken against `requirements.txt` before the lock existed.
- Advisory data: PyPI / OSV as returned by pip-audit, cross-checked against
  each GHSA's stated affected range and fixed versions.
- Reachability: judged from source, and stated as a judgement — an unused code
  path today can become used tomorrow, so "not reachable" never means
  "ignore".

## 2. Audit of 2026-12-13 (upgrade Phase 1)

Reproduced the Phase 0 CI result exactly: **8 advisories in 4 packages.**

| Package | Version | Advisory (aliases) | Direct? | Affected functionality | Fixed in | Reachable here? | Action |
| :-- | :-- | :-- | :-- | :-- | :-- | :-- | :-- |
| dnspython | 2.9.0 | GHSA-vvf4-9x63-8xvv (CVE-2026-128089) | **Direct** (pinned for pymongo) | `dns.rdata.from_text` WKS record: unbounded memory/CPU from a crafted zone file | 2.9.2 | No — pymongo uses dnspython for `mongodb+srv` SRV/TXT lookups, not zone-file parsing | **Resolved: pinned 2.9.2.** pymongo 4.19 requires `>=2.7,<3`; full suite 1247 passed, 39/39 real-MongoDB tests passed |
| mcp | 2.1.1 | GHSA-84m7-p3x7-pcfv (CVE-2026-59951) | Transitive via `strands-agents` | Streamable HTTP **server** session state unbounded | 2.2.0 | No — NovaFlow serves no MCP endpoint | Fix requires Strands upgrade — §3 |
| mcp | 2.1.1 | GHSA-5h93-6whr-6q8j (CVE-2026-116685) | Transitive | HTTP **client** transports follow cross-origin redirects, leaking custom headers | 2.2.0 | No — no MCP client is constructed | same |
| mcp | 2.1.1 | GHSA-w4fh-qvv9-3v23 (CVE-2026-116684) | Transitive | Server bearer auth does not check token audience | 2.2.0 | No | same |
| mcp | 2.1.1 | GHSA-rwrf-2pqf-9j8j (CVE-2026-116686) | Transitive | Client fetches remote `$ref` in tool output schemas (SSRF / stall) | 2.2.0 | No — becomes reachable the moment an agent uses MCP tools | same |
| mcp | 2.1.1 | GHSA-qx49-fqc8-xw99 (CVE-2026-115563) | Transitive | OAuth client credentials can be redirected by a malicious server | 2.2.0 | No | same |
| python-jose | 3.5.0 | PYSEC-2026-4298 (CVE-2026-85394, GHSA-3qf3-8w2g-rqmx) | **Direct** | HMAC key init accepts DER public keys → HS256 forgery **when algorithms are not restricted** | none | No — `auth._decode` passes `algorithms=[settings.jwt_algorithm]`, and `config` allows only HS256/384/512 with a symmetric secret | Accepted temporarily; migration proposed — §4 |
| ecdsa | 0.19.2 | PYSEC-2026-1325 (CVE-2024-23342, GHSA-wj6h-64fc-37mp) | Transitive via python-jose | Minerva timing side channel in ECDSA **signing** (P-256) | none planned upstream | No — NovaFlow signs only with HMAC | Removed automatically by the PyJWT migration — §4 |

**After the dnspython pin: 7 advisories in 3 packages remain.**

### Result after the approved Phase 1 changes

`pip-audit -r backend/requirements.lock --disable-pip` (and the same against
`requirements-dev.lock`), 2026-12-13:

```
Found 2 known vulnerabilities in 2 packages
Name        Version ID              Fix Versions
ecdsa       0.19.2  PYSEC-2026-1325
python-jose 3.5.0   PYSEC-2026-4298
```

| Finding | Outcome |
| :-- | :-- |
| dnspython GHSA-vvf4-9x63-8xvv | **Resolved** — 2.9.2 |
| mcp ×5 | **Resolved** — `strands-agents` 1.69.0 admits `mcp` 2.3.0 |
| python-jose PYSEC-2026-4298 | Accepted until Phase 2, then **removed** with python-jose (§4) |
| ecdsa PYSEC-2026-1325 | Accepted until Phase 2, then **removed** with python-jose (§4) |

## 3. mcp / Strands Agents

- `strands-agents==1.61.1` declares `mcp>=1.23.0,<2.2`, so **no fixed `mcp`
  can be installed alongside it.** Pinning `mcp` directly would break the
  resolver.
- `strands-agents==1.69.0` (latest) declares `mcp>=1.23.0,<2.4`. In an
  isolated venv with 1.69.0 (resolving `mcp` 2.3.0): **1247 passed** including
  the 39 real-MongoDB tests, and **pip-audit reports only the two python-jose /
  ecdsa findings** — all five `mcp` advisories cleared.
- Caveat: the only Strands consumer, `orchestrator.py`, is broken in both
  versions (`Agent.run` does not exist), and no test exercises it, so the green
  suite proves only that nothing *else* regressed.
- **Done (owner-approved):** `strands-agents==1.69.0`. The lock resolves
  `mcp` 2.3.0 on every platform and Python version. The orchestrator was
  deleted with the browser-automation scope (ADR 0005), so nothing imports
  Strands until Phase 6; the dependency is kept by owner decision.

## 4. python-jose → PyJWT (**done in upgrade Phase 2, 2026-12-14**)

Outcome: `requirements.txt` declares `PyJWT==2.15.1` (MIT, Python ≥3.9, no
`crypto` extra needed for HMAC; already in the tree through `mcp`, so no new
package). Both locks regenerated: the only change is the removal of
`python-jose`, `ecdsa`, `rsa` and `pyasn1`. `pip-audit` on both locks:

```
No known vulnerabilities found
```

PyJWT signs only **media tokens** now (browser sessions are opaque server-side
records, ADR 0007), so no previously issued token had to stay valid.
`test_dependencies.test_python_jose_and_its_crypto_tree_are_gone` keeps the
four packages and any `import jose` out. The original proposal follows.

- Footprint: one import and one `except JWTError` in `auth.py`; two test files
  import `jose.jwt` to mint tokens.
- Tokens are standard HS256 compact JWS with string `sub`, numeric `iat`/`exp`
  and custom `role`/`scope`/`vid` claims; PyJWT verifies the same tokens, so
  **sessions issued before the switch stay valid** (to be proven by a test that
  decodes a python-jose-minted token with PyJWT before the swap).
- Removes `python-jose`, `ecdsa`, `rsa`, `pyasn1` from the runtime tree.
- Behavioural differences to pin with tests: PyJWT requires `sub` to be a
  string (it is), raises `ExpiredSignatureError` / `InvalidTokenError` subtypes
  (both map to 401), and validates `iat` if present.
- **Approved for upgrade Phase 2** (owner, 2026-12-13), which owns
  authentication. Not implemented in Phase 1. Until then the two findings are
  a documented, time-boxed risk acceptance (§2).

## 5. Other findings

- **One CI warning** (both backend jobs, Phase 0 runs): `DeprecationWarning:
  The opentelemetry._logs module is deprecated since version 1.46.0`, raised
  from **FastAPI's own** `fastapi/telemetry/_api.py`. Cause: `opentelemetry-api`
  is an unpinned transitive dependency; CI resolved 1.46.1, this host has
  1.45.1, so the warning appears only on CI (reproduced locally in a fresh
  venv). Not our code and harmless today; it will become an import error only
  if OpenTelemetry removes the module before FastAPI stops importing it. Not
  suppressed. With the lock (ADR 0004) every environment now has 1.46.1, so
  the warning is deterministic instead of CI-only. **FastAPI 0.168.0 no longer
  imports the deprecated module** (checked in the published wheel); upgrading
  FastAPI 0.146.0 → 0.168.0 would remove it. **Owner decision (2026-12-13):
  do not upgrade FastAPI solely to silence this warning; keep it visible (no
  `filterwarnings` entry); schedule framework modernisation for Phase 11**,
  earlier only if a security or compatibility requirement demands it.
- **JavaScript (frontend, upgrade Phase 1):** `npm audit` and
  `npm audit --omit=dev` both report **0 vulnerabilities** (2026-12-14) for
  6 runtime and 18 development dependencies, all pinned exactly and locked in
  `frontend/package-lock.json`. The shipped-tree audit is a **blocking** CI
  gate (`security.yml` → `javascript-dependencies`); the full-tree audit is
  reported without blocking. TypeScript is held at 6.0.3 because
  `eslint-config-next` does not yet accept 7.x (ADR 0002).

## 6. Historical credential exposure (not resolved by any scan)

- `backend/auth.py` at commits `7e1649c` and `e50ed57` contains a hardcoded
  40-character JWT signing key. The repository is **public by owner decision**
  and history is never rewritten, so that value is **permanently public**.
- Verified 2026-12-13 (value not printed): the historical value is in
  `config.KNOWN_INSECURE_SECRETS`, and `config._validate_secret` raises
  `ConfigurationError` for it in **both** development and production; the 10
  blocklist tests pass.
- gitleaks reports no leaks over all 20 commits. That does **not** make the
  old value safe — gitleaks does not flag it, and a clean scan says nothing
  about environments that were configured with it.
- **Owner actions still required:**
  1. Rotate `JWT_SECRET_KEY` in any environment that ever used that literal.
  2. Revoke the previously exposed 21st.dev API key, if not already done.

### Open advisories (2026-12-24)

| Package | Advisory | Reachable here? | Action |
| :-- | :-- | :-- | :-- |
| pillow 13.0.0 (via the OCR and image engines) | CVE-2026-137940: `ImageMath` divide or modulo by -1 can crash the process | No. Neither NovaFlow nor any installed package outside Pillow imports `ImageMath` | Upgrade when a fixed release exists; 13.0.0 is the newest |

`npm audit --omit=dev`: 0 vulnerabilities.

## 7. Updating a dependency

Sources are `backend/requirements.txt` (runtime) and
`backend/requirements-dev.txt` (test tooling). The locks are generated;
never edit them by hand. Requires uv (`uv --version`; installed on the
development host). Run from `backend/`:

```powershell
# 1. Edit the pin in requirements.txt or requirements-dev.txt.
# 2. Regenerate BOTH locks, dev first (the runtime lock is constrained by it):
uv pip compile requirements.txt requirements-dev.txt --universal --python-version 3.11 --generate-hashes -o requirements-dev.lock
uv pip compile requirements.txt --constraint requirements-dev.lock --universal --python-version 3.11 --generate-hashes -o requirements.lock
# 3. Sync your venv to exactly the lock (removes anything not in it):
uv pip sync -p ..\.venv\Scripts\python.exe requirements-dev.lock
#    (or, without uv: ..\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.lock)
# 4. Verify:
..\.venv\Scripts\python.exe -m pytest tests -q
uvx pip-audit==2.9.0 -r requirements.lock --disable-pip
```

`--python-version 3.11` is the **lowest** supported version; with
`--universal` the result is valid for every later version too (3.14 is
verified in CI). To refresh *transitive* versions without changing a direct
pin, add `--upgrade` (or `--upgrade-package <name>`) to both compile commands.

`test_dependencies.test_lock_files_match_the_declared_pins` fails if step 2 is
skipped. Commit the `.txt` change and both locks together.
