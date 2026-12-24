"""Pipeline orchestration: queued -> fetch -> probe -> extract -> analyse -> publish.

Upgrade Phase 3 rewrite of the execution path. Unchanged contracts:
`submit` persists `queued` before the API answers; a worker claims under a
lease with a fencing token; every later write is fenced; recovery requeues a
lapsed lease; `completed` requires every frame audited AND persisted.

What is new, and why
--------------------
* **Attempt-scoped results, published by one fenced write.** Frame rows are
  keyed (video_id, attempt, frame_number) in `frame_store`. The video's
  `published_attempt` moves only in the same conditional transition that
  marks the job `completed`, and only after every frame of the attempt is
  audited. A failed, cancelled or interrupted attempt can never replace a
  published result, and a stale worker cannot publish (defect D-2).
* **One event loop.** `run_job_async` awaits the database directly; FFmpeg,
  S3 and Bedrock run in worker threads (`asyncio.to_thread`) with their own
  timeouts. The old `anyio.run` per database call (D-4) is gone; `run_job`
  remains as a one-loop-per-job wrapper for the development `inline` mode.
* **An independent lease monitor.** A task renews the lease every
  lease/3 seconds for the WHOLE job - download, probe, extraction, inference
  and persistence - not only after each analysed frame (D-5). Every two
  seconds it also checks, in one read, that this worker still holds the claim,
  whether the owner asked to cancel, and whether the project was archived. Any
  of those sets a stop event that FFmpeg's supervisor and the frame loop obey.
* **Cancelling a thread is not stopping it.** An in-flight model request
  cannot be interrupted; it is allowed to finish (it is billed) and its result
  lands in this attempt's rows, which are never published. FFmpeg, by
  contrast, IS killed by its supervisor when the stop event fires.
* **Recovery reuse.** A frame whose complete input identity (see
  `frame_fingerprint`) matches a validated, audited frame from an earlier
  attempt is carried over instead of re-billed, with `reused_from_attempt`
  recording the provenance. Failed, truncated or malformed results are stored
  as `audit_failed` and never reused.
* **Cost and quota.** `submit` takes one of the account's job slots
  (`job_slots`, atomic across API processes); terminal states release it.

Execution is at-least-once, never exactly-once: a worker killed mid-inference
leaves calls that were billed but whose results may be lost; reuse limits,
but cannot eliminate, the duplicate spend after a crash.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import shutil
import tempfile
import threading
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import frame_store
import job_slots
import video_repo
from job_state import MAX_ATTEMPTS, InvalidTransition, JobState, coerce
from video_repo import ClaimLost, OwnershipUnknown

logger = logging.getLogger(__name__)

STUCK_AFTER = timedelta(minutes=30)
MAX_RECOVERIES_PER_SWEEP = 25

# How often the lease monitor checks claim / cancellation / archive.
MONITOR_INTERVAL_SECONDS = 2.0

# Bumped when extraction or preprocessing changes what a frame IS, so frames
# produced by different code are never treated as reusable for each other.
EXTRACTOR_VERSION = "ffmpeg-fps-up-scale-v2"
JPEG_QUALITY = 3


class PipelineError(RuntimeError):
    """A pipeline operation could not be performed. The message is client-safe."""

    code = "analysis_not_allowed"


class AlreadyRunning(PipelineError):
    code = "analysis_running"


class RetryLimitReached(PipelineError):
    code = "retry_limit"


class UploadNotComplete(PipelineError):
    code = "upload_not_complete"


class ProjectArchived(PipelineError):
    code = "project_archived"


class QuotaExceeded(PipelineError):
    code = "quota_exceeded"


class SourceUnavailable(PipelineError):
    code = "source_unavailable"


class QueueFull(PipelineError):
    code = "queue_full"


# ---------------------------------------------------------------------------
# Submission
# ---------------------------------------------------------------------------

def upload_complete(record: dict) -> bool:
    """True when the record names a finalized source. Legacy records carry no
    `upload` field and are complete if they point at a durable object."""
    import source_store

    upload = record.get("upload")
    if upload is not None and upload.get("state") != "complete":
        return False
    return source_store.has_durable_source(record)


async def project_is_active(project_id: str | None, owner: str) -> bool:
    """True for no project (legacy/unassigned) or an ACTIVE project of `owner`."""
    if not project_id:
        return True
    from db import get_database
    import project_repo

    database = await get_database()
    doc = await database[project_repo.COLLECTION].find_one(
        {"project_id": project_id, "owner": owner}
    )
    return doc is not None and doc.get("lifecycle") == project_repo.ACTIVE


_PROJECT_PIN = object()


async def project_brand_names(project_id: str | None, owner: str | None) -> list[str]:
    """The advertiser's own names, captured when analysis is queued (ADR 0032)."""
    if not project_id:
        return []
    from db import get_database

    database = await get_database()
    project = await database["projects"].find_one({"project_id": project_id, "owner": owner})
    return list((project or {}).get("brand_names") or [])


async def project_policy_pin(project_id: str | None, owner: str | None) -> dict | None:
    """The policy version the project pins, captured when analysis is queued.

    Publishing a newer version or changing the assignment later never alters
    a job already queued: the worker reads this pin, and published versions
    are immutable.
    """
    if not project_id:
        return None
    from db import get_database

    database = await get_database()
    project = await database["projects"].find_one({"project_id": project_id, "owner": owner})
    pin = (project or {}).get("policy")
    if not pin:
        return None
    return {"policy_id": pin["policy_id"], "version": int(pin["version"])}


