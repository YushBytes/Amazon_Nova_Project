# ADR 0009 — Frame results move to MongoDB, scoped by analysis attempt

- Status: **Accepted** (owner, upgrade Phase 3 Checkpoint A, decision M1), 2026-12-18.
- Supersedes the "per-frame results stay in DynamoDB" row of ADR 0006.

## Context

Per-frame analysis results lived in DynamoDB (`NovaFlowFrames`), keyed
`(video_id, frame_number)`. That key had no room for an analysis attempt, so:

- a re-run overwrote, row by row, the result a user was looking at;
- a failed or interrupted retry left the previous good result half-destroyed
  (Checkpoint A defect D-2);
- `/violations` mixed an old attempt's rows with a new attempt's pending rows.

Job state, ownership and the claim/lease that fences workers live in MongoDB.
Publishing a result atomically with its job state needs both in one store:
MongoDB has no transaction with DynamoDB. Volumes are small (at most
`MAX_FRAMES_PER_VIDEO`, 120 by default, rows of a few KB per video), and no
environment has ever written real frame data to DynamoDB, so moving costs code,
not a data migration.

## Decision

1. Frame results live in `novaflow.analysis_frames`, keyed
   `(video_id, attempt, frame_number)` (unique), with `owner` on every row and in
   every read. `backend/frame_store.py` is the **only** reader and writer.
2. A video's shown result is the attempt named by `videos.published_attempt`.
   That pointer moves only in the fenced `analyzing -> completed` transition,
   after every frame of the attempt is audited and persisted. Rows of any other
   attempt are never read as the result by findings, evidence frames,
   remediation or verification.
3. Superseded attempts are deleted (rows and frame images) only after a newer
   attempt is published. Unpublished attempts are kept until then so recovery can
   reuse their validated frames (see `pipeline.frame_fingerprint`).
4. The DynamoDB table, its CloudFormation resource and its IAM statement stay
   until an operator records `FRAME_STORE_CUTOVER` (`none` / `verified`), which
   production requires. `migrate_frames.py --verify` only counts legacy rows: it
   never converts them, because they carry no attempt or owner provenance.

## Consequences

- One store answers "what is the result, and whose is it" in one conditional
  write; a stale worker or a failed retry cannot change what a user sees.
- `analyzer.py` and `video_stitcher.py` (the DynamoDB readers/writers) are
  deleted; `test_dependencies` keeps them deleted and fails if any module other
  than the migration check names the frames table.
- The cloud smoke test needs S3 and Bedrock only - no DynamoDB.
- Retiring the DynamoDB definitions is a later operator step, after cutover.
