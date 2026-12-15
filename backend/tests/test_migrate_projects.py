"""The DynamoDB -> MongoDB project migration tool (ADR 0006/0008).

No AWS: the source is an in-memory table that pages like DynamoDB Scan. The
destination is the in-memory MongoDB; the idempotency and no-overwrite
guarantees are also proven against a real server in test_integration_phase2.py.
"""

import uuid

import pytest

import migrate_projects


class PagedTable:
    """Scan returns `page` items at a time with LastEvaluatedKey, like DynamoDB."""

    def __init__(self, items, page=2, fail_on_page=None):
        self.items, self.page, self.fail_on_page = items, page, fail_on_page
        self.calls = 0

    def scan(self, ExclusiveStartKey=None):
        self.calls += 1
        if self.fail_on_page == self.calls:
            raise RuntimeError("ProvisionedThroughputExceededException")
        start = ExclusiveStartKey["i"] if ExclusiveStartKey else 0
        out = {"Items": self.items[start:start + self.page]}
        if start + self.page < len(self.items):
            out["LastEvaluatedKey"] = {"i": start + self.page}
        return out

    def put_item(self, **_):  # pragma: no cover - must never be called
        raise AssertionError("the migration must never write to DynamoDB")


def item(**overrides):
    base = {"project_id": str(uuid.uuid4()), "sk": "metadata", "title": "  Spring brief ",
            "requirements": "30s cut", "client_id": "alice", "agent_id": "agent_user",
            "status": "IN_PROGRESS", "reel_s3_key": "raw/x/agent_user/reel.mp4",
            "created_at": "2026-10-19T08:30:00.123456+00:00"}
    base.update(overrides)
    return base


async def test_transform_preserves_ids_and_keeps_legacy_fields_read_only(fake_db):
    source = item()
    doc, reason = migrate_projects.transform(source)
    assert reason == ""
    assert doc["project_id"] == source["project_id"]
    assert doc["owner"] == "alice" and doc["name"] == "Spring brief"
    assert doc["description"] == "30s cut" and doc["lifecycle"] == "active"
    assert doc["revision"] == 1 and doc["created_at"] == doc["updated_at"]
    assert doc["created_at"].microsecond == 123000  # millisecond precision
    legacy = doc["legacy"]
    assert legacy["agent_id"] == "agent_user" and legacy["status"] == "IN_PROGRESS"
    assert legacy["reel_s3_key"] == source["reel_s3_key"]
    assert legacy["source"] == "dynamodb" and len(legacy["source_fingerprint"]) == 64


@pytest.mark.parametrize("overrides,reason", [
    ({"project_id": "P-1"}, "UUID"),
    ({"project_id": str(uuid.uuid4()).upper()}, "UUID"),
    ({"sk": "submission#1"}, "metadata"),
    ({"title": ""}, "title"),
    ({"title": "x" * 121}, "title"),
    ({"requirements": "y" * 2001}, "requirements"),
    ({"client_id": None}, "client_id"),
    ({"created_at": "yesterday"}, "created_at"),
])
def test_invalid_records_are_reported_never_repaired(overrides, reason):
    doc, why = migrate_projects.transform(item(**overrides))
    assert doc is None and reason in why


async def test_dry_run_reads_every_page_and_writes_nothing(fake_db):
    table = PagedTable([item() for _ in range(5)], page=2)
    report = await migrate_projects.run(table, fake_db, "dry-run")
    assert table.calls == 3
    assert report.read == 5 and report.would_insert == 5 and report.inserted == 0
    assert fake_db["projects"].docs == []


async def test_apply_inserts_then_reruns_idempotently(fake_db):
    items = [item() for _ in range(3)]
    first = await migrate_projects.run(PagedTable(items), fake_db, "apply")
    assert first.inserted == 3 and not first.unresolved
    second = await migrate_projects.run(PagedTable(items), fake_db, "apply")
    assert second.inserted == 0 and second.already_present == 3
    assert len(fake_db["projects"].docs) == 3


