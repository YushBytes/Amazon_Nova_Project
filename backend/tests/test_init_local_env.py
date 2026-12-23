"""scripts/init_local_env.py: --env-file writes ONLY the named file."""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "init_local_env.py"


def _module(root: Path):
    spec = importlib.util.spec_from_file_location("init_local_env", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT, module.ENV = root, root / ".env"
    return module


def test_a_demo_env_file_never_touches_the_main_env(tmp_path):
    """Regression: a first draft appended the demo secrets to .env."""
    (tmp_path / ".env").write_text("NOVAFLOW_JWT_SECRET_KEY=keep-me\n", encoding="utf-8")
    module = _module(tmp_path)
    assert module.main(["--env-file", ".env.demo"]) == 0
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "NOVAFLOW_JWT_SECRET_KEY=keep-me\n"
    demo = (tmp_path / ".env.demo").read_text(encoding="utf-8")
    assert all(f"{name}=" in demo for name in module.GENERATORS)
    assert "keep-me" not in demo


def test_the_default_still_completes_the_main_env(tmp_path):
    module = _module(tmp_path)
    assert module.main([]) == 0
    assert all(f"{name}=" in (tmp_path / ".env").read_text(encoding="utf-8") for name in module.GENERATORS)


def test_only_project_root_env_files_are_accepted(tmp_path):
    module = _module(tmp_path)
    assert module.main(["--env-file", "../elsewhere"]) == 2
    assert module.main(["--env-file", "notes.txt"]) == 2
    assert module.main(["--wrong"]) == 2
    assert not list(tmp_path.iterdir())
