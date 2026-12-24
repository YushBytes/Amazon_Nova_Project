# Running the parts by hand (development)

For everyday use, run the Docker stack in the [README](../../README.md). This page is for
developing one part at a time. The pipeline runs with no AWS account: MongoDB in Docker, an S3
stand-in (Moto, from the dev lock), the real FFmpeg, and the **test provider**
in place of Amazon Nova (labelled on every screen that shows its findings).

```powershell
# 0. Once: the backend venv from the hashed lock, FFmpeg on PATH
#    (winget install Gyan.FFmpeg), Docker Desktop running.
uv pip sync -p .venv\Scripts\python.exe backend\requirements-dev.lock

# 1. MongoDB and the S3 stand-in (second terminal for Moto)
docker run -d --rm --name novaflow-mongo -p 27017:27017 mongo:7
.\.venv\Scripts\moto_server.exe -H 127.0.0.1 -p 5000
.\.venv\Scripts\python.exe -c "import boto3; boto3.client('s3', endpoint_url='http://127.0.0.1:5000', region_name='us-east-1', aws_access_key_id='test', aws_secret_access_key='test').create_bucket(Bucket='novaflow-local')"

# 2. Shared settings, then the API (terminal 3) and the worker (terminal 4).
#    Run this block in EACH of those two terminals.
$env:MONGODB_URL = "mongodb://localhost:27017"
$env:MONGODB_DB_NAME = "novaflow_local"
$env:S3_ENDPOINT_URL = "http://127.0.0.1:5000"
$env:S3_BUCKET_NAME = "novaflow-local"
$env:AWS_ACCESS_KEY_ID = "test"; $env:AWS_SECRET_ACCESS_KEY = "test"; $env:AWS_REGION = "us-east-1"
$env:ANALYSIS_PROVIDER = "fixture"; $env:ANALYSIS_FIXTURE_SCENARIO = "by_filename"
$env:ANALYSIS_FIXTURE_DELAY_MS = "600"     # slow enough to watch the stages
$env:JOB_EXECUTION_MODE = "worker"
$env:JWT_SECRET_KEY = "local-walkthrough-only-key-change-me-0123456789abcdef"
cd backend
..\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8000   # terminal 3
..\.venv\Scripts\python.exe worker.py                                         # terminal 4

# 3. The frontend (terminal 5), production build as tested
cd frontend
npm ci
$env:NEXT_PUBLIC_API_URL = "http://localhost:8000"
$env:NEXT_PUBLIC_UPLOAD_ORIGIN = "http://127.0.0.1:5000"
npm run build; npm run start
```

Open **http://localhost:3000**, create an account and a project, open it and
choose **Upload video**. Pick a short MP4 (under 60 s) and choose **Upload and
analyze**: you see real upload progress, then the video page moves through
*Queued*, *Validating and extracting frames* and *Analysing frames* (with frame
counts) to *Analysed*. Select a finding to jump the player to it and see the
analysed frame and its region. Name a file with `[fail-once]` to see a failure
and recover it with **Retry**, or `[clean]` for a no-findings result. Stop
everything with Ctrl+C and `docker stop novaflow-mongo`. The JWT key above is
for this walkthrough only.

| Symptom | Cause and fix |
| :-- | :-- |
| "Your session could not be checked" | The API on :8000 is not running, or `NEXT_PUBLIC_API_URL` was wrong at build time (it is compiled in; rebuild after changing it) |
| "Sign-in is temporarily unavailable" (503) | MongoDB is not reachable at `MONGODB_URL`; `http://localhost:8000/health/ready` names the failing check |
| Signed in, but every page returns to sign-in | The cookie is not sent: use `localhost` for both servers, never `127.0.0.1` for one of them |
| 403 `origin_rejected` | The page's origin is not in `CORS_ALLOWED_ORIGINS` (default `http://localhost:3000`) |
| 403 `csrf_failed` | A POST/PATCH arrived without `X-CSRF-Token`; reload the page to re-read it |
| "Projects are temporarily unavailable" | The projects collection could not be read; check MongoDB and the API log |
| "Uploads are not configured for this site" | `NEXT_PUBLIC_UPLOAD_ORIGIN` was not set at build time; rebuild with it |
| Video stays *Queued* | No worker is running, or it uses a different `MONGODB_DB_NAME`; `/health/worker` shows `live_workers` |
| "The upload did not finish" | Storage (Moto) unreachable at `S3_ENDPOINT_URL`, or the bucket was not created |

`JOB_EXECUTION_MODE=inline` (the development default) lets the API run jobs
itself, so no worker is needed; killing the API then strands the running job
until a recovery sweep. `worker` (the production default) needs at least one
`python worker.py`. `python worker.py --once` drains the queue and exits;
`--status` prints its depth.