async def test_a_changed_source_record_is_a_conflict_not_an_overwrite(fake_db):
    items = [item()]
    await migrate_projects.run(PagedTable(items), fake_db, "apply")
    items[0]["title"] = "Renamed at the source"
    report = await migrate_projects.run(PagedTable(items), fake_db, "apply")
    assert report.conflicts == [items[0]["project_id"]] and report.unresolved
    assert fake_db["projects"].docs[0]["name"] == "Spring brief"


async def test_a_destination_record_not_made_by_the_tool_is_a_conflict(fake_db):
    source = item()
    fake_db["projects"].insert_raw({"project_id": source["project_id"], "owner": "bob",
                                    "name": "Unrelated"})
    report = await migrate_projects.run(PagedTable([source]), fake_db, "apply")
    assert report.conflicts == [source["project_id"]]
    assert fake_db["projects"].docs[0]["owner"] == "bob"


async def test_verify_reports_missing_records(fake_db):
    items = [item(), item()]
    await migrate_projects.run(PagedTable(items[:1]), fake_db, "apply")
    report = await migrate_projects.run(PagedTable(items), fake_db, "verify")
    assert report.missing == [items[1]["project_id"]] and report.unresolved
    assert len(fake_db["projects"].docs) == 1  # verify never writes


async def test_unknown_owners_are_counted(fake_db):
    report = await migrate_projects.run(PagedTable([item(client_id="ghost")]), fake_db, "dry-run")
    assert report.unknown_owners == 1


async def test_a_mid_scan_failure_raises_and_a_rerun_completes(fake_db):
    items = [item() for _ in range(4)]
    with pytest.raises(RuntimeError):
        await migrate_projects.run(PagedTable(items, page=2, fail_on_page=2), fake_db, "apply")
    assert len(fake_db["projects"].docs) == 2  # the first page landed
    report = await migrate_projects.run(PagedTable(items), fake_db, "apply")
    assert report.inserted == 2 and report.already_present == 2


def test_report_lines_never_echo_field_values():
    report = migrate_projects.Report(mode="dry-run")
    report.invalid.append(("P-1", "title missing or longer than 120 characters"))
    text = "\n".join(report.lines())
    assert "P-1" in text and "Spring" not in text


# --- the command line ---------------------------------------------------------

def _cli(monkeypatch, table, fake_db, argv):
    import aws_clients

    monkeypatch.setattr(aws_clients, "dynamodb_table", lambda name: table)
    return migrate_projects.main(argv)


def test_apply_requires_the_destination_typed_out(monkeypatch, fake_db, capsys):
    code = _cli(monkeypatch, PagedTable([item()]), fake_db, ["--apply"])
    assert code == migrate_projects.EXIT_ERROR
    assert fake_db["projects"].docs == []
    code = _cli(monkeypatch, PagedTable([item()]), fake_db,
                ["--apply", "--confirm-destination", "some_other_db"])
    assert code == migrate_projects.EXIT_ERROR and fake_db["projects"].docs == []


def test_cli_exit_codes(monkeypatch, fake_db, capsys):
    import db

    ok = _cli(monkeypatch, PagedTable([item()]), fake_db,
              ["--apply", "--confirm-destination", db.DATABASE_NAME])
    assert ok == migrate_projects.EXIT_OK and len(fake_db["projects"].docs) == 1
    bad = _cli(monkeypatch, PagedTable([item(title="")]), fake_db, [])
    assert bad == migrate_projects.EXIT_UNRESOLVED
    broken = _cli(monkeypatch, PagedTable([item()], fail_on_page=1), fake_db, [])
    assert broken == migrate_projects.EXIT_ERROR
    out = capsys.readouterr().out
    assert "mode: dry-run" in out and "destination: MongoDB database" in out
