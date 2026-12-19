"""Correlation IDs and structured logs (upgrade Phase 11, ADR 0017).

* `RequestIdMiddleware` gives every HTTP request an id: the caller's
  `X-Request-ID` if it is a safe token (letters, digits, `-`, `_`, at most 64
  characters), otherwise a fresh one. It is echoed in the response header and
  attached to every log record emitted while serving the request.
* `LOG_FORMAT=json` switches to one JSON object per line with `time`,
  `level`, `logger`, `request_id` and `message`. Messages are the same text
  the code already logs - ids, counts, exception TYPES - so JSON output adds
  structure, not new data. Query strings stay redacted (logging_setup).
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone

from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
_SAFE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        if record.exc_info:
            entry["exception"] = record.exc_info[0].__name__ if record.exc_info[0] else None
        return json.dumps(entry, ensure_ascii=False)


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        rid = incoming if _SAFE.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(rid)

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", rid.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            request_id_var.reset(token)


def configure_logging() -> None:
    """Attach the request-id filter everywhere; JSON lines when LOG_FORMAT=json."""
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=logging.INFO)
    for handler in root.handlers:
        if not any(isinstance(f, RequestIdFilter) for f in handler.filters):
            handler.addFilter(RequestIdFilter())
        if (os.getenv("LOG_FORMAT") or "").lower() == "json":
            handler.setFormatter(JsonFormatter())


__all__ = ("JsonFormatter", "RequestIdFilter", "RequestIdMiddleware", "configure_logging",
           "request_id_var")
