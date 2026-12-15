"""Copy projects from the retired DynamoDB table into MongoDB (ADR 0006/0008).

    python migrate_projects.py                      # dry run (default): read, validate, report
    python migrate_projects.py --apply --confirm-destination <MONGODB_DB_NAME>
    python migrate_projects.py --verify             # every valid source item is present, unchanged

Safety properties:

* Dry run unless `--apply` is given, and `--apply` also requires the
  destination database name typed out, matching MONGODB_DB_NAME, so a shell
  pointed at the wrong environment cannot write.
* Reads every scan page (follows LastEvaluatedKey); never writes to DynamoDB.
* Identifiers are preserved exactly. An id that is not a canonical lowercase
  UUID is reported as invalid, never rewritten.
* Each insert is `$setOnInsert` with upsert on `project_id`: an existing
  destination document is NEVER modified, so reruns are idempotent and a
  project edited in MongoDB after migration is left alone.
* A destination document whose recorded source fingerprint differs from the
  current source item (or that was not created by this tool) is a CONFLICT:
  reported, not overwritten.
* Exit status: 0 clean, 1 unresolved records (invalid, conflict or missing),
  2 the source or destination could not be read or the invocation was unsafe.

No AWS call is made by the test suite: tests pass a fake table.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone

from pymongo.errors import PyMongoError

import project_repo

logger = logging.getLogger("migrate_projects")

EXIT_OK, EXIT_UNRESOLVED, EXIT_ERROR = 0, 1, 2
LEGACY_FIELDS = ("status", "agent_id", "reel_s3_key", "feedback", "post_time")
NAME_MAX, DESCRIPTION_MAX = 120, 2000


@dataclass
class Report:
    mode: str
    read: int = 0
    valid: int = 0
    inserted: int = 0
    would_insert: int = 0
    already_present: int = 0
    conflicts: list[str] = field(default_factory=list)
    invalid: list[tuple[str, str]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    unknown_owners: int = 0

    @property
    def unresolved(self) -> bool:
        return bool(self.conflicts or self.invalid or self.missing)

    def lines(self) -> list[str]:
        out = [
            f"mode: {self.mode}",
            f"source items read: {self.read}",
            f"valid project records: {self.valid}",
            f"inserted: {self.inserted}" if self.mode == "apply" else f"would insert: {self.would_insert}",
            f"already present (unchanged source): {self.already_present}",
            f"owners with no account in MongoDB (migrated, but nobody can sign in as them): {self.unknown_owners}",
            f"invalid: {len(self.invalid)}",
            f"conflicts: {len(self.conflicts)}",
        ]
        if self.mode == "verify":
            out.append(f"missing from MongoDB: {len(self.missing)}")
        # Ids are not secret; reasons never echo field values.
        out += [f"  invalid {pid}: {reason}" for pid, reason in self.invalid[:50]]
        out += [f"  conflict {pid}" for pid in self.conflicts[:50]]
        out += [f"  missing {pid}" for pid in self.missing[:50]]
        return out


def fingerprint(item: dict) -> str:
    canonical = json.dumps(item, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def transform(item: dict) -> tuple[dict | None, str]:
    """(destination document, "") or (None, reason)."""
    pid = item.get("project_id")
    if not project_repo.is_project_id(pid):
        return None, "project_id is not a canonical lowercase UUID"
    if item.get("sk") != "metadata":
        return None, "not a project metadata item (sk != 'metadata')"
    title = item.get("title")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= NAME_MAX:
        return None, f"title missing or longer than {NAME_MAX} characters"
    requirements = item.get("requirements", "")
    if not isinstance(requirements, str) or len(requirements.strip()) > DESCRIPTION_MAX:
        return None, f"requirements not text or longer than {DESCRIPTION_MAX} characters"
    owner = item.get("client_id")
    if not isinstance(owner, str) or not owner:
        return None, "client_id missing"
    try:
        created = datetime.fromisoformat(str(item.get("created_at")))
    except ValueError:
        return None, "created_at is not an ISO-8601 timestamp"
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    created = created.replace(microsecond=created.microsecond // 1000 * 1000)

    legacy = {k: item[k] for k in LEGACY_FIELDS if isinstance(item.get(k), str) and item[k]}
    legacy.update(source="dynamodb", source_fingerprint=fingerprint(item),
                  migrated_at=datetime.now(timezone.utc))
    name = title.strip()
    return {
        "project_id": pid,
        "owner": owner,
        "name": name,
        "name_key": project_repo.name_key(name),
        "description": requirements.strip(),
        "lifecycle": project_repo.ACTIVE,
        "created_at": created,
        "updated_at": created,
        "archived_at": None,
        "revision": 1,
        "schema_version": project_repo.SCHEMA_VERSION,
        "legacy": legacy,
    }, ""


def scan_all(table):
    """Yield every item, following LastEvaluatedKey across pages."""
    kwargs: dict = {}
    while True:
        page = table.scan(**kwargs)
        yield from page.get("Items", [])
        last = page.get("LastEvaluatedKey")
        if not last:
            return
        kwargs["ExclusiveStartKey"] = last


async def run(table, database, mode: str) -> Report:
    """mode: "dry-run" | "apply" | "verify". Raises on source/destination errors."""
    report = Report(mode=mode)
    projects = database[project_repo.COLLECTION]
    users = database["users"]
    for item in scan_all(table):
        report.read += 1
        doc, reason = transform(item)
        if doc is None:
            report.invalid.append((str(item.get("project_id"))[:64], reason))
            continue
        report.valid += 1
        pid = doc["project_id"]
        if await users.find_one({"username": doc["owner"]}) is None:
            report.unknown_owners += 1
        existing = await projects.find_one({"project_id": pid})
        if existing is not None:
            recorded = (existing.get("legacy") or {}).get("source_fingerprint")
            if recorded == doc["legacy"]["source_fingerprint"]:
                report.already_present += 1
            else:
                report.conflicts.append(pid)
            continue
        if mode == "verify":
            report.missing.append(pid)
        elif mode == "dry-run":
            report.would_insert += 1
        else:
            result = await projects.update_one(
                {"project_id": pid}, {"$setOnInsert": doc}, upsert=True
            )
            if getattr(result, "upserted_id", None) is not None:
                report.inserted += 1
            else:
                # Created between our read and write by someone else: re-check.
                report.conflicts.append(pid)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--apply", action="store_true", help="write missing projects to MongoDB")
    group.add_argument("--verify", action="store_true", help="check every valid source item is present")
    parser.add_argument("--confirm-destination", metavar="DB_NAME",
                        help="required with --apply: the MONGODB_DB_NAME you intend to write to")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    import aws_clients
    import aws_resources
    import db

    mode = "apply" if args.apply else "verify" if args.verify else "dry-run"
    if args.apply and args.confirm_destination != db.DATABASE_NAME:
        print("Refusing to write: --confirm-destination must equal MONGODB_DB_NAME "
              f"(currently {db.DATABASE_NAME!r}).", file=sys.stderr)
        return EXIT_ERROR
    table_name = aws_resources.projects_table_name()
    print(f"source: DynamoDB table {table_name!r}; destination: MongoDB database "
          f"{db.DATABASE_NAME!r}")

    async def _go() -> Report:
        database = await db.get_database()
        await project_repo.ensure_indexes(database)
        return await run(aws_clients.dynamodb_table(table_name), database, mode)

    try:
        report = asyncio.run(_go())
    except PyMongoError as exc:
        print(f"MongoDB error ({type(exc).__name__}); nothing further was written. "
              "Rerunning is safe.", file=sys.stderr)
        return EXIT_ERROR
    except Exception as exc:  # botocore and anything else from the source
        print(f"Source read failed ({type(exc).__name__}); rerunning is safe.", file=sys.stderr)
        return EXIT_ERROR
    for line in report.lines():
        print(line)
    return EXIT_UNRESOLVED if report.unresolved else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
