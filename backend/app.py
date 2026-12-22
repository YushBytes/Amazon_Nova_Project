import logging
import os
import shutil
import tempfile
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv
from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from starlette.datastructures import Headers, MutableHeaders
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
import uvicorn

# Import routers
import aws_clients
import config
import aws_resources
import db_init
import ownership
import pipeline
import source_store
import video_repo
import sessions
from api_errors import ApiError
from auth import (
    SAFE_METHODS,
    create_media_token,
    decode_media_token,
    get_current_user,
    router as auth_router,
)
from config import ALLOWED_UPLOAD_CONTENT_TYPES, ALLOWED_UPLOAD_CONTENT_TYPE_PREFIXES
from config import get_settings
from logging_setup import install_log_redaction
from observability import RequestIdMiddleware, configure_logging
from job_state import JobState, coerce
from pipeline import AlreadyRunning, PipelineError, RetryLimitReached
from projects import router as projects_router
from rate_limit import RateLimitMiddleware, build_credential_rules
from remediation_routes import router as remediation_router
from video_routes import router as video_router
from policy_routes import router as policy_router
from document_routes import router as document_router
from agent_routes import router as agent_router
from evaluation_routes import router as evaluation_router
from report_routes import router as report_router
from source_store import SourceMissing, SourceStoreError
from video_repo import OwnershipUnknown

load_dotenv()

logger = logging.getLogger(__name__)

# Fails fast in production when required security configuration is missing,
# malformed, or a known-insecure placeholder.
settings = get_settings()

# Media playback URLs carry a short-lived token in the query string, so strip
# those values from this process's log records before anything is emitted.
# External proxy and CDN logs are a separate, deployment-level concern.
install_log_redaction()
configure_logging()

def _recovery_on_startup() -> bool:
    """Whether to sweep for abandoned jobs when the process starts.

    On by default. An operator running several instances behind a load
    balancer may want exactly one of them doing this, and a test process does
    not want it at all, so it is a switch rather than unconditional.
    """
    raw = (os.getenv("RECOVER_JOBS_ON_STARTUP") or "").strip().lower()
    if raw in {"0", "false", "no", "off"}:
        return False
    return True