async def submit(video_id: str, *, allow_retry: bool = True, enforce_quota: bool = True, policy_pin=_PROJECT_PIN,
                 brand_names=_PROJECT_PIN) -> dict:
    """Move a job to QUEUED so a worker may pick it up.

    * refuses an incomplete upload, an archived project, an active job and an
      exhausted attempt budget;
    * takes one of the owner's job slots atomically (`job_slots`) and gives it
      back if the queue write loses a race.
    """
    from config import load_max_active_jobs_per_account, load_max_queued_jobs

    record = await video_repo.get_video(video_id)
    state = coerce(record.get("status"))
    owner = record.get("owner")

    upload = record.get("upload")
    if upload is not None and upload.get("state") != "complete":
        raise UploadNotComplete("The upload has not finished, so it cannot be analysed yet.")
    if not upload_complete(record):
        # A pre-Phase-4.1 record whose only copy is on the API host's disk:
        # still playable, but the worker reads only from S3.
        raise SourceUnavailable(
            "This video has no stored copy that can be analysed. Upload it again "
            "to analyse it."
        )
    if state.is_active:
        raise AlreadyRunning("Analysis is already running for this video.")
    if state.is_terminal:
        if not allow_retry:
            raise PipelineError("This analysis has already finished.")
        attempt = int(record.get("attempt") or 0)
        if attempt >= MAX_ATTEMPTS:
            raise RetryLimitReached(
                f"This video has already been analysed {attempt} time(s), "
                f"which is the maximum of {MAX_ATTEMPTS}."
            )
    if not await project_is_active(record.get("project_id"), owner):
        raise ProjectArchived("This project is archived. Restore it to analyse its videos.")
    pin = (policy_pin if policy_pin is not _PROJECT_PIN
           else await project_policy_pin(record.get("project_id"), owner))
    names = (brand_names if brand_names is not _PROJECT_PIN
             else await project_brand_names(record.get("project_id"), owner))
    token = None
    if enforce_quota:
        try:
            token = await job_slots.acquire(owner, video_id, load_max_active_jobs_per_account())
        except job_slots.QuotaExceeded as exc:
            raise QuotaExceeded(str(exc)) from exc
        # Global backpressure (MAX_QUEUED_JOBS): an atomic slot pool sharing
        # this token, so the bound holds across every API process.
        try:
            await job_slots.acquire(job_slots.GLOBAL_OWNER, video_id, load_max_queued_jobs(), token)
        except job_slots.QuotaExceeded as exc:
            await job_slots.release(owner, video_id, token)
            raise QueueFull(
                "NovaFlow is busy: too many analyses are queued or running. "
                "Try again in a few minutes.") from exc

    try:
        # Fenced: queued only if reconciliation has not revoked this slot
        # while we were getting here (job_slots module docstring).
        return await video_repo.transition(
            video_id, JobState.QUEUED, expected=state,
            fields={"policy_pin": pin, "brand_names": names, **({"slot_token": token} if token else {})},
            extra_condition={"slot_revoked": {"$ne": token}} if token else None,
        )
    except InvalidTransition as exc:
        if token:
            await job_slots.release(owner, video_id, token)
            current = await video_repo.get_video(video_id)
            if current.get("slot_revoked") == token:
                raise QuotaExceeded(
                    "This analysis could not be admitted in time. Try again."
                ) from exc
        raise AlreadyRunning("Analysis was started by another request.") from exc


async def cancel(video_id: str, owner: str) -> dict:
    """Cancel a queued job now, or ask a running one to stop.

    Returns the updated record. Raises PipelineError when nothing is running.
    """
    record = await video_repo.get_video(video_id)
    state = coerce(record.get("status"))
    if state is JobState.QUEUED:
        try:
            updated = await video_repo.transition(
                video_id, JobState.CANCELLED, expected=JobState.QUEUED,
                fields={"error_summary": "Cancelled before processing started.",
                        "failed_stage": "cancelled"},
            )
        except InvalidTransition:
            # A worker claimed it in between; fall through to a stop request.
            updated = None
        if updated is not None:
            await job_slots.release(owner, video_id)
            return updated
    flagged = await video_repo.request_cancel(video_id, owner)
    if flagged is None:
        raise PipelineError("This analysis is not running, so there is nothing to cancel.")
    return flagged


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def frame_fingerprint(*, record: dict, source_sha256: str, frame_sha256: str,
                      frame_number: int, timestamp: float, provider,
                      prompt_version: str | None = None,
                      policy_version: str | None = None,
                      sample_reason: str = "fixed", brand_names=()) -> str:
    """The complete input identity of one frame's analysis.

    Two results are interchangeable only if every material input matches:
    the finalized source and its SHA-256, the frame's own bytes, number and
    timestamp, the sampling/preprocessing configuration, the provider, model
    or inference profile, prompt, inference configuration, parser/finding
    schema and baseline policy. Anything else would let a reused result
    describe an input it never saw.
    """
    import config
    import detections
    import media_text
    import prompts
    import text_evidence

    identity = {
        "source_etag": record.get("s3_etag"),
        "source_version": record.get("s3_version_id"),
        "source_sha256": source_sha256,
        "frame_sha256": frame_sha256,
        "frame_number": int(frame_number),
        "timestamp": float(timestamp),
        "fps": config.load_frame_sample_fps(),
        "sampling_profile": config.load_sampling_profile(),
        "scene_threshold": (config.load_scene_threshold()
                            if config.load_sampling_profile() == "adaptive" else None),
        "sample_reason": sample_reason,
        "max_frames": config.load_max_frames_per_video(),
        "max_edge": config.load_frame_max_edge(),
        "jpeg_quality": JPEG_QUALITY,
        "extractor": EXTRACTOR_VERSION,
        "provider": provider.name,
        "model_id": provider.model_id,
        # ADR 0021: the local adapter downscales frames before inference.
        "local_max_edge": (config.load_local_vision_max_edge()
                           if provider.name == "ollama" else None),
        "local_prompt": (_local_prompt_revision() if provider.name == "ollama" else None),
        "prompt_version": prompt_version or prompts.PROMPT_VERSION,
        "policy_version": policy_version or prompts.POLICY_VERSION,
        "max_tokens": config.load_bedrock_max_output_tokens(),
        "temperature": 0.0,
        "schema_version": detections.SCHEMA_VERSION,
        # ADR 0020: a reused frame carries its recognised text, so the engine
        # (or its absence) is part of what the result describes.
        "ocr": media_text.OCR_ENGINE_ID if media_text.ocr_enabled() else None,
        "text_evidence": text_evidence.VERSION,
        "brand_names": list(brand_names),
    }
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


class _Monitor:
    """Renews the lease and watches for loss, cancellation and archive."""

    def __init__(self, video_id: str, claim_id: str, owner: str, project_id: str | None):
        self.video_id = video_id
        self.claim_id = claim_id
        self.owner = owner
        self.project_id = project_id
        # threading.Event so FFmpeg's supervisor (in a thread) can read it.
        self.stop = threading.Event()
        self.reason: str | None = None
        self._task: asyncio.Task | None = None

    def _set(self, reason: str) -> None:
        if self.reason is None:
            self.reason = reason
        self.stop.set()

    async def _run(self) -> None:
        renew_every = max(1.0, video_repo.lease_seconds() / 3)
        loop = asyncio.get_running_loop()
        last_renewal = loop.time()
        while not self.stop.is_set():
            await asyncio.sleep(MONITOR_INTERVAL_SECONDS)
            try:
                if loop.time() - last_renewal >= renew_every:
                    await video_repo.heartbeat(self.video_id, self.claim_id)
                    last_renewal = loop.time()
                record = await video_repo.get_video(self.video_id)
                if record.get("claim_id") != self.claim_id:
                    self._set("lost")
                elif record.get("cancel_requested"):
                    self._set("cancelled")
                elif not await project_is_active(self.project_id, self.owner):
                    self._set("archived")
            except ClaimLost:
                self._set("lost")
            except asyncio.CancelledError:
                raise
            except Exception:
                # A failed check is not a verdict. The lease still expires on
                # its own if renewals keep failing, and recovery takes over.
                logger.warning("Lease monitor check failed for %s", self.video_id)

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def close(self) -> None:
        self.stop.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass


