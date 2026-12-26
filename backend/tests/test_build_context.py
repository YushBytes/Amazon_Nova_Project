"""scripts/build_context.py: what reaches the image build from a synced folder."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_context.py"
spec = importlib.util.spec_from_file_location("build_context", SCRIPT)
build_context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_context)


def test_it_copies_the_working_tree_without_ignored_or_stale_files(tmp_path, monkeypatch):
    root, temp = tmp_path / "repo", tmp_path / "temp"
    (root / "backend" / "pkg").mkdir(parents=True)
    (root / "frontend").mkdir()
    (root / ".gitignore").write_text(".env*\n")
    for name in ("backend/app.py", "backend/gone.py", "frontend/page.tsx", "backend/.env"):
        (root / name).write_text("committed")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "backend/app.py", "backend/gone.py", "frontend/page.tsx"], cwd=root, check=True)
    (root / "backend" / "app.py").write_text("edited")
    (root / "backend" / "gone.py").unlink()
    (root / "backend" / "pkg" / "new.py").write_text("untracked")
    (temp / "novaflow-build" / "backend").mkdir(parents=True)
    (temp / "novaflow-build" / "backend" / "stale.py").write_text("old build")
    monkeypatch.setattr(build_context.tempfile, "gettempdir", lambda: str(temp))

    staged = build_context.stage(root)

    copied = {p.relative_to(staged).as_posix(): p.read_text() for p in staged.rglob("*") if p.is_file()}
    assert copied == {"backend/app.py": "edited", "backend/pkg/new.py": "untracked",
                      "frontend/page.tsx": "committed"}
