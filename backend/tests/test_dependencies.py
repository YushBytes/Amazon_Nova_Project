"""Smoke tests for Phase 2 defect D: incomplete dependency manifest.

Audit reference: docs/PROJECT_AUDIT.md section 3 ("Missing from requirements.txt").

`requirements.txt` declared 8 packages but omitted boto3, ffmpeg-python, Pillow
and python-multipart. Because app.py imports projects.py, which imports boto3, a
clean `pip install -r requirements.txt` followed by `uvicorn app:app` failed with
ModuleNotFoundError. These tests fail if that regresses.

They deliberately assert on *importability and declaration*, not on pinned
version numbers, so routine dependency bumps do not break the suite.

Phase 5 removed the orphaned MongoDB/GridFS pipeline, which was the only
importer of Pillow, gridfs and bson, so those are no longer expected. The
dead-module guards at the end of this file keep them from coming back
unnoticed.
"""

import importlib
import re
from pathlib import Path

import pytest

REQUIREMENTS = Path(__file__).resolve().parent.parent / "requirements.txt"

# Package name as written in requirements.txt -> module name it provides.
# Only direct imports made by backend source are listed.
DIRECT_DEPENDENCIES = {
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "pydantic": "pydantic",
    "pyjwt": "jwt",
    "boto3": "boto3",
    "motor": "motor",
    "pymongo": "pymongo",
    "ffmpeg-python": "ffmpeg",
    "python-dotenv": "dotenv",
}


def _declared_packages():
    """Package names declared in requirements.txt, lowercased, extras stripped."""
    names = set()
    for raw in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        # e.g. "python-jose[cryptography]==3.5.0" -> "python-jose"
        name = re.split(r"[\[=<>!~;]", line, maxsplit=1)[0].strip()
        if name:
            names.add(name.lower())
    return names


# --------------------------------------------------------------------------
# declaration
# --------------------------------------------------------------------------

@pytest.mark.parametrize("package", sorted(DIRECT_DEPENDENCIES))
def test_direct_dependency_is_declared(package):
    """Every package the backend imports directly must be in requirements.txt."""
    assert package.lower() in _declared_packages(), (
        f"{package} is imported by backend source but not declared in "
        f"requirements.txt; a clean install would fail at import time"
    )


def test_multipart_declared_for_file_uploads():
    """FastAPI needs python-multipart to parse UploadFile form data.

    app.py's /upload-reel uses `UploadFile = File(...)`. Without this package
    the route raises at request time even though the module imports fine, so it
    cannot be caught by an import check alone.
    """
    assert "python-multipart" in _declared_packages()


def _pins(path):
    """{package: version} for every `name==version` line (extras stripped)."""
    pins = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9._-]+)(?:\[[^\]]*\])?==([^\s;\\]+)", raw.strip())
        if m:
            pins[m.group(1).lower()] = m.group(2)
    return pins


@pytest.mark.parametrize("source,lock", [
    ("requirements.txt", "requirements.lock"),
    ("requirements.txt", "requirements-dev.lock"),
    ("requirements-dev.txt", "requirements-dev.lock"),
])
def test_lock_files_match_the_declared_pins(source, lock):
    """ADR 0004: CI, Docker and local setup install from the hashed locks.

    Editing a pin in a .txt file without regenerating the locks would leave
    every install on the OLD version while the manifest claims the new one.
    Regenerate with the commands in docs/security/DEPENDENCY_SECURITY.md §7.
    """
    declared = _pins(REQUIREMENTS.parent / source)
    locked = _pins(REQUIREMENTS.parent / lock)
    stale = {
        name: (version, locked.get(name))
        for name, version in declared.items()
        if locked.get(name) != version
    }
    assert not stale, f"{lock} is out of date with {source}: {stale}"


def test_every_requirement_is_version_pinned():
    """Direct dependencies are pinned so builds are reproducible."""
    unpinned = []
    for raw in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "==" not in line:
            unpinned.append(line)
    assert not unpinned, f"unpinned requirements: {unpinned}"


# --------------------------------------------------------------------------
# importability
# --------------------------------------------------------------------------

@pytest.mark.parametrize("module", sorted(set(DIRECT_DEPENDENCIES.values())))
def test_dependency_module_imports(module):
    """The declared packages actually provide the modules the backend imports."""
    importlib.import_module(module)


@pytest.mark.parametrize(
    "module",
    [
        "analysis_provider",
        "app",
        "auth",
        "aws_resources",
        "config",
        "db",
        "detections",
        "extractor",
        "frame_store",
        "image_provider",
        "job_slots",
        "job_state",
        "ownership",
        "pipeline",
        "projects",
        "prompts",
        "reconstruction",
        "recover_jobs",
        "remediation",
        "remediation_assets",
        "remediation_executor",
        "remediation_repo",
        "remediation_routes",
        "remediation_state",
        "s3_trigger",
        "safety",
        "source_store",
        "verification",
        "video_repo",
        "video_routes",
        "video_uploads",
        "worker",
    ],
)
def test_backend_module_imports(module):
    """Every backend module must import without optional-dependency errors.

    This is the check that would have caught defect D: importing `app` pulls in
    `projects`, which imports boto3.
    """
    importlib.import_module(module)