def _dispatch_recovered_job(video_id: str) -> None:
    """Run a recovered job on a worker thread.

    `BackgroundTasks` is request-scoped and there is no request here, so the
    thread is started directly. The job is already durably queued, so losing
    this thread costs a wait for the next sweep, not the job.
    """
    import threading

    threading.Thread(
        target=pipeline.run_job,
        args=(video_id,),
        name=f"novaflow-recovery-{video_id}",
        daemon=True,
    ).start()


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Repeatable database initialization.

    Best effort: a missing or unreachable MongoDB must not prevent the process
    from starting. `initialize_database` never modifies account data, and it
    skips the unique username index (logging counts only) when duplicates
    would make it fail. Run it deliberately with strict=True to surface that
    as an error; see docs/SECURITY_OPERATIONS.md.
    """
    try:
        results = await db_init.initialize_database(strict=False)
        logger.info("Database initialization results: %s", results)
    except Exception:
        logger.warning(
            "Database initialization skipped; is MongoDB reachable?"
        )

    # Phase 4.1: reclaim jobs abandoned by a previous process.
    #
    # This runs ONCE, here, at startup. It is not a continuous sweep, and the
    # application does not pretend to have one: a job abandoned while this
    # process stays up waits for the next restart or for an operator to run
    # `python backend/recover_jobs.py`. See docs/PIPELINE_OPERATIONS.md for the
    # scheduler configuration that makes recovery continuous.
    #
    # Recovered jobs are requeued AND dispatched, because this process is also
    # the worker. Dispatch is best effort: the requeue is the durable part.
    if _recovery_on_startup():
        try:
            # Dispatch only in the development `inline` mode; in `worker`
            # mode the worker's poll claims requeued jobs.
            counts = await pipeline.recover_abandoned_jobs(
                dispatch=(
                    _dispatch_recovered_job
                    if settings.job_execution_mode == config.INLINE_MODE
                    else None
                )
            )
            if counts.get("scanned"):
                logger.info("Startup job recovery: %s", counts)
        except Exception:
            # Never prevent the application from serving because a sweep
            # failed; the jobs stay abandoned and visibly non-terminal.
            logger.exception("Startup job recovery failed")

    yield


app = FastAPI(
    title="NovaFlow API",
    lifespan=lifespan,
    # The interactive docs enumerate every route; keep them out of production
    # unless an operator opts in with EXPOSE_API_DOCS=true.
    docs_url="/docs" if settings.expose_docs else None,
    redoc_url="/redoc" if settings.expose_docs else None,
    openapi_url="/openapi.json" if settings.expose_docs else None,
)

class OriginGuard:
    """Refuse unsafe requests from untrusted origins; default to no-store.

    Every POST/PUT/PATCH/DELETE must carry an `Origin` header naming one of
    the exact CORS origins. A missing or `null` Origin is refused too (fail
    closed): browsers always send it on these methods, and a non-browser
    client can send it explicitly. Together with SameSite=Strict cookies and
    the session-bound CSRF token this stops cross-site requests, including
    login CSRF on /auth/login and /auth/signup, which have no session yet.

    Responses that set no Cache-Control get `no-store`: authenticated data and
    session responses must never be stored by a browser or a shared cache.
    """

    def __init__(self, app, allowed_origins):
        self.app = app
        self.allowed = frozenset(allowed_origins)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope["method"] not in SAFE_METHODS:
            origin = Headers(scope=scope).get("origin")
            if origin not in self.allowed:
                logger.warning("Refused an unsafe request from an untrusted origin")
                response = JSONResponse(
                    status_code=403,
                    content={"detail": "Request origin is not allowed", "code": "origin_rejected"},
                    headers={"Cache-Control": "no-store"},
                )
                await response(scope, receive, send)
                return

        async def send_with_cache_policy(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if "cache-control" not in headers:
                    headers["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, send_with_cache_policy)


# Innermost: runs after CORS and the rate limiter have seen the request.
app.add_middleware(OriginGuard, allowed_origins=settings.cors_origins)

# Throttle the credential endpoints. Added before CORS so the limit applies to
# the request regardless of origin, and implemented as ASGI middleware so a
# malformed body cannot slip past the counter (a route decorator runs only
# after validation). Counters are shared across processes in production
# (RATE_LIMIT_BACKEND=mongodb, shared_limits.py).
app.add_middleware(
    RateLimitMiddleware,
    rules=build_credential_rules(settings),
    trusted_proxy_count=settings.trusted_proxy_count,
    enabled=settings.rate_limit_enabled,
)

# Exact origins only: credentialed CORS with a wildcard would let any site read
# a signed-in user's data; config rejects "*" outright. Only the methods and
# request headers the frontend sends are allowed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    # DELETE: upgrade Phase 3 cancels a pending upload (DELETE /videos/{id}/upload).
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
    # `Retry-After` is NOT a CORS-safelisted response header, so without this
    # the browser hides it from JavaScript even though the 429 carries it.
    # The frontend has dedicated code to turn it into "Please wait N seconds"
    # (app/lib/api.ts reads res.headers.get("Retry-After")), and that code
    # could never run cross-origin - which is how production is deployed, the
    # API being on a different origin from the Amplify-hosted frontend. The
    # message silently degraded to "a moment" instead.
    #
    # It leaks nothing: the value is the throttle window the client is already
    # being told about by the 429 itself. Found by a Playwright journey; the
    # 387 jsdom tests stub `fetch` directly, so CORS filtering never applied
    # there and every one of them passed over a path that cannot work.
    expose_headers=["Retry-After", "X-Request-ID"],
)

# Outermost (added last): every response, including CORS rejections and 429s,
# carries an X-Request-ID that also appears on every log line of the request.
app.add_middleware(RequestIdMiddleware)

UPLOAD_DIR = Path("uploads").resolve()
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Connect routers. Auth is included (not mounted) so its routes share this
# app's CORS policy and appear in one OpenAPI schema, without exposing a
# second /auth/docs surface. External paths are unchanged.
app.include_router(auth_router)
app.include_router(projects_router)
# Phase 8. Proposal and review only: it calls no provider and modifies no
# video. Included (not mounted) like the others so it shares this app's CORS
# policy and appears in one OpenAPI schema.
app.include_router(remediation_router)
app.include_router(video_router)
app.include_router(policy_router)
app.include_router(document_router)
app.include_router(agent_router)
app.include_router(evaluation_router)
app.include_router(report_router)


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------

@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError):
    """The structured error shape for Phase 2 routes: {detail, code}."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "code": exc.code},
        headers=exc.headers,
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Return a generic 500 and keep the detail server-side.

    Previously several routes returned `str(exc)` to the client, which leaked
    bucket names, table names, and botocore internals. The traceback is still
    logged for operators.
    """
    logger.exception(
        "Unhandled error serving %s %s", request.method, request.url.path
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/status")
async def get_status():
    """Public liveness probe. Deliberately reveals no configuration.

    Retained unchanged for backward compatibility. `/health/live` and
    `/health/ready` are the Phase 6 probes and are what an orchestrator
    should use; this one is an unauthenticated banner and nothing more.
    """
    return {"status": "online", "agent": "NovaFlow", "version": "2.0-aws"}


# ---------------------------------------------------------------------------
# Health and readiness (Phase 6)
# ---------------------------------------------------------------------------
#
# Liveness and readiness answer different questions and must not be the same
# endpoint:
#
#   /health/live   Can this process still serve? Touches NOTHING external, so
#                  a MongoDB outage cannot make every replica fail its
#                  liveness probe and get killed - which would turn a
#                  recoverable dependency blip into a cluster-wide restart
#                  loop and guarantee downtime instead of degradation.
#
#   /health/ready  Should this process receive traffic? Checks the
#                  dependencies a request actually needs, each with a short
#                  finite timeout. 503 when it cannot serve correctly, so a
#                  load balancer drains it while leaving it running.
#
# Neither reveals a bucket name, connection string, credential, or exception
# text: a probe endpoint is usually unauthenticated.

async def _check_with_timeout(name: str, coro_factory, timeout: float) -> dict:
    """Run one dependency check under a hard timeout.

    A readiness probe that can hang is worse than one reporting a dependency
    as down: the orchestrator's own probe timeout fires, which it may treat as
    a failure of the whole pod rather than of one dependency. Every check here
    therefore returns within `timeout` whatever the dependency does.

    The returned detail is a fixed phrase per outcome, never the exception
    text, which for a driver error can contain the connection string.
    """
    import anyio

    try:
        with anyio.fail_after(timeout):
            await coro_factory()
    except TimeoutError:
        logger.warning("Readiness check %s timed out", name)
        return {"name": name, "ok": False, "detail": "timed out"}
    except Exception as exc:
        # Type only. A pymongo error renders the full URI in its message.
        logger.warning("Readiness check %s failed: %s", name, type(exc).__name__)
        return {"name": name, "ok": False, "detail": "unreachable"}
    return {"name": name, "ok": True, "detail": "ok"}


async def _check_mongodb() -> None:
    """Ping the database that holds accounts, ownership and the job queue."""
    from db import get_database

    database = await get_database()
    await database.command("ping")


@app.get("/health/live")
async def health_live():
    """Liveness: this process is up and the event loop is responsive.

    Deliberately checks no dependency. A 200 here means only "do not restart
    me"; it is NOT a statement that the application can serve a request. Use
    /health/ready for that.
    """
    return {"status": "alive", "mode": settings.job_execution_mode}


@app.get("/health/ready")
async def health_ready(response: Response):
    """Readiness: the dependencies a request needs are usable.

    Checks, each under READINESS_TIMEOUT_SECONDS:

    * configuration - already validated at startup, so this reports the fact
      rather than re-deriving it;
    * MongoDB - required by every authenticated route, since accounts,
      ownership and job state all live there.

    S3, DynamoDB and Bedrock are deliberately NOT probed. They are needed by
    the worker, not by the API's request path, and probing them would mean a
    network call per probe against services billed per request - and would
    make the API drain itself for an outage it can still serve reads during.
    `/health/worker` covers whether work is actually progressing.

    Returns 503 with the same body shape when any check fails, so a caller can
    always read `checks` rather than having to parse an error.
    """
    checks = [
        {"name": "configuration", "ok": True, "detail": "validated at startup"},
        await _check_with_timeout(
            "mongodb", _check_mongodb, settings.readiness_timeout_seconds
        ),
    ]
    ready = all(check["ok"] for check in checks)
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ready" if ready else "not_ready", "checks": checks}


@app.get("/health/worker")
async def health_worker(response: Response):
    """Whether analysis work is actually being consumed.

    INFERRED FROM THE QUEUE, NOT PROBED. The worker is a separate process -
    possibly on another host - and this endpoint does not contact it. What it
    can say truthfully is whether the queue looks like something is draining
    it:

    * `abandoned` counts jobs whose lease lapsed. A worker that died leaves
      these behind, and a healthy deployment returns them to `queued` within
      one recovery interval.
    * `queued` with a persistently non-zero value and no `extracting` or
      `analyzing` is the signature of no worker running at all - the common
      misconfiguration when JOB_EXECUTION_MODE is `worker` and nobody started
      one.

    Counts only, never ids or owners. 503 when jobs are abandoned, so this can
    drive an alert; a queue backlog alone is NOT unhealthy, because a backlog
    is the normal state of a queue under load.
    """
    try:
        counts = await video_repo.count_by_state()
        abandoned = len(await video_repo.find_expired_leases())
        live_workers = await _live_worker_count()
    except Exception as exc:
        logger.warning("Worker health could not be read: %s", type(exc).__name__)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unknown", "detail": "job store unreachable"}

    active = counts.get(JobState.EXTRACTING.value, 0) + counts.get(
        JobState.ANALYZING.value, 0
    )
    healthy = abandoned == 0
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ok" if healthy else "degraded",
        "execution_mode": settings.job_execution_mode,
        "counts": counts,
        "active": active,
        "abandoned": abandoned,
        # Workers write a heartbeat each loop and every BUSY_BEAT_SECONDS while
        # a job runs, so this is an observed signal, not an inference. It is
        # liveness, not progress: a stuck job is caught by its lease instead.
        "live_workers": live_workers,
        "note": (
            "Queue counts are read from the job store; live_workers counts "
            "worker heartbeats seen in the last "
            f"{_HEARTBEAT_FRESH_SECONDS} seconds."
        ),
    }


_HEARTBEAT_FRESH_SECONDS = 60


async def _live_worker_count() -> int:
    from datetime import datetime, timedelta, timezone

    from db import get_database

    database = await get_database()
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=_HEARTBEAT_FRESH_SECONDS)
    return await database["worker_heartbeats"].count_documents(
        {"last_seen_at": {"$gt": cutoff}, "stopping": False}
    )


# ---------------------------------------------------------------------------
# Agent execution - not implemented until upgrade Phase 6
# ---------------------------------------------------------------------------
#
# This route used to hand the goal to orchestrator.py, which called a Strands
# method that does not exist (500 on every call) and was designed to plan
# browser steps - a scope the owner removed (ADR 0005). It stays authenticated
# and answers 501 so no client can mistake it for a working agent.

@app.post("/execute", responses={410: {"description": "Retired"}})
async def execute_goal(user: dict = Depends(get_current_user)):
    """Retired in upgrade Phase 6. There is no free-form "goal" agent: the real
    contract is a bounded, typed workflow per video (ADR 0012)."""
    raise ApiError(410, "endpoint_retired",
                   "Free-form agent goals are not supported. Start a review workflow "
                   "with POST /videos/{video_id}/workflows.")


# Shared with the playback route below.
_VIDEO_ID_RE = ownership.VIDEO_ID_RE

# ---------------------------------------------------------------------------
# Ownership
# ---------------------------------------------------------------------------

async def require_video_owner(video_id: str, user: dict) -> dict:
    """Authorize the caller for this video, or raise.

    Returns the ownership record. A missing record is a denial, not a pass:
    videos uploaded before ownership tracking existed cannot be accessed
    through these routes.

    404 is returned for both "no such video" and "not your video" so the
    endpoint cannot be used to probe which ids exist.

    Phase 8 moved the implementation to `ownership.py` so the remediation
    router can use the SAME check: a router cannot import `app` (which imports
    the routers), and a second copy of an ownership check is how an IDOR gets
    reintroduced. This stays as the name every existing call site uses.
    """
    return await ownership.require_video_owner(video_id, user)


# ---------------------------------------------------------------------------
# Protected media access
# ---------------------------------------------------------------------------

@app.get("/uploads/{stored_filename}")
async def serve_upload(
    request: Request,
    stored_filename: str,
    access_token: Optional[str] = Query(default=None),
):
    """Serve an uploaded video to its owner only.

    Replaces the previous public StaticFiles mount, which served every upload
    to anyone and - combined with unrestricted file extensions - allowed
    arbitrary content to be hosted on the application's own origin.

    Authorization is a short-lived media token in the `access_token` query
    parameter, bound to this one video id. A query parameter is used because a
    browser <video> element cannot send an Authorization header.
    """
    # Derive the video id from the server-generated filename shape.
    video_id = stored_filename.split(".")[0]
    if not _VIDEO_ID_RE.fullmatch(video_id):
        raise HTTPException(status_code=404, detail="Not found")

    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    claims = decode_media_token(access_token)
    if claims.get("vid") != video_id:
        # A media token is bound to one video and cannot be replayed for another.
        raise HTTPException(status_code=404, detail="Not found")
    # ...and to the session that minted it: signing out, changing the password
    # or signing out other sessions ends playback access immediately.
    try:
        session_active = await sessions.is_active(claims["sid"])
    except sessions.SessionStoreUnavailable:
        raise HTTPException(status_code=503, detail="Video unavailable")
    if not session_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )

    try:
        record = await video_repo.get_video(video_id)
    except OwnershipUnknown:
        raise HTTPException(status_code=404, detail="Not found")

    if record.get("owner") != claims.get("sub"):
        raise HTTPException(status_code=404, detail="Not found")

    # Phase 4.1: the bytes normally live in S3. A pre-4.1 record still points
    # at local disk, so that path is kept rather than breaking old uploads.
    if source_store.has_durable_source(record):
        range_header = request.headers.get("range")
        # ADR 0027: a verified browser-compatible copy is served instead of an
        # original browsers cannot decode. Same video id, pinned to its ETag.
        copy = record.get("playback") or {}
        served = record
        if copy.get("status") == "derivative" and copy.get("s3_key"):
            served = {**record, "s3_bucket": copy["s3_bucket"], "s3_key": copy["s3_key"],
                      "s3_etag": copy.get("s3_etag"), "s3_version_id": copy.get("s3_version_id"),
                      "content_type": "video/mp4"}
        try:
            stream = await run_in_threadpool(
                source_store.open_stream, served, range_header
            )
        except SourceMissing:
            raise HTTPException(status_code=404, detail="Not found")
        except SourceStoreError:
            # No bucket name, key, or botocore detail reaches the client.
            raise HTTPException(status_code=502, detail="Video unavailable")

        # Explicit content type plus nosniff: never let a stored object be
        # interpreted as HTML on this origin. Range headers come from S3 so
        # the browser can still seek, which FileResponse used to handle.
        return StreamingResponse(
            stream.chunks,
            status_code=stream.status,
            # The type finalization recorded from the allowlisted extension
            # (never the browser's claim); nosniff is in stream.headers.
            media_type=served.get("content_type") or "video/mp4",
            headers=stream.headers,
        )

    path = source_store.local_fallback_path(record, UPLOAD_DIR)
    if path is None:
        raise HTTPException(status_code=404, detail="Not found")

    return FileResponse(
        path,
        media_type="video/mp4",
        headers={"X-Content-Type-Options": "nosniff"},
    )


# ---------------------------------------------------------------------------
# Retired pre-Phase-3 video routes
# ---------------------------------------------------------------------------
#
# Upgrade Phase 3 replaced the one-request upload and the id-only analysis,
# job and results routes with project-scoped routes in `video_routes.py`
# (direct-to-S3 upload, attempt-scoped published results). Their only client
# was the frontend removed in upgrade Phase 0, and no backend module calls
# them (remediation and verification read results through `frame_store`).
# They answer 410 with a stable code so an old client fails loudly instead of
# being routed somewhere else.

def _retired_video_route() -> ApiError:
    return ApiError(
        410, "endpoint_retired",
        "This endpoint was retired in upgrade Phase 3. Use the project video "
        "routes (/projects/{project_id}/videos, /videos/{video_id}).",
    )


@app.post("/upload-reel", deprecated=True, status_code=410)
@app.get("/submissions", deprecated=True, status_code=410)
async def retired_video_collection_route():
    raise _retired_video_route()


@app.post("/analyze/{video_id}", deprecated=True, status_code=410)
@app.post("/analyze/{video_id}/retry", deprecated=True, status_code=410)
@app.get("/jobs/{video_id}", deprecated=True, status_code=410)
@app.get("/violations/{video_id}", deprecated=True, status_code=410)
async def retired_video_item_route(video_id: str):
    raise _retired_video_route()


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------



if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
