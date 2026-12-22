# Owner-only credential actions

These need your accounts. The agent cannot do them or confirm them, so their
status stays **not confirmed** until you report back.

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

Steps:

1. List every place `JWT_SECRET_KEY` was ever set: old `.env` files, CI or
   hosting secret stores, password managers. This repository's CI sets
   none.
2. In each one, generate a fresh value and store it in that place's secret
   store. Never put it in a file in the repository.
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(64))"
   ```
3. Restart the API and worker there. Outstanding playback links stop
   working; signed-in sessions are unaffected.
4. **The local Compose stack is already done.** `scripts/init_local_env.py`
   generated a fresh 64-character `NOVAFLOW_JWT_SECRET_KEY` (verified
   present; never printed). To rotate it, delete that one line from `.env`,
   rerun the script, then run `docker compose up -d`.

## 2. Revoke the exposed 21st.dev API key

- **Why:** an API key for 21st.dev was exposed earlier in the project's
  history (see `docs/security/AUTHENTICATION.md` §7).
- **The app does not need it:** NovaFlow neither uses nor stores a 21st.dev
  key. Design research uses the claude.ai "21st" OAuth connector, which
  needs no key.

Steps:

1. Sign in at <https://21st.dev>, open your account or API keys settings,
   and **revoke or delete every existing API key**. If you cannot tell
   which one leaked, revoke them all.
2. If any tool on your machine was configured with a key, remove it from
   that configuration rather than replacing it.
3. Note the date in `docs/security/AUTHENTICATION.md` §7 ("Revocation
   confirmed by the owner on …").

## 3. Local secrets (no action needed; for reference)

| Variable | Used for | Rotation |
| :-- | :-- | :-- |
| `NOVAFLOW_JWT_SECRET_KEY` | media tokens | Any time (step 1.4) |
| `NOVAFLOW_S3_ACCESS_KEY`, `NOVAFLOW_S3_SECRET_KEY` | SeaweedFS | Delete both lines, rerun the script, then `docker compose up -d` |
| `NOVAFLOW_S3_SSE_KEY` | encryption at rest | **Do not rotate.** Stored media would become unreadable. Back it up with `.env` |

## 4. When you are done

Tell the agent which of 1 and 2 you completed. Only then do the records
(AUTHENTICATION.md §7, COMPLETION_MATRIX §4, RELEASE_AUDIT) change from
"not confirmed" to "confirmed by the owner". Production or public
deployment stays blocked until both are confirmed.
