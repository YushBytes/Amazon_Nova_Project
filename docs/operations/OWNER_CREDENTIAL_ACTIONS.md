# Owner-only credential actions

These need your accounts. The agent cannot do them or confirm them, so their
status stays **not confirmed** until you report back.

**Owner's answers, 2026-12-26:** item 1 is done. Item 2 was declined: the
21st.dev key stays active. **Checked the same day** without showing any key: the
local signing key was replaced on 2026-12-26, the running app uses it, it is not a
blocked value and it has never been in Git. Other computers cannot be checked
from here. The steps stay here in case that changes.

## 1. Rotate `JWT_SECRET_KEY` anywhere the historical value was used

- **Why:** an old `JWT_SECRET_KEY` value is permanently public in Git
  history (`backend/auth.py` at `7e1649c` and `e50ed57`).
- **Already in place in code:** that value is refused in every environment
  (verified 2026-12-22: all 12 blocklisted values, development and
  production). Sessions are not signed with it, and a media token can
  never be minted with it.
- **What remains:** any environment that *ever* had that value configured
  must get a new one, so that a copy of an old `.env` or secret store cannot
  be reused elsewhere.

- **Checked on this machine (2026-12-23):** the historical value is not set in the
  process, user or system environment, in any of 29 Docker containers or 42
  images, in 488 project files, or in home dotfiles. It appears only in the
  intended blocklist, its test, historical audit documents and a git-ignored
  pytest cache. No hosting environment for the backend has ever existed. So the
  only places left to check are ones only you know: other computers, an old
  hosting account, another repository's CI, a password manager.

Steps:

1. List every place `JWT_SECRET_KEY` was ever set: old `.env` files, CI or
   hosting secret stores, password managers. This repository's CI sets
   none.
2. In each one, generate a fresh value and store it in that place's secret
   store. Never put it in a file in the repository.
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(64))"
   ```
3. Before restarting, verify the new configuration **in that environment**.
   The command prints setting names and length checks, never the key:
   ```bash
   NOVAFLOW_ENV=production python scripts/preflight.py
   # expect: "... settings checked, 0 refused" and exit code 0
   ```
   The historical value and the other 11 blocklisted values are refused
   with "known-insecure" (`backend/tests/test_preflight.py`). Production
   also requires `S3_BUCKET_NAME`, `PROJECT_STORE_CUTOVER` and
   `FRAME_STORE_CUTOVER`; the preflight lists whatever is missing.
4. Restart the API and worker there. Outstanding playback links stop
   working; signed-in sessions are unaffected.
5. **The local Compose stack is already done.** `scripts/init_local_env.py`
   generated a fresh 64-character `NOVAFLOW_JWT_SECRET_KEY` (verified
   present; never printed). To rotate it, delete that one line from `.env`,
   rerun the script, then run `docker compose up -d`.

## 2. Revoke the exposed 21st.dev API key

- **Why:** an API key for 21st.dev was exposed earlier in the project's
  history (see `docs/security/AUTHENTICATION.md` §7).
- **Where it is not:** the key is **not** in this repository's history.
  Searched 2026-12-22: no 21st.dev key material in any commit's diff, and
  the full-history gitleaks job passes (Security run 51080796336). GitHub
  secret scanning (enabled, with push protection) reports 0 alerts. The
  exposure happened outside Git, so **revocation is the only remedy**:
  rewriting history would not help.
- **The app does not need it:** NovaFlow neither uses nor stores a 21st.dev
  key. Design research uses the claude.ai "21st" OAuth connector, which
  needs no key.

Steps:

0. Already checked on this machine (2026-12-23): no 21st.dev API key is
   configured (`~/.claude.json` mentions only the OAuth plugin, no key field;
   no environment variable).
1. Sign in at <https://21st.dev>, open your account or API keys settings,
   and **revoke or delete every existing API key**. If you cannot tell
   which one leaked, revoke them all.
2. If any tool on your machine was configured with a key, remove it from
   that configuration rather than replacing it.
3. Verify: the 21st.dev settings page lists no active API key. The agent's
   21st tools keep working, because they use OAuth, not a key.
4. Note the date in `docs/security/AUTHENTICATION.md` §7 ("Revocation
   confirmed by the owner on …").

## 3. Repository secret posture (verified 2026-12-22, read-only)

| Check | Result |
| :-- | :-- |
| GitHub Actions secrets and variables | none set (`gh secret list`, `gh variable list`) |
| GitHub secret scanning | enabled, push protection enabled, **0 alerts** |
| Full-history gitleaks (Security workflow) | pass |
| `.env` | git-ignored, never committed |

## 4. Local secrets (no action needed; for reference)

| Variable | Used for | Rotation |
| :-- | :-- | :-- |
| `NOVAFLOW_JWT_SECRET_KEY` | media tokens | Any time (step 1.5) |
| `NOVAFLOW_S3_ACCESS_KEY`, `NOVAFLOW_S3_SECRET_KEY` | SeaweedFS | Delete both lines, rerun the script, then `docker compose up -d` |
| `NOVAFLOW_S3_SSE_KEY` | encryption at rest | **Do not rotate.** Stored media would become unreadable. Back it up with `.env` |

## 5. When you are done

Tell the agent which of 1 and 2 you completed. Only then do the records
(AUTHENTICATION.md §7, COMPLETION_MATRIX §4, RELEASE_AUDIT) change from
"not confirmed" to "confirmed by the owner". Both were answered on
2026-12-26, so neither blocks a demo or a deployment any more.