async def run_job_async(video_id: str, *, provider=None) -> dict:
    """Execute one queued job. Never raises: every path ends in a recorded
    state or a fenced-off "skipped"."""
    try:
        record, claim_id = await video_repo.claim(
            video_id, JobState.EXTRACTING, expected=JobState.QUEUED
        )
    except OwnershipUnknown:
        return {"video_id": video_id, "skipped": True, "reason": "unknown_video"}
    except InvalidTransition:
        return {"video_id": video_id, "skipped": True, "reason": "not_claimable"}
    except Exception:
        logger.exception("Pipeline could not claim %s", video_id)
        return {"video_id": video_id, "skipped": True, "reason": "claim_failed"}

    if provider is None:
        import analysis_provider

        provider = analysis_provider.get_provider()

    monitor = _Monitor(video_id, claim_id, record.get("owner"), record.get("project_id"))
    work_dir = tempfile.mkdtemp(prefix=f"novaflow-{video_id}-")
    monitor.start()
    try:
        return await _run_claimed(record, claim_id, monitor, provider, Path(work_dir))
    except Exception:
        logger.exception("Unhandled pipeline failure for %s", video_id)
        await _terminal(record, claim_id, JobState.FAILED, "Analysis failed.", stage="unknown")
        return {"video_id": video_id, "state": JobState.FAILED.value}
    finally:
        await monitor.close()
        shutil.rmtree(work_dir, ignore_errors=True)


def run_job(video_id: str, file_path: str | None = None) -> dict:
    """Synchronous entry for the development `inline` mode: one loop per job."""
    import anyio

    if file_path is not None:
        raise ValueError("run_job no longer accepts a local file; sources come from S3")
    return anyio.run(run_job_async, video_id)


async def _stopped(record, claim_id, monitor) -> dict | None:
    """If the monitor fired, record the outcome and return the result dict."""
    if not monitor.stop.is_set():
        return None
    video_id = record["video_id"]
    if monitor.reason == "lost":
        logger.warning("Abandoning %s: the lease was taken over", video_id)
        return {"video_id": video_id, "skipped": True, "reason": "claim_lost"}
    summary = (
        "The project was archived, so analysis stopped."
        if monitor.reason == "archived"
        else "Cancelled by the owner."
    )
    await _terminal(record, claim_id, JobState.CANCELLED, summary, stage="cancelled",
                    fields={"cancel_reason": monitor.reason})
    return {"video_id": video_id, "state": JobState.CANCELLED.value}


