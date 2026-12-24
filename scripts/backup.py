"""Back up and restore a NovaFlow Compose stack: database AND stored media.

    python scripts/backup.py create  DIR [--project novaflow] [--keep 7]
    python scripts/backup.py verify  DIR/<backup>
    python scripts/backup.py restore DIR/<backup> --project NEW_NAME
    python scripts/backup.py list    DIR

`create` stops the containers that write (seconds to a minute), so the
database and the media describe the same moment, then starts exactly those
again. `restore` only fills volumes that do not exist yet and refuses
otherwise: it can never overwrite data. `--keep N` deletes older backups made
by this script in DIR, and only after the new one has been verified.

Not included, on purpose: `.env`. Media is encrypted with NOVAFLOW_S3_SSE_KEY
from that file; without it a media backup CANNOT be read. Keep a private copy.
Needs only Docker and Python's standard library.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

IMAGE = "mongo:7"     # already part of the stack; has mongodump and tar
WRITERS = ("frontend", "api", "worker", "s3")
NAME = re.compile(r"^novaflow-backup-\d{8}T\d{6}Z$")
FILES = ("mongo.archive.gz", "s3-data.tar.gz")
COUNTS = ("const o={};db.getCollectionNames().sort().forEach(c=>o[c]=db[c].countDocuments());"
          "print(JSON.stringify(o))")


class BackupError(RuntimeError):
    pass


def docker(*args: str, stdin=None, stdout=None) -> str:
    done = subprocess.run(["docker", *args], stdin=stdin, stdout=stdout or subprocess.PIPE,
                          stderr=subprocess.PIPE)
    if done.returncode:
        raise BackupError(f"docker {args[0]} failed: {done.stderr.decode(errors='replace').strip()[-300:]}")
    return "" if stdout else done.stdout.decode(errors="replace").strip()


def container(project: str, service: str, running: bool = True) -> str | None:
    found = docker("ps", *([] if running else ["-a"]), "-q",
                   "--filter", f"label=com.docker.compose.project={project}",
                   "--filter", f"label=com.docker.compose.service={service}")
    return found.splitlines()[0] if found else None


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def counts(mongo: str) -> dict:
    return json.loads(docker("exec", mongo, "mongosh", "novaflow", "--quiet", "--eval", COUNTS))


def create(root: Path, project: str, keep: int | None) -> Path:
    mongo = container(project, "mongo")
    if mongo is None:
        raise BackupError(f"the {project} database is not running; start the stack first")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    partial, final = root / f".partial-{stamp}", root / f"novaflow-backup-{stamp}"
    partial.mkdir(parents=True)
    stopped = [c for c in (container(project, s) for s in WRITERS) if c]
    began = time.monotonic()
    try:
        if stopped:
            docker("stop", "-t", "40", *stopped)
        with (partial / FILES[0]).open("wb") as out:
            docker("exec", mongo, "mongodump", "--db", "novaflow", "--archive", "--gzip", "--quiet", stdout=out)
        with (partial / FILES[1]).open("wb") as out:
            docker("run", "--rm", "-v", f"{project}_s3-data:/copy:ro", "--entrypoint", "tar", IMAGE,
                   "czf", "-", "-C", "/copy", ".", stdout=out)
        documents = counts(mongo)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    finally:
        if stopped:  # storage first, then what depends on it
            docker("start", *reversed(stopped))
    (partial / "manifest.json").write_text(json.dumps({
        "created_at": stamp, "project": project, "documents": documents,
        "paused_seconds": round(time.monotonic() - began, 1),
        "files": {f: {"sha256": sha256(partial / f), "bytes": (partial / f).stat().st_size} for f in FILES},
    }, indent=1), encoding="utf-8")
    partial.rename(final)
    verify(final)
    if keep:
        for old in backups(root)[:-keep]:
            shutil.rmtree(old)
            print(f"removed {old.name} (keeping {keep})")
    return final


def backups(root: Path) -> list[Path]:
    """Complete backups made by this script, oldest first. Nothing else."""
    return sorted(p for p in root.iterdir()
                  if p.is_dir() and NAME.match(p.name) and (p / "manifest.json").is_file())


def verify(path: Path) -> dict:
    """Checksums match and both archives can be read to the end."""
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    for name in FILES:
        file = path / name
        if not file.is_file() or sha256(file) != manifest["files"][name]["sha256"]:
            raise BackupError(f"{name} is missing or damaged")
    try:
        with gzip.open(path / FILES[1]) as archive:
            while archive.read(1 << 20):
                pass
    except (OSError, EOFError) as exc:
        raise BackupError(f"{FILES[1]} cannot be read") from exc
    return manifest


def restore(path: Path, project: str) -> dict:
    manifest = verify(path)
    volumes = [f"{project}_mongo-data", f"{project}_s3-data"]
    existing = set(docker("volume", "ls", "-q").splitlines())
    if taken := [v for v in volumes if v in existing]:
        raise BackupError(f"refusing to touch existing data: {', '.join(taken)}. Restore under another "
                          "--project name")
    name = f"{project}-restore"
    try:
        for volume, short in zip(volumes, ("mongo-data", "s3-data")):
            docker("volume", "create", "--label", f"com.docker.compose.project={project}",
                   "--label", f"com.docker.compose.volume={short}", volume)
        with (path / FILES[1]).open("rb") as archive:
            docker("run", "--rm", "-i", "-v", f"{volumes[1]}:/copy", "--entrypoint", "tar", IMAGE,
                   "xzf", "-", "-C", "/copy", stdin=archive)
        docker("run", "-d", "--name", name, "-v", f"{volumes[0]}:/data/db", IMAGE)
        for _ in range(60):
            try:
                docker("exec", name, "mongosh", "--quiet", "--eval", "db.adminCommand('ping').ok")
                break
            except BackupError:
                time.sleep(1)
        with (path / FILES[0]).open("rb") as archive:
            docker("exec", "-i", name, "mongorestore", "--archive", "--gzip", "--quiet", stdin=archive)
        restored = counts(name)
        docker("stop", "-t", "30", name)
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
    if restored != manifest["documents"]:
        raise BackupError(f"restored counts differ: {restored} != {manifest['documents']}")
    return restored


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("create", "verify", "restore", "list"):
        command = sub.add_parser(name)
        command.add_argument("path", type=Path)
        if name in ("create", "restore"):
            command.add_argument("--project", default="novaflow" if name == "create" else None,
                                 required=name == "restore")
        if name == "create":
            command.add_argument("--keep", type=int)
    args = parser.parse_args(argv)
    if getattr(args, "keep", None) is not None and args.keep < 1:
        parser.error("--keep must be at least 1")
    try:
        if args.command == "create":
            args.path.mkdir(parents=True, exist_ok=True)
            made = create(args.path.resolve(), args.project, args.keep)
            size = sum(f.stat().st_size for f in made.iterdir()) / 1e6
            print(f"{made}  ({size:.1f} MB, verified)")
        elif args.command == "verify":
            print(f"ok: {sum(verify(args.path)['documents'].values())} documents, checksums match")
        elif args.command == "restore":
            print(f"restored {sum(restore(args.path, args.project).values())} documents and the media into "
                  f"new volumes of project {args.project}")
        else:
            for item in backups(args.path):
                print(item.name)
    except (BackupError, OSError, ValueError) as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
