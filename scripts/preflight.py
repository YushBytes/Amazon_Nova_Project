"""Check a deployment's configuration before starting anything.

    NOVAFLOW_ENV=production python scripts/preflight.py

Run it in the target environment, with its variables set. Every
argument-free `config.load_*` loader runs (the same functions the API and
worker run at startup), and every failure is listed, not just the first.
Only loader names and the loaders' own messages are printed. Those
messages never echo a secret (`config._validate_secret` reports length
only). Nothing is contacted: no database, storage or model call is made.
Exit 0 only if everything validates.
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import config  # noqa: E402


def loaders() -> list[tuple[str, object]]:
    found = []
    for name, fn in sorted(vars(config).items()):
        if not name.startswith("load_") or not callable(fn):
            continue
        params = inspect.signature(fn).parameters.values()
        if all(p.default is not p.empty or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD) for p in params):
            found.append((name, fn))
    return found


def main() -> int:
    env = "production" if config.is_production() else "development"
    failures = []
    checked = loaders()
    for name, fn in checked:
        try:
            fn()
        except config.ConfigurationError as exc:
            failures.append((name, str(exc)))
    print(f"NOVAFLOW_ENV={env}: {len(checked)} settings checked, {len(failures)} refused")
    for name, message in failures:
        print(f"  REFUSED {name}: {message}")
    if env != "production":
        print("  note: development defaults apply; set NOVAFLOW_ENV=production to check a deployment")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
