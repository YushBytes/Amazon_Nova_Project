# ADR 0010 — Versioned brand policies, pinned per analysis

- Status: **Accepted** (agent, under the owner's delegated authority of
  2026-12-19), upgrade Phase 4.
- Builds on ADR 0009 (attempt-scoped results) and ADR 0006 (MongoDB is the
  system of record).

## Context

Every analysis checked frames against one fixed prompt with four categories
(`prompts.PROMPT_VERSION = baseline-v1`). Phase 4 must let an owner define
their own rules without breaking existing results, never rewrite a past
result, and never let an unsupported or incomplete check read as compliance.

## Decision

1. **Storage.** `policies` (one mutable draft per policy, optimistic
   `revision`, `latest_version`) and `policy_versions` (one immutable document
   per published version, unique on `(policy_id, version)`) in MongoDB.
   `backend/policy_repo.py` is the only reader and writer. Nothing updates or
   deletes a version: results cite them.
2. **Publishing** is a conditional update on the policy (owner, active, exact
   revision, exact `latest_version`) that claims version n+1, then an insert of
   the draft read at that revision. Concurrent publishers: exactly one wins
   (tested on real MongoDB). A crash between the two writes leaves a skipped
   number, nothing else.
3. **Rules are typed data, not instructions** (`backend/brand_policy.py`).
   Four kinds, each with a stated decider:
   - `prohibited_visual` - model judgment per sampled frame; a finding cites
     the rule id;
   - `required_visual` - model judgment, aggregated across sampled frames;
   - `media` - measured deterministically from FFprobe (max duration, min
     height, orientation, audio required/forbidden);
   - `audio_content` - stored but **not checked** (no audio analysis until
     Phase 7), always reported as "not checked", never as passed.
   No executable rules, no prompt overrides, unknown fields refused. Text is
   one line, bounded, free of control characters and of `` ` < > { } ``.
   At most 30 rules; compiled instructions at most 14,000 characters.
4. **Compilation.** A fixed template (`TEMPLATE_VERSION = policy-template-v1`)
   embeds the model-judged rules as a JSON data block. The template keeps the
   untrusted-frame rule and fixes the output schema; rule text cannot change
   either. The parser accepts a finding's `rule_id` only if it names a
   prohibited rule of the pinned version, and `required_observed` only for its
   required rules; anything else becomes an unattributed finding ("Not linked
   to a rule"), never a guessed rule.
5. **Pinning.** A project pins `{policy_id, version}`. `pipeline.submit`
   copies the pin onto the job (`policy_pin`) at queue time; the worker loads
   that immutable version. Re-pinning or publishing later never changes a
   queued, running or finished analysis. If the pinned version cannot be
   loaded the job fails (`failed_stage = policy`); it never falls back to the
   baseline silently.
6. **Identity.** `policy_version = "<policy_id>@v<n>#<sha256[:16]>"` and the
   template version are recorded on every frame row, the job and the published
   result, and are part of the reuse fingerprint, so a frame analysed under
   one policy is never reused for another.
7. **Outcomes.** The published result carries the rule list and one outcome
   per rule (`findings`, `no_findings`, `observed`, `not_observed`, `passed`,
   `failed`, `not_checked`). None of them means "compliant": "no findings"
   names the sampled frames only.
8. **Baseline compatibility.** Projects without a pin, and every result
   before Phase 4, keep `baseline-v1` / `baseline-policy-v1` exactly; their
   fingerprints are unchanged, so existing reuse still matches.
9. **Lifecycle.** Archive/restore; a policy pinned by any project cannot be
   archived (409 `policy_in_use`); archived policies cannot be newly assigned.
   There is no delete.

## Consequences

- Input tokens grow with the policy: measured compiled sizes 2.2k characters
  (1 short rule) to 11.4k (18 rules with full descriptions), against the
  1.7k-character baseline; the 14k cap bounds it near 3.5k tokens, about
  $0.0028 more per frame at the verified on-demand price ($0.0008 per 1K input
  tokens, us-east-1). Recorded in `docs/architecture/PERFORMANCE.md`.
- Assignment is `POST /projects/{id}/policy`, not PUT, so CORS keeps its
  method allowlist (GET, POST, PATCH, DELETE).
- Required-rule and prohibited-rule judgments come from the model and are
  unverified against real Nova output until the cloud smoke test is authorized.
- Known race (accepted): archiving checks `projects_using` before the archive
  write, so an assignment landing in between can pin an archived policy. Harmless:
  the pinned version is immutable and analyses still run against it.