async def _run_claimed(record, claim_id, monitor, provider, work_dir: Path) -> dict:
    import extractor
    import source_store

    video_id = record["video_id"]
    owner = record.get("owner")
    attempt = int(record.get("attempt") or 0)
    failed = {"video_id": video_id, "state": JobState.FAILED.value}

    if not await project_is_active(record.get("project_id"), owner):
        monitor._set("archived")
    if (stop := await _stopped(record, claim_id, monitor)) is not None:
        return stop

    # --- the pinned brand policy (immutable; Phase 4) ---------------------
    import brand_policy
    import prompts

    brand_names = tuple(record.get("brand_names") or ())
    policy = None
    pin = record.get("policy_pin")
    if pin:
        import policy_repo

        version_doc = await policy_repo.get_version(pin["policy_id"], int(pin["version"]), owner)
        if version_doc is None:
            await _terminal(record, claim_id, JobState.FAILED,
                            "The brand policy version this analysis was started with "
                            "could not be loaded.", stage="policy")
            return failed
        policy = brand_policy.compile_version(version_doc, brand_names)
    prompt_version = brand_policy.TEMPLATE_VERSION if policy else prompts.PROMPT_VERSION
    policy_version = policy.ref if policy else prompts.POLICY_VERSION

    # --- fetch the finalized source -------------------------------------
    try:
        fetched = await asyncio.to_thread(source_store.fetch_source, record, work_dir)
    except source_store.SourceStoreError as exc:
        if exc.retryable:
            return await _retry_or_fail(record, claim_id, attempt, str(exc), stage="source")
        await _terminal(record, claim_id, JobState.FAILED, str(exc), stage="source")
        return failed
    if (stop := await _stopped(record, claim_id, monitor)) is not None:
        return stop

    # --- probe and validate ----------------------------------------------
    try:
        media = await asyncio.to_thread(extractor.probe_media, fetched.path)
        extractor.validate_media(media)
    except extractor.ExtractionError as exc:
        await _terminal(record, claim_id, JobState.FAILED, str(exc), stage="validation")
        return failed
    audio = None
    if media.has_audio:
        try:
            audio = await asyncio.to_thread(
                extractor.audio_activity, fetched.path, duration=media.duration_seconds,
                timeout=config_module().load_ffprobe_timeout_seconds() * 4,
                should_stop=monitor.stop.is_set)
        except extractor.ExtractionStopped:
            return await _stopped(record, claim_id, monitor) or failed
        except extractor.ExtractionError:
            # Audio activity is supplementary evidence: unknown, never a failure.
            logger.warning("Audio activity could not be measured for %s", video_id)
    transcript = await _transcribe(media, fetched.path, video_id)
    playback_copy = await _ensure_playback(record, media, fetched, work_dir)
    await video_repo.record_progress(
        video_id, claim_id=claim_id, media=media.as_fields(),
        source_sha256=fetched.sha256, stage_detail="extracting",
        duration_seconds=round(media.duration_seconds, 3),
        **({"playback": playback_copy} if playback_copy else {}),
    )

    # --- extract ----------------------------------------------------------
    frames_dir = work_dir / "frames"
    try:
        frames, truncated = await asyncio.to_thread(
            extractor.extract_frames, fetched.path, str(frames_dir),
            duration_seconds=media.duration_seconds, should_stop=monitor.stop.is_set,
        )
    except extractor.ExtractionStopped:
        return await _stopped(record, claim_id, monitor) or failed
    except extractor.ExtractionError as exc:
        await _terminal(record, claim_id, JobState.FAILED, str(exc), stage="extraction")
        return failed

    probing = None
    listed = sorted({p for r in (policy.text_rules if policy else ()) for p in r.get("phrases") or ()})
    if listed and config_module().load_text_probe_fps() and _reads_text():
        try:
            frames, probing = await asyncio.to_thread(
                add_brief_text, fetched.path, frames, listed, work_dir / "probes",
                duration=media.duration_seconds, should_stop=monitor.stop.is_set)
        except extractor.ExtractionStopped:
            return await _stopped(record, claim_id, monitor) or failed
        except extractor.ExtractionError:
            # An addition: the regular samples stand, and coverage says so.
            logger.warning("Text between samples could not be read for %s", video_id)

    cuts: list[float] | None = None
    try:
        cuts = await asyncio.to_thread(
            extractor.scene_cuts, fetched.path, should_stop=monitor.stop.is_set,
            timeout=max(60.0, media.duration_seconds * 2))
    except extractor.ExtractionStopped:
        return await _stopped(record, claim_id, monitor) or failed
    except extractor.ExtractionError:
        logger.warning("Scene cuts could not be measured for %s", video_id)

    # --- store frames and register them for this attempt ----------------
    import aws_resources
    import config

    bucket = aws_resources.media_bucket()
    frame_bytes: dict[int, bytes] = {}
    try:
        for frame in frames:
            if monitor.stop.is_set():
                break
            data = Path(frame.path).read_bytes()
            frame_bytes[frame.frame_number] = data
            key = aws_resources.frame_key(video_id, frame.frame_number, attempt)
            await asyncio.to_thread(_put_frame, bucket, key, data)
            await frame_store.register_frame(
                video_id=video_id, owner=owner, attempt=attempt,
                frame_number=frame.frame_number, timestamp=frame.timestamp,
                s3_bucket=bucket, s3_key=key, width=frame.width, height=frame.height,
                fingerprint=frame_fingerprint(
                    record=record, source_sha256=fetched.sha256,
                    frame_sha256=hashlib.sha256(data).hexdigest(),
                    frame_number=frame.frame_number, timestamp=frame.timestamp,
                    provider=provider, prompt_version=prompt_version,
                    policy_version=policy_version, sample_reason=frame.reason,
                    brand_names=brand_names,
                ),
                sample_reason=frame.reason,
            )
    except Exception:
        logger.exception("Frame storage failed for %s", video_id)
        return await _retry_or_fail(
            record, claim_id, attempt, "Frame storage is currently unavailable.", stage="extraction"
        )
    if (stop := await _stopped(record, claim_id, monitor)) is not None:
        return stop

    try:
        await video_repo.transition(
            video_id, JobState.ANALYZING, expected=JobState.EXTRACTING, claim_id=claim_id,
            fields={
                "frames_extracted": len(frames),
                "frames_truncated": truncated,
                "frames_audited": 0,
                "frames_failed": 0,
                "frames_reused": 0,
                "sample_fps": config.load_frame_sample_fps(),
                "stage_detail": "analyzing",
                "provider": provider.name,
                "model_id": provider.model_id,
            },
        )
    except ClaimLost:
        return {"video_id": video_id, "skipped": True, "reason": "claim_lost"}

    # --- analyse ------------------------------------------------------------
    import analysis_provider
    import detections
    import text_evidence

    semaphore = asyncio.Semaphore(config.load_analysis_frame_concurrency())
    # ADR 0028/0032: a frame that shows the same picture as an earlier one is
    # analysed once. Not for the scripted test provider, whose output depends
    # on the frame number, not the pixels.
    same_as = (await asyncio.to_thread(frame_repeats, frame_bytes)
               if provider.name != "fixture" else {})
    results = {n: asyncio.get_running_loop().create_future() for n in frame_bytes}
    failure_codes: dict[str, int] = {}
    tally = {"audited": 0, "failed": 0, "reused": 0, "retryable_failures": 0,
             "input_tokens": 0, "output_tokens": 0, "calls": 0, "calls_without_usage": 0,
             "usage_reported": False, "detections": 0}
    progress_lock = asyncio.Lock()

    async def analyse(row: dict) -> None:
        async with semaphore:
            number = int(row["frame_number"])
            fields = None
            try:
                if not monitor.stop.is_set():
                    fields = await _analyse_frame(row, number)
            finally:
                # Whatever happened, a frame waiting on this one must go on.
                if number in results and not results[number].done():
                    results[number].set_result(fields)

    async def _analyse_frame(row: dict, number: int) -> dict:
        outcome = None
        reused = await frame_store.find_reusable(
            video_id, row["fingerprint"], attempt,
            after_attempt=int(record.get("published_attempt") or 0),
        )
        if reused is not None:
            fields = {k: reused.get(k) for k in (
                "status", "detections", "scene_description", "recommendation",
                "discarded_entries", "stop_reason", "provider", "model_id",
                "prompt_version", "schema_version", "policy_version",
                "required_observed", "ocr_status", "ocr_text", "ocr_engine",
                "duplicate_of_frame", "duplicate_kind")}
            fields.update(reused_from_attempt=int(reused["attempt"]), usage=None,
                          provider_calls=0)
        else:
            data = frame_bytes.get(number)
            if data is None:
                data = await asyncio.to_thread(_get_frame, row["s3_bucket"], row["s3_key"])
            fields = await _repeat_of_earlier(number, data)
        if fields is None:
            text_fields = await _read_text(data, video_id, number)
            context = analysis_provider.FrameContext(
                video_id=video_id, attempt=attempt, frame_number=number,
                timestamp=float(row.get("timestamp") or 0),
                hint=str(record.get("original_filename") or ""),
                policy=policy, brand_names=brand_names,
                screen_text=tuple(text_fields["ocr_text"]),
            )
            outcome = await asyncio.to_thread(provider.analyze, data, context)
            analysis = outcome.analysis
            fields = {
                "status": frame_store.STATUS_AUDITED if outcome.ok else frame_store.STATUS_FAILED,
                "detections": text_evidence.apply(
                    [_detection_doc(d) for d in analysis.detections], text_fields["ocr_text"],
                    policy.text_rules if policy is not None else ()) if outcome.ok else [],
                "scene_description": analysis.scene_description if outcome.ok else "",
                "recommendation": analysis.recommendation if outcome.ok else "",
                "required_observed": analysis.required_observed if outcome.ok else [],
                "discarded_entries": analysis.discarded_entries,
                "failure_code": None if outcome.ok else (outcome.failure_code or analysis.error),
                "stop_reason": outcome.stop_reason,
                "usage": outcome.usage(),
                "provider_calls": outcome.calls,
                "provider": outcome.provider,
                "model_id": outcome.model_id,
                "prompt_version": prompt_version,
                "policy_version": policy_version,
                "schema_version": detections.SCHEMA_VERSION,
                "reused_from_attempt": None,
                **text_fields,
            }
        written = await frame_store.record_result(video_id, attempt, number, fields)
        async with progress_lock:
            if outcome is not None:
                tally["calls"] += outcome.calls
                tally["calls_without_usage"] += outcome.calls_without_usage
                if outcome.usage() is not None:
                    tally["usage_reported"] = True
                    tally["input_tokens"] += outcome.input_tokens or 0
                    tally["output_tokens"] += outcome.output_tokens or 0
            if written:
                if outcome is None or outcome.ok:
                    tally["audited"] += 1
                    tally["reused"] += outcome is None
                    tally["detections"] += len(fields.get("detections") or [])
                else:
                    tally["failed"] += 1
                    code = outcome.failure_code or "UNKNOWN"
                    failure_codes[code] = failure_codes.get(code, 0) + 1
                    if outcome.retryable:
                        tally["retryable_failures"] += 1
            await video_repo.record_progress(
                video_id, claim_id=claim_id,
                frames_audited=tally["audited"], frames_failed=tally["failed"],
                frames_reused=tally["reused"],
            )
        return fields

    async def _repeat_of_earlier(number: int, data: bytes) -> dict | None:
        """The earlier frame's result when this one shows the same picture:
        byte-identical, or visually unchanged AND carrying the same text."""
        if number not in same_as:
            return None
        earlier, kind = same_as[number]
        source = await results[earlier]
        if not source or source.get("status") != frame_store.STATUS_AUDITED:
            return None
        if kind == "near_identical":
            text = await _read_text(data, video_id, number)
            if (text["ocr_status"] != "read" or source.get("ocr_status") != "read"
                    or _lines(text) != _lines(source)):
                return None
        return {**source, "usage": None, "provider_calls": 0,
                "duplicate_of_frame": earlier, "duplicate_kind": kind}

    pending = [r for r in await frame_store.attempt_frames(video_id, attempt)
               if r.get("status") == frame_store.STATUS_PENDING]
    try:
        await asyncio.gather(*(analyse(row) for row in pending))
    except Exception:
        logger.exception("Analysis stage failed for %s", video_id)
        if monitor.stop.is_set():
            return await _stopped(record, claim_id, monitor) or failed
        return await _retry_or_fail(record, claim_id, attempt,
                                    "The analysis store was unavailable.", stage="analysis")

    usage_fields = {
        "usage": {
            "provider_calls": tally["calls"],
            "calls_without_usage": tally["calls_without_usage"],
            "input_tokens": tally["input_tokens"] if tally["usage_reported"] else None,
            "output_tokens": tally["output_tokens"] if tally["usage_reported"] else None,
            "reused_frames": tally["reused"],
        },
        "frames_audited": tally["audited"],
        "frames_failed": tally["failed"],
        "frames_reused": tally["reused"],
        "detections_recorded": tally["detections"],
        "prompt_version": prompt_version,
        "policy_version": policy_version,
    }
    if monitor.stop.is_set():
        # Usage first (fenced, while the claim still holds): those calls were
        # billed even though nothing from this attempt will be published.
        await video_repo.record_progress(video_id, claim_id=claim_id, **usage_fields)
        return await _stopped(record, claim_id, monitor)

    # --- decide -------------------------------------------------------------
    counts = await frame_store.attempt_counts(video_id, attempt)
    if counts["failed"]:
        summary = (f"{counts['failed']} of {counts['total']} frames could not be analysed."
                   + recovery_hint(failure_codes))
        if counts["failed"] == tally["retryable_failures"] and attempt < MAX_ATTEMPTS:
            await video_repo.record_progress(video_id, claim_id=claim_id, **usage_fields)
            return await _retry_or_fail(record, claim_id, attempt, summary, stage="analysis")
        await _terminal(record, claim_id, JobState.FAILED, summary, stage="analysis",
                        fields=usage_fields)
        return {**failed, **usage_fields}
    if counts["total"] != len(frames) or counts["pending"] or counts["audited"] != len(frames):
        await _terminal(record, claim_id, JobState.FAILED,
                        "Not every frame was analysed.", stage="analysis", fields=usage_fields)
        return {**failed, **usage_fields}

    # --- per-rule outcomes of the pinned policy ---------------------------
    import media_text

    rows = await frame_store.attempt_frames(video_id, attempt)
    on_screen_text = (media_text.summarize_text(rows) if media_text.ocr_enabled()
                      else None)
    policy_summary = None
    if policy is not None:
        policy_summary = {
            "policy_id": policy.policy_id, "version": policy.version, "name": policy.name,
            "content_sha256": policy.content_sha256,
            "rules": [{k: r.get(k) for k in ("rule_id", "kind", "title", "category",
                                            "severity", "check", "value", "description",
                                            "phrases", "phrase_mode", "allowed_phrases")}
                      for r in version_doc["rules"]],
            "rule_checks": brand_policy.evaluate(version_doc["rules"], media.as_fields(), rows,
                                                 transcript, on_screen_text,
                                                 incomplete=(
                                                     "The end of the video was not examined: it has "
                                                     "more frames than one analysis covers."
                                                     if truncated else None)),
        }
        await _attach_guidance(policy_summary, owner, record.get("project_id"))

    # --- publish (the ONLY write that changes what a client is shown) ---------
    previous = record.get("published_attempt")
    try:
        await video_repo.transition(
            video_id, JobState.COMPLETED, expected=JobState.ANALYZING, claim_id=claim_id,
            fields={
                **usage_fields, "published_attempt": attempt, "stage_detail": None,
                # Cleared once superseded attempts are deleted; if this worker
                # dies first, the recovery sweep finishes the job.
                "cleanup_pending": True,
                "published_at": datetime.now(timezone.utc),
                # Frozen provenance of the result being shown. A later attempt
                # rewrites the job fields while it runs; this does not move
                # until that attempt is itself published.
                "published": {
                    "attempt": attempt,
                    "published_at": datetime.now(timezone.utc),
                    "provider": provider.name,
                    "model_id": provider.model_id,
                    "prompt_version": prompt_version,
                    "policy_version": policy_version,
                    "schema_version": detections.SCHEMA_VERSION,
                    "frames_analyzed": counts["audited"],
                    "frames_reused": tally["reused"],
                    "frames_truncated": truncated,
                    "sample_fps": config.load_frame_sample_fps(),
                    "duration_seconds": round(media.duration_seconds, 3),
                    "detections": tally["detections"],
                    "usage": usage_fields["usage"],
                    "policy": policy_summary,
                    "brand_names": list(brand_names),
                    "sampling": {"scene_cuts": cuts, "profile": config.load_sampling_profile(),
                                 **extractor.coverage(frames, media.duration_seconds),
                                 "text_probe": probing,
                                 "samples": [{"timestamp": f.timestamp, "reason": f.reason}
                                             for f in frames]},
                    "audio": audio,
                    "transcript": transcript,
                    "on_screen_text": on_screen_text,
                },
            },
        )
    except ClaimLost:
        return {"video_id": video_id, "skipped": True, "reason": "claim_lost"}
    except Exception:
        logger.exception("Could not record completion for %s", video_id)
        await _terminal(record, claim_id, JobState.FAILED, "Results could not be saved.",
                        stage="persistence", fields=usage_fields)
        return {**failed, **usage_fields}

    await job_slots.release(owner, video_id)
    await clean_superseded(video_id, attempt)
    logger.info("Published attempt %d of %s (previous %s): %d frame(s), %d reused",
                attempt, video_id, previous, len(frames), tally["reused"])
    return {"video_id": video_id, "state": JobState.COMPLETED.value, **usage_fields}


