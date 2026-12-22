"""scripts/preflight.py: lists every refused production setting, never a value."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

import config

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "preflight.py"
REQUIRED = {"S3_BUCKET_NAME": "novaflow-preflight-check", "PROJECT_STORE_CUTOVER": "none",
            "FRAME_STORE_CUTOVER": "none"}


def _run(**env) -> subprocess.CompletedProcess:
    base = {"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    return subprocess.run([sys.executable, str(SCRIPT)], env={**base, **env},
                          capture_output=True, text=True, timeout=120)


def test_a_bare_production_environment_lists_every_missing_setting():
    result = _run(NOVAFLOW_ENV="production")
    assert result.returncode == 1
    for loader in ("load_jwt_secret", "load_s3_bucket", "load_project_store_cutover",
                   "load_frame_store_cutover"):
        assert f"REFUSED {loader}" in result.stdout


def test_a_complete_production_environment_passes():
    result = _run(NOVAFLOW_ENV="production", JWT_SECRET_KEY=secrets.token_urlsafe(64), **REQUIRED)
    assert result.returncode == 0, result.stdout
    assert "0 refused" in result.stdout


def test_a_blocklisted_key_is_refused_without_being_printed():
    long_values = [v for v in config.KNOWN_INSECURE_SECRETS if len(v) >= 20]
    assert long_values  # the historical hardcoded key is among them
    for value in long_values:
        result = _run(NOVAFLOW_ENV="production", JWT_SECRET_KEY=value, **REQUIRED)
        assert result.returncode == 1 and "known-insecure" in result.stdout
        assert value not in result.stdout + result.stderr
