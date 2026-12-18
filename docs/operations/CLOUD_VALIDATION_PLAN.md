# Cloud validation plan - Phase 3 smoke test (NOT EXECUTED)

**Status: proposed, awaiting explicit owner authorization.** Nothing in this
document has been run. No AWS resource exists for NovaFlow, and no Bedrock
request has ever been made by this code.

Goal: prove the real path once, end to end, at a hard-capped cost:
browser upload -> S3 -> finalize -> worker -> FFmpeg -> Bedrock Nova (Converse)
-> validated findings -> MongoDB -> frontend.

## 1. Region and model (verified from AWS documentation)

| Item | Value | Evidence |
| :-- | :-- | :-- |
| Region | `us-east-1` | Nova Pro model card: in-region on-demand "Yes" for us-east-1 |
| Model | `amazon.nova-pro-v1:0` | same model card; geo profile `us.amazon.nova-pro-v1:0` is the fallback |
| API | bedrock-runtime `Converse` | request/response shapes checked against botocore 1.43.127 |
| IAM action | `bedrock:InvokeModel` | Converse API reference: "requires permission for the bedrock:InvokeModel action" |
| Image limits | jpeg/png/gif/webp; 25 MB payload; 8000x8000 max | Nova user guide, image understanding |

Sources: docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-pro.md,
docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_Converse.html,
docs.aws.amazon.com/nova/latest/userguide/modalities-image.html. Model access
must be enabled for the account in the Bedrock console (owner check).

## 2. Resources

Smallest option (recommended): **one new private bucket**, created by the owner,
e.g. `novaflow-smoke-<random>` in us-east-1, with: Block Public Access (all four),
Object Ownership = BucketOwnerEnforced, default SSE-S3, versioning on, and a CORS
rule allowing `POST` from `http://localhost:3000` only. No DynamoDB table is
needed (ADR 0009). `infra/cloudformation/storage.yaml` would also work but
creates more than the test needs.

MongoDB: the local disposable `mongo:7` container. Frontend, API and worker run
locally.

## 3. Exact AWS operations

Owner setup (console or CLI, owner's own credentials):
`s3:CreateBucket`, `s3:PutPublicAccessBlock`, `s3:PutBucketOwnershipControls`,
`s3:PutBucketEncryption`, `s3:PutBucketVersioning`, `s3:PutBucketCors`;
create a temporary IAM role/user with the policy below; optionally an AWS Budget
alert.

Application at runtime (the only calls the code makes):

| Call | Where | Count for the test |
| :-- | :-- | :-- |
| presigned POST signing (no AWS call) | upload start | 1 |
| `PutObject` to `incoming/` (by the browser, via the grant) | upload | 1 |
| `HeadObject` x2, `CopyObject` x1, `DeleteObject` x1 | finalize | 4 |
| `GetObject` (IfMatch) | worker fetch | 1 |
| `PutObject` `frames/` | worker | <= 10 |
| `bedrock-runtime:Converse` | worker | **<= 10** |
| `GetObject` `frames/` | evidence images, playback range reads | a few |

## 4. Least-privilege policy for the test principal

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {"Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject"],
     "Resource": ["arn:aws:s3:::BUCKET/incoming/*", "arn:aws:s3:::BUCKET/sources/*",
                  "arn:aws:s3:::BUCKET/frames/*"]},
    {"Effect": "Allow", "Action": "s3:DeleteObject",
     "Resource": ["arn:aws:s3:::BUCKET/incoming/*", "arn:aws:s3:::BUCKET/frames/*"]},
    {"Effect": "Allow", "Action": "bedrock:InvokeModel",
     "Resource": "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-pro-v1:0"}
  ]
}
```

(`GetObject` also authorizes `HeadObject` and serves as the copy source.)

## 5. Test asset and hard caps

- Asset: a 10-second 640x360 clip generated locally with FFmpeg (`testsrc` plus
  a red box and the burned-in text "COMPETITOR"), about 50 KB. Synthetic, no
  personal data, nothing committed.
- Environment caps for the run: `MAX_VIDEO_DURATION_SECONDS=10`,
  `MAX_FRAMES_PER_VIDEO=10`, `FRAME_SAMPLE_FPS=1`, `BEDROCK_MAX_ATTEMPTS=1`,
  `ANALYSIS_FRAME_CONCURRENCY=1`, `MAX_ACTIVE_JOBS_PER_ACCOUNT=1`,
  `BEDROCK_MAX_OUTPUT_TOKENS=1000`. SDK retries are already off for Bedrock.
- **Maximum inference requests: 10** (10 frames x 1 attempt; no job retry is
  performed during the test).

## 6. Estimated cost and the calculation basis

Pricing **verified 2026-12-19 from the AWS Price List Bulk API**
(`pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonBedrock/current/us-east-1/index.json`,
publication date 2026-12-11), on-demand standard tier, us-east-1:
`USE1-NovaPro-input-tokens` **$0.0008 per 1K** and `USE1-NovaPro-output-tokens`
**$0.0032 per 1K**. (Batch and flex are half; priority is $0.0014 / $0.0056;
latency-optimized $0.001 / $0.004 - none is used.) The estimate keeps the
higher figures an older AWS post cited ($0.00092 / $0.00368) as a margin.

Per request, worst case: image <= 2,600 tokens (Nova's own table tops out near
2,600 for large images) + system prompt and instruction ~600 = **3,200 input
tokens**; output <= **1,000 tokens** (`maxTokens`).
`3.2 x $0.00092 + 1.0 x $0.00368 = $0.0066` per request.
**10 requests <= $0.07.** S3 requests and storage for a ~1 MB test: < $0.01.

**Proposed spending ceiling: $1.00** (about 14x the worst case), backed by an
AWS Budget alert the owner sets. The code-level cap (10 requests) is the real
bound; the ceiling only covers pricing being wrong by more than a factor of ten.

## 7. Procedure

1. Owner confirms model access and pricing on the Bedrock console/pricing page.
2. Owner creates the bucket and the temporary principal (sections 2 and 4);
   credentials go into the local AWS profile only - **never into the repository,
   `.env` files that are committed, chat or logs**.
3. Start MongoDB; start the API and worker with `ANALYSIS_PROVIDER=bedrock`,
   `S3_BUCKET_NAME=<bucket>`, `AWS_PROFILE=<profile>`, the caps of section 5, no
   `S3_ENDPOINT_URL`. Build the frontend with
   `NEXT_PUBLIC_UPLOAD_ORIGIN=https://<bucket>.s3.us-east-1.amazonaws.com`
   (the exact origin the presigned POST returns).
4. Sign up, create a project, upload the clip with "Upload and analyze".
5. Record: job states, `published.model_id`, per-frame `stop_reason` and
   `usage`, total input/output tokens, findings and their boxes, screenshots,
   and the real latency per frame. Confirm the cost estimate against usage.
6. Stop.

## 8. Cleanup and rollback

- Delete every object and version in the bucket, then the bucket (or keep it
  only with the owner's explicit decision).
- Delete the temporary principal's access keys and the principal.
- Drop the local test database. Nothing else was created.

## 9. What a pass proves, and what it does not

Proves: the Converse request is accepted by the real model, responses parse,
usage is reported, the presigned POST/finalize path works on real S3, and the UI
renders real Nova output. Does **not** prove detection accuracy (unmeasured;
Phase 9 evaluation), throughput, or production readiness.