RECOVERY_HINTS = {
    "OLLAMA_UNREACHABLE": "The local model runtime (Ollama) was not reachable. Start Ollama, then retry.",
    "MODEL_NOT_FOUND": "The local model is not installed. Run `ollama pull qwen3.5:4b`, then retry.",
    "LOCAL_MODEL_TIMEOUT": ("The local model took too long; the machine may be busy or short of "
                            "memory. Close other heavy applications, then retry."),
    "OLLAMA_HTTP_500": ("The local model runtime failed, often for lack of memory. Close other "
                        "heavy applications, then retry."),
}


def recovery_hint(codes: dict[str, int]) -> str:
    """One actionable sentence for the most common resource failure (ADR 0028)."""
    known = [c for c in sorted(codes, key=codes.get, reverse=True) if c in RECOVERY_HINTS]
    return f" {RECOVERY_HINTS[known[0]]}" if known else ""


async def _ensure_playback(record: dict, media, fetched, work_dir) -> dict | None:
    """A browser-compatible copy when the original is not one (ADR 0027).

    Returns the `playback` field to store, or None when nothing changes (the
    original plays, or a verified copy of this exact source already exists).
    Never fails the analysis: a failed copy is recorded as such.
    """
    import aws_resources
    import playback
    import source_store

    reason = playback.incompatibility(record.get("extension"), media.as_fields())
    if reason is None:
        return None if not record.get("playback") else {"status": "original"}
    existing = record.get("playback") or {}
    if existing.get("status") == "derivative" and existing.get("source_sha256") == fetched.sha256:
        return None
    out = work_dir / playback.PLAYBACK_NAME
    try:
        await asyncio.to_thread(playback.transcode, fetched.path, str(out),
                                has_audio=media.has_audio,
                                timeout=max(120.0, media.duration_seconds * 4))
        fields = await asyncio.to_thread(playback.verify, str(out), media.duration_seconds,
                                         has_audio=media.has_audio)
        key = f"{source_store.expected_key_prefix(record['video_id'])}{playback.PLAYBACK_NAME}"
        bucket = aws_resources.media_bucket()

        def _upload():
            with out.open("rb") as handle:
                put = source_store.s3_client().put_object(
                    Bucket=bucket, Key=key, Body=handle, ContentType="video/mp4",
                    ServerSideEncryption="AES256")
            return put

        put = await asyncio.to_thread(_upload)
    except Exception as exc:  # noqa: BLE001 - supplementary; never fails analysis
        logger.warning("No playback copy for %s (%s)", record["video_id"], type(exc).__name__)
        return {"status": "failed", "reason": reason}
    finally:
        out.unlink(missing_ok=True)
    return {"status": "derivative", "reason": reason, "s3_bucket": bucket, "s3_key": key,
            "s3_etag": put.get("ETag"), "s3_version_id": put.get("VersionId"),
            "source_sha256": fetched.sha256, "codec": "h264/aac",
            "duration_seconds": fields["duration_seconds"]}


