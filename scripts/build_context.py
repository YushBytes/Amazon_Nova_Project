"""Copy the image sources out of a synced folder, so Docker can build them.

    $env:NOVAFLOW_BUILD_ROOT = python scripts/build_context.py
    docker compose up -d --build

OneDrive marks synced files as cloud placeholders (Windows reparse points), and
Docker's builder refuses those: "invalid file request". A plain copy has no such
mark. demo_session.py does this by itself. Only files Git would track are
copied, so no .env and no uploads. Prints the folder; the next run replaces it.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def stage(root: Path = ROOT) -> Path:
    target = Path(tempfile.gettempdir()) / "novaflow-build"
    shutil.rmtree(target, ignore_errors=True)
    names = subprocess.run(["git", "ls-files", "-z", "-co", "--exclude-standard", "backend", "frontend"],
                           cwd=root, capture_output=True, check=True).stdout.decode().split("\0")
    for name in names:
        if name and (root / name).is_file():  # a tracked file may be deleted locally
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / name, target / name)
    return target


if __name__ == "__main__":
    print(stage().as_posix())
