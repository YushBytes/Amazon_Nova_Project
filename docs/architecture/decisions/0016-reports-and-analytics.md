# ADR 0016 — Immutable report snapshots and bounded analytics

- Status: **Accepted** (agent, under the owner's delegated authority of
  2026-12-19), upgrade Phase 10.

## Decision

1. **Snapshots.** `POST /projects/{id}/reports` builds, from persisted
   owner-scoped records only, an immutable `report-v1` document in MongoDB
   `reports`: per video the published attempt, provider (test provider
   flagged), model, prompt and policy versions, sampling coverage, findings by
   category and severity (from the published attempt's frame rows), policy
   outcomes, remediation states and verified corrections, usage and a cost
   that is either an operator-price estimate or `unknown`. Totals and
   breakdowns; limitations text stating it is not a legal certification.
   `content_sha256` over the body; a later snapshot never changes an earlier
   one. Bounded: 200 videos (flagged `truncated`), 100 reports per project.
2. **Analytics.** `GET /projects/{id}/analytics?start=&end=`: UTC calendar
   days (at most 366), analyses published per day, findings by category and
   severity, usage, and how many analyses reported no token counts. Zero
   analyses is shown as zero analyses, never as zero findings.
3. **Exports.** CSV (`/reports/{id}/export.csv`, `no-store`): every cell
   starting with `= + - @`, tab or CR is prefixed with an apostrophe;
   filenames are display data only; no media URLs or tokens appear. PDF is the
   browser's print of the report page: a PDF library would add a dependency
   and a second rendering of the same snapshot without adding information.
4. **Privacy.** Owner-only everywhere (404 otherwise); a legacy assignee sees
   no reports.

## Consequences

Aggregation runs in Python over bounded indexed queries (owner + project);
adequate for the 200-video bound, and the bound is stated. A MongoDB
aggregation pipeline is the path if that bound is raised.