def test_app_registers_expected_routes():
    """Route registration must survive the dependency changes."""
    import app as app_module

    paths = set(app_module.app.openapi()["paths"])
    expected = {
        "/status",
        "/upload-reel",
        "/analyze/{video_id}",
        "/violations/{video_id}",
        "/submissions",
        # Upgrade Phase 2: sessions, accounts and the MongoDB project workspace.
        "/auth/signup",
        "/auth/login",
        "/auth/logout",
        "/auth/session",
        "/auth/me",
        "/auth/password",
        "/auth/sessions/revoke-others",
        "/projects",
        "/projects/summary",
        "/projects/{project_id}",
        "/projects/{project_id}/archive",
        "/projects/{project_id}/restore",
        # Phase 8.
        "/remediations",
        "/remediations/capabilities",
        "/remediations/{remediation_id}",
        "/remediations/{remediation_id}/approve",
        "/remediations/{remediation_id}/reject",
        "/remediations/{remediation_id}/cancel",
        "/remediations/{remediation_id}/execute",
        # Phase 9.
        "/remediations/{remediation_id}/asset",
        "/remediations/{remediation_id}/status",
        "/remediations/{remediation_id}/output",
    }
    missing = expected - paths
    assert not missing, f"routes missing from the app: {sorted(missing)}"


# --------------------------------------------------------------------------
# the FFmpeg executable is a separate, non-pip prerequisite
# --------------------------------------------------------------------------

def test_ffmpeg_python_is_only_a_wrapper():
    """Document that ffmpeg-python is not the FFmpeg executable.

    The pip package provides the `ffmpeg` module used by extractor.py, but the
    actual frame extraction shells out to the `ffmpeg` binary, which pip cannot
    install. The Dockerfile installs it with apt-get; local developers must
    install it themselves.
    """
    import ffmpeg

    assert hasattr(ffmpeg, "probe")
    assert hasattr(ffmpeg, "input")


@pytest.mark.requires_ffmpeg
def test_ffmpeg_executable_is_available():
    """Only meaningful where the FFmpeg binary is installed.

    Run with: pytest -m requires_ffmpeg
    Skipped by default because the executable is an environmental prerequisite
    rather than something the manifest can guarantee.
    """
    import shutil
    import subprocess

    exe = shutil.which("ffmpeg")
    if exe is None:
        pytest.skip("ffmpeg executable not on PATH")

    out = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0
    assert "ffmpeg version" in out.stdout.lower()


# --------------------------------------------------------------------------
# Phase 5: the removed legacy paths must stay removed
# --------------------------------------------------------------------------

BACKEND_DIR = Path(__file__).resolve().parent.parent

# Each entry is (module file, why it was removed). Reintroducing any of these
# would restore a second, incompatible storage pipeline or a mock that reports
# success without doing the work - both explicitly forbidden by CLAUDE.md.
REMOVED_MODULES = {
    "audit_manager.py": (
        "orphaned MongoDB/GridFS pipeline; read meta['gridfs_id'] that nothing "
        "ever wrote, and remediate_frame returned its input while the caller "
        "recorded remediated=True"
    ),
    "verifier.py": "GridFS frame-dump dev utility with a hardcoded connection string",
    "check_count.py": "throwaway debug script hardcoded to video_id='test_8k_v2'",
    "debug_probe.py": "throwaway FFmpeg probe debug script",
    "aws_config.py": "never imported; built an unused Step Functions client at import time",
    # Upgrade Phase 1: browser automation was removed from the product scope.
    "automation.py": (
        "Nova Act browser automation; nova_act was never installed, so it ran a "
        "mock that reported every action as a success"
    ),
    "orchestrator.py": (
        "decomposed goals into browser steps via Strands Agent.run, which does "
        "not exist - /execute returned 500 on every call. Phase 6 builds a real "
        "agent layer; see docs/architecture/decisions/0005"
    ),
    # Upgrade Phase 3: frame results moved to MongoDB (ADR 0009).
    "analyzer.py": (
        "wrote frame results to DynamoDB keyed (video_id, frame_number), so a "
        "re-run overwrote a published result; replaced by analysis_provider "
        "(Bedrock Converse) and frame_store (attempt-scoped, MongoDB)"
    ),
    "video_stitcher.py": (
        "legacy CLI that rebuilt a video from DynamoDB frame rows nothing "
        "writes any more; reconstruction.py is the real correction path"
    ),
}


