"""The durable analysis worker: claim a queued job, run it, repeat.

    python backend/worker.py              # run until stopped
    python backend/worker.py --once       # drain what is claimable, then exit
    python backend/worker.py --status     # print queue depth and exit

THE QUEUE IS THE JOB RECORD
---------------------------
There is deliberately no SQS, Celery or Redis. The `videos` collection is the
durable queue: `pipeline.submit()` persists `queued` before the API responds;
`video_repo.claim()` is a conditional update, so exactly one of N racing
workers wins a job; `lease_expires_at` + `claim_id` are a visibility timeout
plus a fencing token; `attempt` against MAX_ATTEMPTS is the redrive policy and
FAILED the dead letter. docs/PIPELINE_ARCHITECTURE.md compares this with a
managed queue.

ONE LONG-LIVED EVENT LOOP (upgrade Phase 3)
-------------------------------------------
Until Phase 3 every database call was its own `anyio.run(...)` - a fresh event
loop and, after the Phase 0 fix, a fresh MongoDB client per operation (defect
D-4). The worker now runs inside ONE `asyncio.run`, holds ONE client, and
awaits the database directly. Blocking work (FFmpeg, S3, Bedrock) runs in
threads under the pipeline's own timeouts, so the loop keeps renewing leases
while a job runs.

One job at a time per process, by design: extraction is CPU-bound and
analysis is billed, so concurrency belongs at the process level, where an
operator can see and cap it (`ANALYSIS_FRAME_CONCURRENCY` bounds the
parallelism inside one job).

LIVENESS
--------
Each loop iteration upserts a heartbeat into `worker_heartbeats` (an opaque
per-process id, timestamps and counters - no owner, filename or content), so
`/health/worker` can say whether a worker is actually alive instead of only
inferring it from the queue.

SHUTDOWN
--------
SIGINT/SIGTERM stop claiming new work. The current job gets
WORKER_SHUTDOWN_GRACE_SECONDS to finish; after that its task is cancelled,
which sets the job's stop event (FFmpeg is killed by its supervisor) and leaves
the lease to lapse, so recovery requeues the job. A model call already in
flight cannot be interrupted.

At-least-once, not exactly-once: an interrupted job re-runs; frames whose
validated results match exactly are reused rather than re-billed.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

# Allow `python backend/worker.py` from the repository root.
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

logger = logging.getLogger("worker")

HEARTBEAT_COLLECTION = "worker_heartbeats"
# Beat this often while a job runs; must stay well under app._HEARTBEAT_FRESH_SECONDS.
BUSY_BEAT_SECONDS = 15
# D-008 instrumentation: a non-job phase slower than this, or an event loop
# that stops turning for longer than LOOP_LAG_SECONDS, is logged. Recovery
# only runs between phases, so either delays every sweep.
SLOW_PHASE_SECONDS = 60
LOOP_LAG_SECONDS = 5


def _now() -> datetime:
    return datetime.now(timezone.utc)


class WorkerState:
    """Counts and timestamps only - safe to expose and to log."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started_at = _now()
        self.last_poll_at: datetime | None = None
        self.last_job_finished_at: datetime | None = None
        self.current_video_id: str | None = None
        self.jobs_started = 0
        self.jobs_completed = 0
        self.jobs_failed = 0
        self.jobs_skipped = 0
        self.polls = 0
        self.consecutive_poll_errors = 0
        self.stopping = False

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "started_at": self.started_at.isoformat(),
                "last_poll_at": self.last_poll_at.isoformat() if self.last_poll_at else None,
                "last_job_finished_at": (
                    self.last_job_finished_at.isoformat() if self.last_job_finished_at else None
                ),
                "current_video_id": self.current_video_id,
                "jobs_started": self.jobs_started,
                "jobs_completed": self.jobs_completed,
                "jobs_failed": self.jobs_failed,
                "jobs_skipped": self.jobs_skipped,
                "polls": self.polls,
                "consecutive_poll_errors": self.consecutive_poll_errors,
                "stopping": self.stopping,
            }

    def record_poll(self, failed: bool = False) -> None:
        with self._lock:
            self.polls += 1
            self.last_poll_at = _now()
            self.consecutive_poll_errors = self.consecutive_poll_errors + 1 if failed else 0

    def record_job_start(self, video_id: str) -> None:
        with self._lock:
            self.jobs_started += 1
            self.current_video_id = video_id

    def record_job_end(self, outcome: str) -> None:
        with self._lock:
            self.current_video_id = None
            self.last_job_finished_at = _now()
            if outcome == "completed":
                self.jobs_completed += 1
            elif outcome == "skipped":
                self.jobs_skipped += 1
            else:
                self.jobs_failed += 1

    def request_stop(self) -> None:
        with self._lock:
            self.stopping = True


