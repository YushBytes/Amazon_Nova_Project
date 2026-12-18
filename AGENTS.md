# AGENTS.md — NovaFlow

Instructions for Codex (and any other coding agent that reads `AGENTS.md`).

**`CLAUDE.md` is the primary engineering instruction document for this
repository. Read it in full before changing anything and follow it.** This file
deliberately does not repeat it; it only points to the sources of truth and
restates the rules that must never be missed. If anything here appears to
conflict with `CLAUDE.md`, stop and ask the owner.

## Read before working

1. `CLAUDE.md` — project state, verified facts, security conventions, Git
   rules, phase workflow (§6, §11) and the decisions scheduled for later
   phases (§11.0.1).
1a. `PROMPTS.md` — the owner's master prompts, acceptance criteria and
   approval gates for every remaining upgrade phase (3-13). Read only the
   current phase's section; it authorizes planning, never spending, commits,
   pushes or deployment. `docs/PHASE_LEDGER.md` records verified phase status.
2. Architecture: `docs/architecture/SYSTEM_ARCHITECTURE.md`,
   `docs/architecture/API_CONTRACTS.md`, `docs/architecture/DATA_ARCHITECTURE.md`
   and `docs/architecture/AI_ARCHITECTURE.md`; for the video pipeline
   (upgrade Phase 3) `docs/architecture/VIDEO_PIPELINE.md` and
   `docs/architecture/VIDEO_UPLOADS.md`.
3. Decision records: `docs/architecture/decisions/` (ADRs). An accepted ADR is
   binding until the owner supersedes it.
4. Security: `docs/security/AUTHENTICATION.md` (sessions, CSRF, authorization
   matrix), `docs/security/THREAT_MODEL.md`,
   `docs/security/DEPENDENCY_SECURITY.md` (including the dependency update
   procedure in §7), `docs/security/FRONTEND_SECURITY.md` and
   `docs/SECURITY_OPERATIONS.md`.
5. Frontend: **`DESIGN.md`** (repository root) — the approved, authoritative
   visual specification for every UI change — then `frontend/README.md`
   (commands, structure and frontend rules), `docs/FRONTEND_MIGRATION.md`
   (contract and rules the frontend must meet), `docs/design/REFERENCE_RESEARCH.md`
   and `docs/design/ACCESSIBILITY_REVIEW.md`. Change `DESIGN.md` before changing
   a token, and never introduce a colour, size or duration outside it.

`CLAUDE.md` names Claude Code tools (skills, plugins, `/mcp`, `~/.claude/`).
Those are not Codex settings: use the equivalent Codex capability or skip the
step and say so. Never edit user-level agent configuration.

## Rules that always apply

- **Repository:** preserve the existing **public** GitHub repository
  (`YushBytes/Amazon_Nova_Project`) and its complete Git history. Never create
  another repository or change its settings.
- **Git:** obtain explicit owner approval **before every commit**, and a
  **separate** approval before any push. Never force-push, amend, rebase
  published work, `reset --hard`, or otherwise rewrite history. Stage files by
  explicit path only — never `git add .`, `git add -A` or `git commit -a`.
  Verify `git rev-parse --show-toplevel` prints this project root; the parent
  Desktop folder is a separate, unrelated repository that must never be used.
- **Secrets:** never print, log, commit or transmit a credential, token, key or
  `.env` file. Report a found secret by file and variable name only.
- **Other people's files:** never modify, delete or overwrite files unrelated
  to the task, including user-level configuration.
- **Honesty:** never fabricate functionality, AI output, data, metrics or test
  results. Unimplemented features stay visibly unimplemented. Quote real
  command output; a skipped test is not a passed test.
- **Cost and infrastructure:** never provision AWS resources, deploy, or make
  paid API calls (Bedrock, metered design or generation services) without the
  owner's explicit approval. Tests must not reach real AWS.
- **Phases:** work only on the current upgrade phase (recorded in `CLAUDE.md`
  §11 and the owner's latest instruction). Do not start a future phase or pull
  scheduled work forward without authorisation; stop at every review
  checkpoint.

## Verifying work

Backend commands, the dependency lock workflow and the test baseline are in
`CLAUDE.md` §3. Run the relevant tests, then report exact results.