@pytest.mark.parametrize("filename", sorted(REMOVED_MODULES))
def test_removed_module_is_absent(filename):
    """A deleted legacy module must not reappear."""
    path = BACKEND_DIR / filename
    assert not path.exists(), (
        f"{filename} was deliberately removed ({REMOVED_MODULES[filename]}); "
        f"it is back at {path}. If it is genuinely needed again, that is a "
        f"decision to record, not a file to restore quietly."
    )


@pytest.mark.parametrize("filename", sorted(REMOVED_MODULES))
def test_removed_module_is_not_importable(filename):
    """Guards against the module reappearing anywhere else on sys.path."""
    module = filename[: -len(".py")]
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(module)


def test_no_backend_module_imports_gridfs():
    """GridFS is not a storage path this application has.

    Source videos and frames live in S3; MongoDB holds accounts, ownership and
    job state only. An import of gridfs would mean a second, incompatible
    store had been reintroduced.
    """
    offenders = []
    for path in sorted(BACKEND_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        if re.search(r"^\s*(import gridfs|from gridfs\b)", text, re.MULTILINE):
            offenders.append(path.name)
    assert not offenders, f"modules importing gridfs: {offenders}"


def test_no_backend_module_reads_the_duplicate_mongo_uri():
    """MONGODB_URL is the only connection-string variable.

    MONGO_URI was a second name for the same thing, read only by the removed
    GridFS pipeline. A new reader would reintroduce the collision where two
    variables configure one connection.
    """
    offenders = []
    for path in sorted(BACKEND_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        if re.search(r"""getenv\(\s*["']MONGO_URI["']""", text):
            offenders.append(path.name)
    assert not offenders, f"modules reading MONGO_URI: {offenders}"


def test_no_module_hardcodes_a_mongo_connection_string():
    """A connection string belongs in the environment, not in source.

    verifier.py hardcoded one. The URL in db.py's os.getenv default is the
    local-development fallback and is allowed; an assignment of a literal
    mongodb:// URL to a module constant is not.
    """
    offenders = []
    for path in sorted(BACKEND_DIR.glob("*.py")):
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if re.match(r"""^[A-Z_]+\s*=\s*["']mongodb(\+srv)?://""", stripped):
                offenders.append(f"{path.name}:{number}")
    assert not offenders, f"hardcoded MongoDB connection strings: {offenders}"


# ---------------------------------------------------------------------------
# Phase 9.1: the test harness must not reach real S3
# ---------------------------------------------------------------------------

def test_the_fake_s3_fixture_covers_every_s3_client(fake_s3):
    """No test may hold a real boto3 S3 client while `fake_s3` is active.

    Phase 9.1 found the suite making real PutObject calls through clients that
    `analyzer`, `extractor` and `video_stitcher` bound at module scope. Upgrade
    Phase 3 removed those modules (and extraction no longer touches S3), so
    every S3 call goes through `source_store.s3_client()`; the fixture also
    routes `aws_clients.get_client("s3")` to the fake. Both are asserted.
    """
    import aws_clients
    import source_store

    assert source_store.s3_client() is fake_s3
    assert aws_clients.get_client("s3") is fake_s3


def test_no_module_binds_a_module_scope_s3_client():
    """A module-scope `s3_client = ...get_client("s3")` is how the Phase 9.1
    leak happened; S3 is reached only through source_store's lazy client."""
    offenders = [
        path.name for path in BACKEND_DIR.glob("*.py")
        if re.search(r'^s3_client\s*=', path.read_text(encoding="utf-8"), re.M)
    ]
    assert not offenders, offenders


def test_nothing_reads_or_writes_dynamodb_frame_results():
    """ADR 0009: frame_store (MongoDB) is the ONLY home of frame results.

    The DynamoDB table definition stays in infra until an operator confirms a
    cutover, and only the migration script may read it. A second reader or
    writer would bring back the overwrite-on-retry defect D-2.
    """
    allowed = {"aws_resources.py", "aws_clients.py", "migrate_frames.py"}
    offenders = [
        path.name for path in BACKEND_DIR.glob("*.py")
        if path.name not in allowed
        and "frames_table_name" in path.read_text(encoding="utf-8")
    ]
    assert not offenders, offenders


def test_python_jose_and_its_crypto_tree_are_gone():
    """Upgrade Phase 2 replaced python-jose with PyJWT, which also removed the
    ecdsa (PYSEC-2026-1325) and python-jose (PYSEC-2026-4298) findings. Neither
    may come back through a declaration, a lock, or an import."""
    backend = REQUIREMENTS.parent
    for lock in ("requirements.lock", "requirements-dev.lock"):
        text = (backend / lock).read_text(encoding="utf-8").lower()
        for package in ("python-jose==", "ecdsa==", "rsa==", "pyasn1=="):
            assert not re.search(rf"^{re.escape(package)}", text, re.M), (
                f"{package} is back in {lock}"
            )
    for source in backend.glob("*.py"):
        code = source.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import) jose\b", code, re.M), source.name
