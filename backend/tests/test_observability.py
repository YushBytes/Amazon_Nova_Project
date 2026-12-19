"""Correlation ids and structured logs (upgrade Phase 11)."""

from __future__ import annotations

import json
import logging

from fastapi.testclient import TestClient

import app as app_module
import observability


def test_every_response_carries_a_request_id_and_a_safe_one_is_kept(fake_db):
    client = TestClient(app_module.app)
    fresh = client.get("/health/live")
    assert len(fresh.headers["X-Request-ID"]) == 32
    kept = client.get("/health/live", headers={"X-Request-ID": "abc-123_x"})
    assert kept.headers["X-Request-ID"] == "abc-123_x"
    hostile = client.get("/health/live", headers={"X-Request-ID": "x\r\nSet-Cookie: a=b"})
    assert hostile.headers["X-Request-ID"] != "x\r\nSet-Cookie: a=b"
    assert len(client.get("/health/live", headers={"X-Request-ID": "a" * 65}).headers["X-Request-ID"]) == 32


def test_log_records_carry_the_request_id_and_json_lines_add_no_new_data():
    record = logging.LogRecord("novaflow", logging.WARNING, __file__, 1, "Refused %s", ("x",), None)
    token = observability.request_id_var.set("rid-1")
    try:
        observability.RequestIdFilter().filter(record)
    finally:
        observability.request_id_var.reset(token)
    line = json.loads(observability.JsonFormatter().format(record))
    assert line["request_id"] == "rid-1" and line["message"] == "Refused x"
    assert set(line) == {"time", "level", "logger", "request_id", "message"}


def test_an_exception_is_logged_by_type_only():
    try:
        raise ValueError("secret token value")
    except ValueError:
        import sys

        record = logging.LogRecord("n", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
    line = json.loads(observability.JsonFormatter().format(record))
    assert line["exception"] == "ValueError" and "secret token value" not in json.dumps(line)