async def _transcribe(media, path, video_id: str) -> dict:
    """The local English transcript (ADR 0020) - supplementary, never a failure.

    Always returns a status, so "no speech recognised", "no audio track",
    "transcription off" and "transcription failed" stay distinguishable.
    """
    import media_text

    empty = {"model": None, "language": None, "segments": [], "truncated": False}
    if not media.has_audio:
        return {"status": "no_audio", **empty}
    if not media_text.transcription_enabled():
        return {"status": "disabled", **empty}
    try:
        result = await asyncio.to_thread(
            media_text.transcribe, path,
            timeout=config_module().load_ffprobe_timeout_seconds() * 4)
    except (media_text.MediaTextError, media_text.MediaTextUnavailable):
        logger.warning("Speech could not be transcribed for %s", video_id)
        return {"status": "failed", **empty}
    return {"status": "transcribed", **result}


async def _read_text(data: bytes, video_id: str, frame_number: int) -> dict:
    """Recognised on-screen text for one frame (ADR 0020); never fails the frame."""
    import media_text

    if not media_text.ocr_enabled():
        return {"ocr_status": "disabled", "ocr_text": [], "ocr_engine": None}
    try:
        lines = await asyncio.to_thread(media_text.recognize_text, data)
    except (media_text.MediaTextError, media_text.MediaTextUnavailable):
        logger.warning("Text recognition failed on frame %d of %s", frame_number, video_id)
        return {"ocr_status": "failed", "ocr_text": [], "ocr_engine": media_text.OCR_ENGINE_ID}
    return {"ocr_status": "read", "ocr_text": lines, "ocr_engine": media_text.OCR_ENGINE_ID}


GUIDANCE_PER_RULE = 2


