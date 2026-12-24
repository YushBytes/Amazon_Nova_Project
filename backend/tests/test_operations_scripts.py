"""scripts/backup.py and scripts/ops_check.py: the parts that decide.

The Docker round trip (create, verify, restore into new volumes) is run by hand
and recorded in docs/operations/OPERATIONS.md; here Docker is replaced.
"""
import gzip
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import backup  # noqa: E402
import ops_check  # noqa: E402

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)


def make(root: Path, stamp: str) -> Path:
    path = root / f"novaflow-backup-{stamp}"
    path.mkdir(parents=True)
    for name in backup.FILES:
        (path / name).write_bytes(gzip.compress(b"content"))
    (path / "manifest.json").write_text(json.dumps({"documents": {"users": 1}, "files": {
        n: {"sha256": backup.sha256(path / n)} for n in backup.FILES}}))
    return path


def test_a_damaged_or_incomplete_backup_is_refused(tmp_path):
    path = make(tmp_path, "20261224T010000Z")
    assert backup.verify(path)["documents"] == {"users": 1}
    (path / backup.FILES[1]).write_bytes(b"damaged")
    with pytest.raises(backup.BackupError):
        backup.verify(path)
    (path / backup.FILES[1]).unlink()
    with pytest.raises(backup.BackupError):
        backup.verify(path)


def test_restore_never_touches_an_existing_volume(tmp_path, monkeypatch):
    path, calls = make(tmp_path, "20261224T010000Z"), []

    def docker(*args, **_):
        calls.append(args)
        return "other\nnovaflow_s3-data"

    monkeypatch.setattr(backup, "docker", docker)
    with pytest.raises(backup.BackupError, match="refusing"):
        backup.restore(path, "novaflow")
    assert calls == [("volume", "ls", "-q")]


def _create(tmp_path, monkeypatch, fail=False, keep=None):
    calls = []

    def docker(*args, stdin=None, stdout=None):
        calls.append(args)
        if fail and args[0] == "run":
            raise backup.BackupError("disk full")
        if stdout:
            stdout.write(gzip.compress(b"x"))
        return "{}" if "mongosh" in args else ""

    monkeypatch.setattr(backup, "docker", docker)
    monkeypatch.setattr(backup, "container", lambda _p, service, running=True: service)
    try:
        return backup.create(tmp_path, "p", keep), calls
    except backup.BackupError:
        return None, calls


def test_the_stack_is_started_again_even_when_the_backup_fails(tmp_path, monkeypatch):
    made, calls = _create(tmp_path, monkeypatch, fail=True)
    assert made is None and calls[-1] == ("start", "s3", "worker", "api", "frontend")
    assert list(tmp_path.iterdir()) == []


def test_keep_removes_only_older_complete_backups_made_by_the_script(tmp_path, monkeypatch):
    for day in (1, 2, 3):
        make(tmp_path, f"2026120{day}T000000Z")
    mine = tmp_path / "novaflow-backup-notes"
    mine.mkdir()
    made, _ = _create(tmp_path, monkeypatch, keep=2)
    assert [p.name for p in backup.backups(tmp_path)] == ["novaflow-backup-20261203T000000Z", made.name]
    assert mine.is_dir()


@pytest.mark.parametrize("body, level", [
    ({}, "down"), ({"live_workers": 0}, "down"),
    ({"live_workers": 1, "abandoned": 1}, "warn"), ({"live_workers": 1, "abandoned": 0}, "ok")])
def test_worker_judgement(body, level):
    assert ops_check.judge_worker(body)[0] == level


def test_queue_failures_model_and_backup_judgements(tmp_path):
    late = (NOW - timedelta(minutes=45)).isoformat().replace("+00:00", "Z")
    assert ops_check.judge_queue({"oldest_queued": late}, 2, NOW, 30)[0] == "warn"
    assert ops_check.judge_queue({"oldest_queued": None}, 0, NOW, 30)[0] == "ok"
    assert ops_check.judge_failures({"failed": 2, "finished": 1, "retried": 0})[0] == "warn"
    assert ops_check.judge_failures({"failed": 1, "finished": 9, "retried": 1})[0] == "ok"
    assert ops_check.judge_model(0, {}, "m")[0] == "down"
    assert ops_check.judge_model(200, {"models": [{"name": "m"}]}, "m")[0] == "ok"
    assert ops_check.judge_backup(tmp_path, NOW, 2)[0] == "warn"
    make(tmp_path, "20261223T120000Z")
    assert ops_check.judge_backup(tmp_path, NOW, 2)[0] == "ok"
    assert ops_check.judge_backup(tmp_path, NOW, 0.5)[0] == "warn"
    assert ops_check.judge_api(200, 503, [{"name": "mongodb", "ok": False}])[0] == "down"
