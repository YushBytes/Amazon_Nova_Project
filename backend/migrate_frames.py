"""Check the retired DynamoDB frame table before a frame-store cutover (ADR 0009).

    python migrate_frames.py            # report: how many legacy rows, for how many videos
    python migrate_frames.py --verify   # exit 0 only when the legacy table holds NO rows

Upgrade Phase 3 moved frame results to MongoDB (`frame_store`). Production
must declare `FRAME_STORE_CUTOVER`: `none` (this environment never stored frame
results in DynamoDB) or `verified` (this command exited 0 here).

WHY THERE IS NO --apply
-----------------------
A legacy row is keyed (video_id, frame_number). It records neither the
analysis attempt nor the owner, and the job that wrote it may have been
re-run over it (defect D-2). Converting it would mean inventing an attempt
number and marking it published - presenting a result whose provenance cannot
be established as if the Phase 3 pipeline had produced it. So this tool only
reads. If it finds rows, the honest options are to re-analyse those videos
(which writes proper attempt-scoped results) or to make a recorded decision
about the data; neither is automated.

Read-only by construction: it issues Scan with Select=COUNT and follows every
LastEvaluatedKey. It never writes to DynamoDB or MongoDB. Exit status: 0 the
table is empty, 1 rows exist, 2 the table could not be read.
"""

from __future__ import annotations

import argparse
import logging
import sys

logger = logging.getLogger("migrate_frames")

EXIT_OK, EXIT_ROWS, EXIT_ERROR = 0, 1, 2


def count_rows(table) -> tuple[int, int]:
    """(rows, pages) in the table, following every page."""
    rows = pages = 0
    kwargs = {"Select": "COUNT"}
    while True:
        response = table.scan(**kwargs)
        rows += int(response.get("Count") or 0)
        pages += 1
        cursor = response.get("LastEvaluatedKey")
        if not cursor:
            return rows, pages
        kwargs["ExclusiveStartKey"] = cursor


def main(argv: list[str] | None = None, *, table=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--verify", action="store_true",
                        help="exit 0 only if the legacy frame table is empty")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if table is None:
        import aws_clients
        import aws_resources

        table = aws_clients.dynamodb_table(aws_resources.frames_table_name())
    try:
        rows, pages = count_rows(table)
    except Exception as exc:  # the table missing, no credentials, a timeout
        print(f"Could not read the legacy frame table ({type(exc).__name__}).", file=sys.stderr)
        return EXIT_ERROR

    print(f"Legacy DynamoDB frame rows: {rows} (read {pages} page(s)).")
    if rows == 0:
        print("Nothing to migrate. FRAME_STORE_CUTOVER=verified is accurate for this environment.")
        return EXIT_OK
    print("Rows exist. They carry no attempt or owner provenance and are NOT converted; "
          "re-analyse the affected videos or record a decision (docs/architecture/"
          "decisions/0009-frame-results-in-mongodb.md).")
    return EXIT_ROWS if args.verify else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
