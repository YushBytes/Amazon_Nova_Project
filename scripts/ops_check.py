"""One health check of a running NovaFlow stack, for a person or a scheduler.

    python scripts/ops_check.py                         # local stack
    python scripts/ops_check.py --json --backups DIR    # for a monitor
    python scripts/ops_check.py --api http://localhost:8080/api --project novaflow-demo

Exit code 0 = healthy, 1 = warnings, 2 = something is down. Reads only: it
changes nothing, sends nothing anywhere and prints no id, name or secret.
Alerting is whatever runs it (Task Scheduler, cron, an uptime service).
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from backup import BackupError, backups, container, docker

OK, WARN, DOWN = "ok", "warn", "down"
RECENT = """const since=new Date(Date.now()-864e5), v=db.videos;
print(JSON.stringify({finished:v.countDocuments({status:"completed",updated_at:{$gte:since}}),
failed:v.countDocuments({status:"failed",updated_at:{$gte:since}}),
retried:v.countDocuments({attempt:{$gte:2},updated_at:{$gte:since}}),
oldest_queued:(v.find({status:"queued"}).sort({updated_at:1}).limit(1).toArray()[0]||{}).updated_at||null}))"""


def get(url: str, timeout: float = 10) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.loads(error.read() or b"{}")
        except ValueError:
            return error.code, {}
    except (OSError, ValueError):
        return 0, {}


def available_memory_gb() -> float | None:
    if os.name == "nt":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                        *[(n, ctypes.c_ulonglong) for n in ("total", "available", "total_page", "page",
                                                            "total_virtual", "virtual", "extended")]]
        status = Status(length=ctypes.sizeof(Status))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return status.available / 1e9
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024 / 1e9
    except OSError:
        pass
    return None


def judge_api(live: int, ready: int, checks: list[dict]) -> tuple[str, str]:
    if live != 200:
        return DOWN, "the API does not answer"
    bad = [c["name"] for c in checks if not c.get("ok")]
    return (OK, "live and ready") if ready == 200 and not bad else (DOWN, f"not ready: {', '.join(bad) or ready}")


def judge_worker(body: dict) -> tuple[str, str]:
    if "live_workers" not in body:
        return DOWN, "the queue could not be read"
    if not body["live_workers"]:
        return DOWN, "no worker has reported in"
    if body.get("abandoned"):
        return WARN, f"{body['abandoned']} job(s) lost their worker; recovery should requeue them within a minute"
    return OK, f"{body['live_workers']} live, {body.get('active', 0)} job(s) running"


def judge_queue(recent: dict, queued: int, now: datetime, max_wait: float) -> tuple[str, str]:
    oldest = recent.get("oldest_queued")
    waited = ((now - datetime.fromisoformat(oldest.replace("Z", "+00:00"))).total_seconds() / 60
              if oldest else 0)
    text = f"{queued} waiting" + (f", the oldest for {waited:.0f} min" if oldest else "")
    return (WARN if waited > max_wait else OK), text


def judge_failures(recent: dict) -> tuple[str, str]:
    failed, finished = recent["failed"], recent["finished"]
    text = f"last 24 h: {finished} finished, {failed} failed, {recent['retried']} needed a retry"
    return (WARN if failed and failed >= finished else OK), text


def judge_model(status: int, body: dict, model: str) -> tuple[str, str]:
    if status != 200:
        return DOWN, "Ollama does not answer: analyses will fail"
    names = {m.get("name") for m in body.get("models", [])}
    return (OK, f"{model} installed") if model in names else (DOWN, f"{model} is not installed")


def floor(value: float | None, low: float, what: str) -> tuple[str, str]:
    if value is None:
        return WARN, f"{what} could not be measured"
    return (WARN if value < low else OK), f"{value:.1f} GB free"


def judge_backup(root: Path, now: datetime, max_days: float) -> tuple[str, str]:
    found = backups(root) if root.is_dir() else []
    if not found:
        return WARN, "no backup found"
    made = datetime.strptime(found[-1].name.rsplit("-", 1)[1], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    age = (now - made).total_seconds() / 86400
    return (WARN if age > max_days else OK), f"latest is {age:.1f} day(s) old, {len(found)} kept"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--project", default="novaflow")
    parser.add_argument("--ollama", default="http://localhost:11434")
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--backups", type=Path, help="folder used by scripts/backup.py")
    parser.add_argument("--max-backup-days", type=float, default=2)
    parser.add_argument("--max-wait-minutes", type=float, default=30)
    parser.add_argument("--min-disk-gb", type=float, default=5)
    parser.add_argument("--min-memory-gb", type=float, default=1.5)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)

    live, _ = get(f"{args.api}/health/live")
    ready, ready_body = get(f"{args.api}/health/ready")
    _, worker = get(f"{args.api}/health/worker")
    results = {"api": judge_api(live, ready, ready_body.get("checks", [])), "worker": judge_worker(worker)}
    try:
        mongo = container(args.project, "mongo")
        if mongo is None:
            raise BackupError("not running")
        recent = json.loads(docker("exec", mongo, "mongosh", "novaflow", "--quiet", "--eval", RECENT))
        results["queue"] = judge_queue(recent, worker.get("counts", {}).get("queued", 0), now, args.max_wait_minutes)
        results["analyses"] = judge_failures(recent)
    except (BackupError, OSError, ValueError, subprocess.SubprocessError):
        results["queue"] = (WARN, f"the database of project {args.project} could not be read from here")
    results["model"] = judge_model(*get(f"{args.ollama}/api/tags"), args.model)
    results["disk"] = floor(shutil.disk_usage(Path(__file__).anchor).free / 1e9, args.min_disk_gb, "disk")
    results["memory"] = floor(available_memory_gb(), args.min_memory_gb, "memory")
    if args.backups:
        results["backup"] = judge_backup(args.backups, now, args.max_backup_days)

    levels = [level for level, _ in results.values()]
    overall = DOWN if DOWN in levels else WARN if WARN in levels else OK
    if args.json:
        print(json.dumps({"status": overall, "checked_at": now.isoformat(timespec="seconds"),
                          "checks": {k: {"status": s, "detail": d} for k, (s, d) in results.items()}}))
    else:
        for name, (level, detail) in results.items():
            print(f"{level.upper():5} {name:9} {detail}")
    return {OK: 0, WARN: 1, DOWN: 2}[overall]


if __name__ == "__main__":
    sys.exit(main())