class Worker:
    def __init__(self, *, poll_seconds=None, recovery_seconds=None, batch=5):
        import config

        settings = config.get_settings()
        self.poll_seconds = settings.worker_poll_seconds if poll_seconds is None else poll_seconds
        self.recovery_seconds = (
            settings.worker_recovery_seconds if recovery_seconds is None else recovery_seconds
        )
        self.shutdown_grace = settings.worker_shutdown_grace_seconds
        self.batch = batch
        self.state = WorkerState()
        self.worker_id = f"wkr_{uuid.uuid4().hex[:12]}"
        self._stop_flag = threading.Event()
        self._stop_event: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._last_recovery_at = 0.0

    # -- lifecycle ---------------------------------------------------------

    def stop(self) -> None:
        """Ask the loop to stop. Safe from a signal handler or another thread."""
        self.state.request_stop()
        self._stop_flag.set()
        if self._loop is not None and self._stop_event is not None:
            try:
                self._loop.call_soon_threadsafe(self._stop_event.set)
            except RuntimeError:
                pass  # loop already closed

    @property
    def stopping(self) -> bool:
        return self._stop_flag.is_set()

    def install_signal_handlers(self) -> None:
        def handle(signum, _frame):
            logger.info("Signal %s received; finishing the current job", signum)
            self.stop()

        for sig in (signal.SIGINT, getattr(signal, "SIGTERM", None)):
            if sig is None:
                continue
            try:
                signal.signal(sig, handle)
            except (ValueError, OSError):
                logger.debug("Could not install a handler for signal %s", sig)

    def _bind_loop(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop_event = asyncio.Event()
        if self._stop_flag.is_set():
            self._stop_event.set()

    async def _sleep(self, seconds: float) -> None:
        """Wait, but wake at once on stop."""
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    # -- the loop ----------------------------------------------------------

    async def run_forever(self) -> dict:
        self._bind_loop()
        logger.info("Worker %s up: poll=%ss recovery=%ss", self.worker_id,
                    self.poll_seconds, self.recovery_seconds or "disabled")
        lag_watch = asyncio.create_task(self._watch_loop_lag())
        while not self.stopping:
            try:
                did_work = await self.run_once()
            except Exception:
                logger.exception("Worker iteration failed; backing off")
                self.state.record_poll(failed=True)
                did_work = False
            if not did_work and not self.stopping:
                await self._sleep(self.poll_seconds)
        lag_watch.cancel()
        await self._beat()
        logger.info("Worker stopped: %s", self.state.snapshot())
        return self.state.snapshot()

    async def run_once(self) -> bool:
        """One iteration: maybe sweep, then claim and run at most one job.

        True when a job ran, so a backlog drains at processing speed.
        """
        if self._loop is None:
            self._bind_loop()
        import video_repo

        await self._timed("recovery", self._maybe_recover())
        await self._beat()
        try:
            candidates = await self._timed("queue_read", video_repo.find_queued_jobs(self.batch))
        except Exception:
            logger.exception("Could not read the job queue")
            self.state.record_poll(failed=True)
            return False
        self.state.record_poll()

        for record in candidates:
            if self.stopping:
                return False
            video_id = record.get("video_id")
            if video_id and await self._run_job(video_id):
                return True

        # Video jobs first; then one remediation reconstruction (Phase 9);
        # then one guideline document (Phase 5).
        if await self._timed("remediation", self._run_remediation()):
            return True
        if await self._timed("document", self._run_document()):
            return True
        return await self._timed("workflow", self._run_workflow())

    async def _timed(self, phase: str, awaitable):
        started = time.monotonic()
        try:
            return await awaitable
        finally:
            elapsed = time.monotonic() - started
            if elapsed > SLOW_PHASE_SECONDS:
                logger.warning("Worker phase %s took %.0fs; recovery sweeps wait for it",
                               phase, elapsed)

    async def _watch_loop_lag(self) -> None:
        while True:
            started = time.monotonic()
            await asyncio.sleep(1)
            lag = time.monotonic() - started - 1
            if lag > LOOP_LAG_SECONDS:
                logger.warning("Worker event loop was blocked for %.0fs", lag)

    async def _run_workflow(self) -> bool:
        if self.stopping:
            return False
        import agent

        try:
            return await agent.advance() is not None
        except Exception:
            logger.exception("Workflow step failed")
            return False

    async def _run_document(self) -> bool:
        if self.stopping:
            return False
        import document_ingest

        try:
            return await document_ingest.ingest_one()
        except Exception:
            logger.exception("Document ingestion failed")
            return False

    async def _beat(self) -> None:
        try:
            from db import get_database

            database = await get_database()
            snapshot = self.state.snapshot()
            await database[HEARTBEAT_COLLECTION].update_one(
                {"worker_id": self.worker_id},
                {"$set": {"worker_id": self.worker_id, "last_seen_at": _now(),
                          "busy": snapshot["current_video_id"] is not None,
                          "stopping": snapshot["stopping"],
                          "jobs_completed": snapshot["jobs_completed"],
                          "jobs_failed": snapshot["jobs_failed"],
                          "started_at": self.state.started_at}},
                upsert=True,
            )
        except Exception:
            logger.warning("Could not record the worker heartbeat")

    async def _beat_while(self, task: asyncio.Task) -> None:
        while not task.done():
            await self._beat()
            await asyncio.sleep(BUSY_BEAT_SECONDS)

    async def _run_job(self, video_id: str) -> bool:
        """Run one job. False if it could not be claimed."""
        import pipeline

        self.state.record_job_start(video_id)
        started = time.monotonic()
        task = asyncio.create_task(pipeline.run_job_async(video_id))
        # A local analysis runs for minutes; without beating during it,
        # /health/worker (60 s freshness) reported a busy worker as dead.
        beating = asyncio.create_task(self._beat_while(task))
        try:
            result = await self._await_with_grace(task)
        except asyncio.CancelledError:
            self.state.record_job_end("skipped")
            logger.warning("Job %s abandoned at shutdown; recovery will requeue it", video_id)
            return True
        except Exception:
            logger.exception("Job %s raised out of run_job_async", video_id)
            self.state.record_job_end("failed")
            return True
        finally:
            beating.cancel()

        if result.get("skipped"):
            self.state.record_job_end("skipped")
            if result.get("reason") == "not_claimable":
                return False
            logger.info("Job %s skipped: %s", video_id, result.get("reason"))
            return True
        state = result.get("state")
        self.state.record_job_end("completed" if state == "completed" else "failed")
        logger.info("Job %s finished in %.1fs with state=%s", video_id,
                    time.monotonic() - started, state)
        return True

    async def _await_with_grace(self, task: asyncio.Task):
        """Await a job; once stop is requested, allow the grace period, then cancel."""
        stop_wait = asyncio.create_task(self._stop_event.wait())
        try:
            done, _ = await asyncio.wait({task, stop_wait}, return_when=asyncio.FIRST_COMPLETED)
            if task in done:
                return task.result()
            try:
                return await asyncio.wait_for(asyncio.shield(task), timeout=self.shutdown_grace)
            except asyncio.TimeoutError:
                task.cancel()
                try:
                    await task
                except BaseException:
                    pass
                raise asyncio.CancelledError
        finally:
            stop_wait.cancel()

    async def _run_remediation(self) -> bool:
        import remediation_executor
        import remediation_repo

        if self.stopping:
            return False
        try:
            candidates = await remediation_repo.find_claimable(5)
        except Exception:
            logger.exception("Could not read the remediation queue")
            return False
        for record in candidates:
            if self.stopping:
                return False
            remediation_id, owner = record.get("remediation_id"), record.get("owner")
            if not remediation_id or not owner:
                continue
            try:
                outcome = await remediation_executor.execute(remediation_id, owner)
            except remediation_repo.RemediationConflict:
                continue
            except remediation_repo.ClaimLost:
                logger.warning("Remediation %s was reclaimed mid-execution", remediation_id)
                return True
            except Exception:
                logger.exception("Remediation %s raised out of execute", remediation_id)
                return True
            logger.info("Remediation %s finished with state=%s", remediation_id,
                        (outcome or {}).get("state"))
            return True
        return False

    async def _maybe_recover(self) -> None:
        if not self.recovery_seconds:
            return
        now = time.monotonic()
        if self._last_recovery_at and now - self._last_recovery_at < self.recovery_seconds:
            return
        self._last_recovery_at = now

        import pipeline
        import video_uploads

        try:
            counts = await pipeline.recover_abandoned_jobs()
            if counts.get("requeued") or counts.get("failed"):
                logger.info("Recovery sweep requeued jobs: %s", counts)
        except Exception:
            logger.exception("Recovery sweep failed")
        try:
            cleaned = await pipeline.sweep_superseded()
            if cleaned:
                logger.info("Finished %d superseded-attempt cleanup(s)", cleaned)
        except Exception:
            logger.exception("Superseded-attempt sweep failed")
        try:
            swept = await video_uploads.sweep()
            if any(swept.values()):
                logger.info("Upload sweep: %s", swept)
        except Exception:
            logger.exception("Upload sweep failed")
        await self._recover_remediations()

    async def _recover_remediations(self) -> None:
        """Heal the three states a crash can strand a remediation in (Phase 9)."""
        import remediation_executor
        import remediation_repo
        import verification

        try:
            reclaimed = 0
            for record in await remediation_repo.find_expired_execution_leases():
                if await remediation_repo.reclaim(record) is not None:
                    reclaimed += 1
            if reclaimed:
                logger.info("Reclaimed %d abandoned reconstruction(s)", reclaimed)
        except Exception:
            logger.exception("Remediation reclaim sweep failed")
        try:
            resumed = await remediation_executor.resume_applied()
            if resumed:
                logger.info("Resumed %d remediation(s) stranded after reconstruction", resumed)
        except Exception:
            logger.exception("Remediation resume sweep failed")
        try:
            for record in await remediation_repo.find_awaiting_verification():
                remediation_id, owner = record.get("remediation_id"), record.get("owner")
                if not remediation_id or not owner:
                    continue
                try:
                    await verification.advance(remediation_id, owner)
                except Exception:
                    logger.exception("Could not advance verification for %s", remediation_id)
        except Exception:
            logger.exception("Verification sweep failed")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

async def _print_status() -> int:
    import video_repo

    counts = await video_repo.count_by_state()
    stuck = await video_repo.find_expired_leases()
    print("Job counts by state:")
    for state, count in counts.items():
        print(f"  {state:<12} {count}")
    print(f"Abandoned (lease lapsed): {len(stuck)}")
    if stuck:
        print("Run `python backend/recover_jobs.py --apply` to requeue them,")
        print("or start a worker - it sweeps on its own interval.")
    return 0


async def _main(args) -> int:
    import db

    try:
        if args.status:
            return await _print_status()
        worker = Worker(poll_seconds=args.poll_seconds, recovery_seconds=args.recovery_seconds)
        worker.install_signal_handlers()
        if args.once:
            worker._bind_loop()
            drained = 0
            while drained < 1000 and await worker.run_once():
                drained += 1
            print(f"Processed {drained} job(s). {worker.state.snapshot()}")
            return 0
        await worker.run_forever()
        return 0
    finally:
        await db.close_database()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Claim and run queued NovaFlow analysis jobs.")
    parser.add_argument("--once", action="store_true",
                        help="drain currently claimable jobs, then exit")
    parser.add_argument("--status", action="store_true",
                        help="print queue depth and abandoned-job count, then exit")
    parser.add_argument("--poll-seconds", type=int, default=None)
    parser.add_argument("--recovery-seconds", type=int, default=None)
    args = parser.parse_args(argv)

    from observability import configure_logging

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    configure_logging()

    if not (os.getenv("MONGODB_URL") or "").strip():
        print("MONGODB_URL is not set. The job queue lives in MongoDB; point it at "
              "the database this deployment uses before starting a worker.", file=sys.stderr)
        return 2
    try:
        import config

        config.get_settings()
    except Exception as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    return asyncio.run(_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