async def _attach_guidance(summary: dict, owner: str, project_id: str | None) -> None:
    """Cite the project's indexed guideline passages for each rule (Phase 5).

    Retrieval only - no model call - with the rule's own title and
    description as the query, inside the owner's project. A rule with no
    passage above the relevance threshold gets none (never a weak match), and
    a retrieval failure marks the result `guidance_unavailable` rather than
    failing an analysis that is otherwise complete.
    """
    summary["guidance_unavailable"] = False
    if not project_id:
        return
    try:
        import document_routes

        rules = {r["rule_id"]: r for r in summary["rules"]}
        for check in summary["rule_checks"]:
            rule = rules.get(check["rule_id"]) or {}
            text = " ".join(filter(None, (rule.get("title"), rule.get("description"))))
            hits = await document_routes.search(owner, project_id, text, GUIDANCE_PER_RULE)
            check["evidence"] = [
                {k: h.get(k) for k in ("document_id", "filename", "version", "page", "start",
                                       "end", "text", "score", "excerpt")} for h in hits]
    except Exception:
        logger.warning("Guideline retrieval failed; publishing without citations")
        summary["guidance_unavailable"] = True
        for check in summary["rule_checks"]:
            check.pop("evidence", None)


async def clean_superseded(video_id: str, published_attempt: int) -> bool:
    """Delete rows and images of attempts OLDER than the published one.

    Newer unpublished attempts are kept: a later retry may reuse their frames.
    Idempotent; clears `cleanup_pending` only when it succeeded.
    """
    from db import get_database

    try:
        victims = await frame_store.delete_attempts_before(video_id, published_attempt)
        await asyncio.to_thread(_delete_frames, victims)
        database = await get_database()
        await database["videos"].update_one(
            {"video_id": video_id, "published_attempt": published_attempt},
            {"$set": {"cleanup_pending": False}})
        return True
    except Exception:
        # Superseded rows are invisible (unpublished); the sweep retries.
        logger.warning("Could not clean superseded attempts of %s", video_id)
        return False


async def sweep_superseded(limit: int = 25) -> int:
    """Finish cleanups a worker died before doing (recovery sweep)."""
    from db import get_database

    database = await get_database()
    done = 0
    cursor = database["videos"].find(
        {"cleanup_pending": True, "status": {"$nin": [s.value for s in JobState if s.is_active]}}
    ).limit(limit)
    async for record in cursor:
        if record.get("published_attempt") is not None and await clean_superseded(
                record["video_id"], int(record["published_attempt"])):
            done += 1
    return done


def config_module():
    import config

    return config


def _detection_doc(detection) -> dict:
    doc = {
        "category": detection.category,
        "category_key": detection.category_key,
        "description": detection.description,
    }
    if detection.risk_level is not None:
        doc["risk_level"] = detection.risk_level
    if detection.confidence is not None:
        doc["confidence"] = float(detection.confidence)
    if detection.bounding_box is not None:
        doc["bounding_box"] = [float(v) for v in detection.bounding_box]
    if detection.rule_id is not None:
        doc["rule_id"] = detection.rule_id
    if detection.second_look is not None:
        doc["second_look"] = dict(detection.second_look)
    if detection.observed_name:
        doc["observed_name"] = detection.observed_name
    return doc


# Two frames show "the same picture" when no 8x8 block differs by more than
# this many grey levels on average. Measured on a real advert: a held end card
# re-encoded by H.264 stays at or below 18; the smallest real change (one
# small moving element) reached 67. Identical recognised text is also needed.
NEAR_IDENTICAL_BLOCK_DIFF = 20.0


