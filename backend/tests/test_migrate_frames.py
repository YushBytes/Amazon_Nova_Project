"""migrate_frames: a read-only check before the frame-store cutover (ADR 0009)."""

import migrate_frames


class Table:
    def __init__(self, pages, fail=None):
        self.pages = list(pages)
        self.calls = []
        self.fail = fail

    def scan(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise self.fail
        count, more = self.pages.pop(0)
        response = {"Count": count}
        if more:
            response["LastEvaluatedKey"] = {"video_id": "x", "frame_number": 1}
        return response

    # Any write would be a defect: the tool is read-only.
    def put_item(self, **_):
        raise AssertionError("migrate_frames wrote to DynamoDB")

    delete_item = update_item = put_item


def test_an_empty_table_verifies(capsys):
    assert migrate_frames.main(["--verify"], table=Table([(0, False)])) == 0
    assert "Nothing to migrate" in capsys.readouterr().out


def test_every_page_is_counted():
    table = Table([(10, True), (0, True), (5, False)])
    assert migrate_frames.count_rows(table) == (15, 3)
    assert all(call["Select"] == "COUNT" for call in table.calls)


def test_rows_fail_verification_and_are_never_converted(capsys):
    assert migrate_frames.main(["--verify"], table=Table([(3, False)])) == 1
    assert "NOT converted" in capsys.readouterr().out


def test_a_report_without_verify_succeeds_but_says_rows_exist(capsys):
    assert migrate_frames.main([], table=Table([(3, False)])) == 0
    assert "Rows exist" in capsys.readouterr().out


def test_an_unreadable_table_is_exit_2_without_detail(capsys):
    from botocore.exceptions import NoCredentialsError

    assert migrate_frames.main(["--verify"], table=Table([], fail=NoCredentialsError())) == 2
    assert "NoCredentialsError" in capsys.readouterr().err
