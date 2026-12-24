# ADR 0033: Invitations, recovery links, a text probe, and operations tools

Status: accepted, 2026-12-24

## Context

- A short claim could appear and disappear between two one-second samples. The
  held-out set's only miss was one shown for half a second.
- Sign-up was open to anyone who could reach the app, and email addresses are
  not verified. Someone who forgot a password had no way back.
- Backup was a page of commands, media restore had never been checked, and
  nothing reported whether the stack was healthy.

## Decisions

1. **Read text between samples** (`TEXT_PROBE_FPS`, default 4). When the
   pinned policy lists exact wording, the worker also reads text four times a
   second. A moment where listed wording is read, and the neighbouring sample
   does not show it, becomes one more analysed frame (`sample_reason: "text"`).
   Bounded: 120 reads and 20 added frames per video; the result says whether
   the limit was reached. It finds *wording* only. A logo without readable
   text is still seen at one frame per second. More model frames per second
   was rejected: each costs several seconds.
2. **Invitations** (`SIGNUP_MODE`). Default `invite` in production, `open` in
   development. An invitation is bound to one address.
3. **Recovery links.** An operator issues them from the command line. There is
   no email service, so no page offers to send one.
4. **One token rule for both** (`backend/account_tokens.py`): 256 random bits;
   only the SHA-256 digest is stored; one use, spent atomically; short life
   (48 hours, 30 minutes); a new link replaces the last one. The link carries
   the token in its fragment, which browsers never send to a server. Every
   invalid recovery link gets the same answer. Recovery signs out every device.
5. **`scripts/backup.py` and `scripts/ops_check.py`**, standard library only.
   Backup pauses the writers so database and media agree. Restore fills only
   volumes that do not exist yet, so it cannot overwrite data.
6. **Compose limits**: rotating logs, memory ceilings, bounded restarts,
   dropped capabilities.

## Consequences

- An account cannot be recovered without the operator. That is stated on the
  sign-in page.
- Unrestricted public registration stays a separate gate: it needs verified
  email delivery and abuse controls. Do not set `SIGNUP_MODE=open` on a
  reachable host before those exist.
- The text probe costs processor time for text recognition, not model time.
  Measured cost: `docs/quality/CAPACITY.md`.