def frame_repeats(frames: dict[int, bytes]) -> dict[int, tuple[int, str]]:
    """frame -> (earlier frame showing the same picture, "identical" | "near_identical").

    A near-identical frame is compared with the frame that was ANALYSED, not
    with its neighbour, so slow change cannot accumulate unnoticed."""
    import cv2
    import numpy as np

    out: dict[int, tuple[int, str]] = {}
    by_hash: dict[str, int] = {}
    kept, kept_grey = None, None
    for number in sorted(frames):
        digest = hashlib.sha256(frames[number]).hexdigest()
        if digest in by_hash:
            out[number] = (by_hash[digest], "identical")
            continue
        by_hash[digest] = number
        grey = cv2.imdecode(np.frombuffer(frames[number], np.uint8), cv2.IMREAD_GRAYSCALE)
        if grey is not None and kept_grey is not None and grey.shape == kept_grey.shape:
            diff = cv2.absdiff(grey, kept_grey).astype(np.float32)
            h, w = diff.shape
            blocks = cv2.resize(diff, (max(1, w // 8), max(1, h // 8)), interpolation=cv2.INTER_AREA)
            if float(blocks.max()) <= NEAR_IDENTICAL_BLOCK_DIFF:
                out[number] = (kept, "near_identical")
                continue
        kept, kept_grey = number, grey
    return out


# Bounds on the look between samples (ADR 0033): recognition takes about 0.7 s
# a frame here, and every added frame is one more model call.
MAX_PROBE_READS = 120
MAX_TEXT_FRAMES = 20


def _reads_text() -> bool:
    import media_text

    return media_text.ocr_enabled()


def add_brief_text(path, frames: list, phrases: list[str], out: Path, *, duration: float,
                   should_stop=None) -> tuple[list, dict]:
    """Add frames where a listed word was read that neither neighbouring sample
    shows, so a claim on screen for less than a sampling interval is analysed.

    A picture that did not change is not read again. Returns the frames in time
    order and what was looked at; `complete` is False when the bound stopped it.
    """
    import config
    import extractor
    import media_text
    import text_evidence

    fps = config.load_text_probe_fps()
    probes = extractor.probe_frames(
        path, out, fps=fps, edge=config.load_frame_max_edge(), duration=duration,
        limit=int(duration * fps) + 1, timeout=config.load_ffmpeg_timeout_seconds(),
        should_stop=should_stop)
    sampled = {f.timestamp for f in frames}
    line = sorted([*frames, *(p for p in probes if p.timestamp not in sampled)],
                  key=lambda f: f.timestamp)
    same_as = frame_repeats({i: Path(f.path).read_bytes() for i, f in enumerate(line)})
    read: dict[int, frozenset] = {}

    def words(i: int) -> frozenset:
        i = same_as[i][0] if i in same_as else i
        if i not in read:
            if should_stop is not None and should_stop():
                raise extractor.ExtractionStopped("Stopped.")
            try:
                lines = media_text.recognize_text(Path(line[i].path).read_bytes())
            except (media_text.MediaTextError, media_text.MediaTextUnavailable):
                lines = []
            read[i] = frozenset(p for p in phrases
                                if any(h["match"] == "exact" for h in text_evidence.find(p, lines)))
        return read[i]

    samples = [i for i, f in enumerate(line) if f.timestamp in sampled]
    room = min(MAX_TEXT_FRAMES, config.load_max_frames_per_video() - len(frames))
    found, complete = [], True
    for i, frame in enumerate(line):
        if frame.timestamp in sampled:
            continue
        if len(read) >= MAX_PROBE_READS or len(found) >= room:
            complete = False
            break
        shown = words(i)
        if shown:
            around = [words(max((s for s in samples if s < i), default=i)),
                      words(min((s for s in samples if s > i), default=i))]
            if i > samples[-1]:
                around.pop()
            if any(all(p not in w for w in around) for p in shown):
                found.append(frame)
    merged = sorted([*frames, *found], key=lambda f: f.timestamp)
    return ([replace(f, frame_number=n) for n, f in enumerate(merged)],
            {"fps": fps, "complete": complete})


def _lines(text_fields: dict) -> list[str]:
    import media_text

    return sorted(" ".join(media_text.normalize_words(x["text"]))
                  for x in text_fields.get("ocr_text") or [])


def _put_frame(bucket: str, key: str, data: bytes) -> None:
    import source_store

    source_store.s3_client().put_object(
        Bucket=bucket, Key=key, Body=data, ContentType="image/jpeg",
        ServerSideEncryption="AES256",
    )


def _get_frame(bucket: str, key: str) -> bytes:
    import source_store

    return source_store.s3_client().get_object(Bucket=bucket, Key=key)["Body"].read()


def _delete_frames(victims: list[dict]) -> None:
    import source_store

    for victim in victims:
        source_store.delete_key(victim.get("s3_bucket"), victim.get("s3_key"))


def retry_delay_seconds(attempt: int) -> int:
    """Exponential backoff before a retried attempt may run, capped."""
    from config import get_settings

    settings = get_settings()
    base = settings.retry_backoff_seconds
    if base <= 0:
        return 0
    return int(min(base * (2 ** max(0, attempt - 1)), settings.retry_backoff_cap_seconds))


async def _retry_or_fail(record, claim_id, attempt, summary, *, stage) -> dict:
    """Requeue after a RETRYABLE failure (keeping the job slot), or fail."""
    video_id = record["video_id"]
    if attempt >= MAX_ATTEMPTS:
        await _terminal(record, claim_id, JobState.FAILED, f"{summary} No attempts remain.",
                        stage=stage)
        return {"video_id": video_id, "state": JobState.FAILED.value}
    delay = retry_delay_seconds(attempt)
    updated = await video_repo.schedule_retry(
        video_id, claim_id=claim_id, delay_seconds=delay, summary=summary
    )
    if updated is None:
        return {"video_id": video_id, "skipped": True, "reason": "claim_lost"}
    return {"video_id": video_id, "state": JobState.QUEUED.value,
            "retry_scheduled": True, "retry_in_seconds": delay}


async def _terminal(record, claim_id, target: JobState, summary: str, *, stage: str,
                    fields: dict | None = None) -> None:
    """Persist FAILED or CANCELLED (fenced) and free the job slot."""
    video_id = record["video_id"]
    payload = {"error_summary": summary, "failed_stage": stage, "stage_detail": None}
    if fields:
        payload.update(fields)
    try:
        await video_repo.transition(video_id, target, claim_id=claim_id, fields=payload)
        logger.warning("Job %s ended %s during %s: %s", video_id, target.value, stage, summary)
    except ClaimLost:
        logger.warning("Not recording %s for %s: the lease was taken over", target.value, video_id)
        return
    except Exception:
        logger.exception("Could not record %s for %s; recovery will pick it up",
                         target.value, video_id)
        return
    try:
        await job_slots.release(record.get("owner"), video_id)
    except Exception:
        logger.warning("Could not release the job slot for %s; it will be reconciled", video_id)


# ---------------------------------------------------------------------------
# Recovery
# ---------------------------------------------------------------------------

async def recover_abandoned_jobs(dispatch=None, *, limit: int = MAX_RECOVERIES_PER_SWEEP) -> dict:
    """Return lapsed-lease jobs to the queue (or fail them when out of attempts).

    Never touches a terminal job or a live lease. Idempotent.
    """
    counts = {"scanned": 0, "requeued": 0, "failed": 0, "skipped": 0}
    try:
        abandoned = await video_repo.find_expired_leases()
    except Exception:
        logger.exception("Recovery sweep could not enumerate abandoned jobs")
        return counts
    counts["scanned"] = len(abandoned)

    for record in abandoned[:limit]:
        video_id = record.get("video_id")
        if coerce(record.get("status")) is JobState.QUEUED:
            # A queued job with no lease is simply waiting; the worker's poll
            # claims it. There is nothing to reclaim.
            counts["skipped"] += 1
            continue
        try:
            updated = await video_repo.reclaim(record)
        except Exception:
            logger.exception("Could not reclaim job %s", video_id)
            counts["skipped"] += 1
            continue
        if updated is None:
            counts["skipped"] += 1
            continue
        if coerce(updated.get("status")) is JobState.FAILED:
            counts["failed"] += 1
            await job_slots.release(updated.get("owner"), video_id)
            continue
        counts["requeued"] += 1
        if dispatch is not None:
            try:
                dispatch(video_id)
            except Exception:
                logger.exception("Could not dispatch recovered job %s", video_id)

    if counts["scanned"]:
        logger.info("Recovery sweep: %s", counts)
    return counts


async def find_stuck_jobs(older_than: timedelta = STUCK_AFTER) -> list[dict]:
    """Operator report: non-terminal jobs with no update for `older_than`."""
    cutoff = datetime.now(timezone.utc) - older_than
    collection = await video_repo._collection()  # noqa: SLF001 - same package
    stuck = []
    cursor = collection.find({"status": {"$in": [s.value for s in (
        JobState.QUEUED, JobState.EXTRACTING, JobState.ANALYZING)]}})
    async for record in cursor:
        updated = record.get("updated_at")
        if updated is None:
            stuck.append(record)
            continue
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        if updated < cutoff:
            stuck.append(record)
    return stuck


__all__ = (
    "AlreadyRunning",
    "MAX_RECOVERIES_PER_SWEEP",
    "PipelineError",
    "ProjectArchived",
    "QuotaExceeded",
    "RetryLimitReached",
    "STUCK_AFTER",
    "UploadNotComplete",
    "cancel",
    "find_stuck_jobs",
    "frame_fingerprint",
    "recover_abandoned_jobs",
    "run_job",
    "run_job_async",
    "submit",
)


def _local_prompt_revision() -> str:
    import analysis_provider

    return analysis_provider.LOCAL_PROMPT_REVISION
