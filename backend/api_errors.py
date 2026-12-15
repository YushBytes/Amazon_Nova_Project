"""One structured error shape for Phase 2 routes: {"detail": str, "code": str}.

`code` is stable and machine-readable so the frontend can react to a specific
failure (an expired session, a revision conflict) without parsing prose.
`detail` is safe to show a user and never carries exception text.
"""

from __future__ import annotations

from fastapi import HTTPException


class ApiError(HTTPException):
    def __init__(self, status_code: int, code: str, detail: str, headers: dict | None = None):
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.code = code
