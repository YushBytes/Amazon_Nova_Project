"""Project workspace routes (upgrade Phase 2).

Projects live in MongoDB (`project_repo.py`) and are private to their owner.
Any signed-in account may create projects. A migrated legacy project is
readable, never writable, by the agent it was assigned to.

Error policy: a project the caller cannot read is "404 Project not found",
identical for a malformed id, a missing project and someone else's project,
so ids cannot be probed. Conflict details (current revision, state) are only
returned after the caller is established as the owner.

The DynamoDB marketplace workflow (`/marketplace`, `/{id}/accept`,
`/{id}/upload-init`, `/{id}/review`, `/{id}/chat`) is retired (ADR 0008).
Those paths answer 410 Gone with a stable code, so an old client fails
loudly instead of being routed to something else.
"""

from __future__ import annotations

import logging
import unicodedata
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo.errors import PyMongoError

import project_repo
from api_errors import ApiError
from auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/projects", tags=["projects"])

NAME_MAX = 120
DESCRIPTION_MAX = 2000


def _clean_name(value: str) -> str:
    name = value.strip()
    if not 1 <= len(name) <= NAME_MAX:
        raise ValueError(f"name must be 1 to {NAME_MAX} characters")
    if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in name):
        raise ValueError("name must not contain control characters")
    return name


def _clean_description(value: str) -> str:
    text = value.strip()
    if len(text) > DESCRIPTION_MAX:
        raise ValueError(f"description must be at most {DESCRIPTION_MAX} characters")
    if any(unicodedata.category(ch) == "Cc" and ch not in "\n\t" for ch in text):
        raise ValueError("description must not contain control characters")
    return text


BRAND_NAMES_MAX = 10
BRAND_NAME_MAX = 60


def _clean_brand_names(values: list[str]) -> list[str]:
    """The advertiser's own names. Plain text only: they are quoted as data in
    the model's instructions and matched against recognised text."""
    out: list[str] = []
    for value in values:
        name = " ".join(value.split())
        if not name:
            continue
        if not 2 <= len(name) <= BRAND_NAME_MAX:
            raise ValueError(f"each brand name must be 2 to {BRAND_NAME_MAX} characters")
        if any(unicodedata.category(ch) in ("Cc", "Cf") or ch in "`<>{}" for ch in name):
            raise ValueError("brand names must not contain control characters or ` < > { }")
        if name.casefold() not in (n.casefold() for n in out):
            out.append(name)
    if len(out) > BRAND_NAMES_MAX:
        raise ValueError(f"list at most {BRAND_NAMES_MAX} brand names")
    return out


_STRICT = ConfigDict(extra="forbid")


class ProjectCreate(BaseModel):
    model_config = _STRICT
    name: str = Field(max_length=NAME_MAX * 2)
    description: str = Field(default="", max_length=DESCRIPTION_MAX * 2)
    brand_names: list[str] = Field(default_factory=list, max_length=BRAND_NAMES_MAX * 2)

    @field_validator("brand_names")
    @classmethod
    def _brands(cls, value: list[str]) -> list[str]:
        return _clean_brand_names(value)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _clean_name(value)

    @field_validator("description")
    @classmethod
    def _description(cls, value: str) -> str:
        return _clean_description(value)


class ProjectUpdate(BaseModel):
    """Only name, description and brand names are editable. Owner, lifecycle, revision and
    id are server-controlled; the model refuses any other field."""

    model_config = _STRICT
    revision: int = Field(ge=1)
    name: str | None = Field(default=None, max_length=NAME_MAX * 2)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX * 2)
    brand_names: list[str] | None = Field(default=None, max_length=BRAND_NAMES_MAX * 2)

    @field_validator("brand_names")
    @classmethod
    def _brands(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _clean_brand_names(value)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _clean_name(value)

    @field_validator("description")
    @classmethod
    def _description(cls, value: str | None) -> str | None:
        return None if value is None else _clean_description(value)


class RevisionBody(BaseModel):
    model_config = _STRICT
    revision: int = Field(ge=1)


class ProjectPolicy(BaseModel):
    """The brand policy version new analyses in this project are checked
    against (upgrade Phase 4). None: the baseline policy."""
    policy_id: str
    version: int
    name: str


class ProjectResponse(BaseModel):
    project_id: str
    name: str
    description: str
    lifecycle: Literal["active", "archived"]
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None
    revision: int
    # "assigned": a migrated project this account may read but not change.
    access: Literal["owner", "assigned"]
    migrated: bool
    policy: ProjectPolicy | None = None
    # The advertiser's own names: never treated as another company's branding.
    brand_names: list[str] = []


class ProjectPage(BaseModel):
    items: list[ProjectResponse]
    next_cursor: str | None


class ProjectSummary(BaseModel):
    active: int
    archived: int
    assigned: int


def _utc(value):
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _view(doc: dict, username: str) -> ProjectResponse:
    return ProjectResponse(
        project_id=doc["project_id"],
        name=doc["name"],
        description=doc.get("description") or "",
        lifecycle=doc["lifecycle"],
        created_at=_utc(doc["created_at"]),
        updated_at=_utc(doc["updated_at"]),
        archived_at=_utc(doc.get("archived_at")),
        revision=doc["revision"],
        access=project_repo.access_of(doc, username),
        migrated="legacy" in doc,
        policy=ProjectPolicy(**doc["policy"]) if doc.get("policy") else None,
        brand_names=doc.get("brand_names") or [],
    )


def _not_found() -> ApiError:
    return ApiError(404, "project_not_found", "Project not found")


def _store_unavailable() -> ApiError:
    return ApiError(503, "store_unavailable", "Projects are temporarily unavailable. Try again shortly.")


_ERRORS = {
    401: {"description": "Not signed in"},
    404: {"description": "Project not found or not accessible"},
    503: {"description": "Project store unavailable"},
}


@router.post("", response_model=ProjectResponse, status_code=201, responses=_ERRORS)
async def create_project(body: ProjectCreate, user: dict = Depends(get_current_user)):
    try:
        doc = await project_repo.create(user["sub"], body.name, body.description, body.brand_names)
    except PyMongoError:
        # A project that was not saved is never reported as created.
        logger.exception("Project insert failed")
        raise _store_unavailable()
    return _view(doc, user["sub"])


@router.get("", response_model=ProjectPage, responses={**_ERRORS, 400: {"description": "Invalid cursor"}})
async def list_projects(
    user: dict = Depends(get_current_user),
    lifecycle: Literal["active", "archived"] = "active",
    scope: Literal["owned", "assigned"] = "owned",
    sort: Literal["updated", "name"] = "updated",
    q: str = Query(default="", max_length=project_repo.MAX_QUERY_LENGTH),
    limit: int = Query(default=project_repo.DEFAULT_PAGE_SIZE, ge=1, le=project_repo.MAX_PAGE_SIZE),
    cursor: str | None = Query(default=None, max_length=project_repo.MAX_CURSOR_LENGTH),
):
    """A page of the caller's projects. Search matches a substring of the name,
    case-insensitively; it is an escaped literal, never a pattern."""
    try:
        docs, next_cursor = await project_repo.list_page(
            user["sub"], scope=scope, lifecycle=lifecycle, sort=sort,
            q=q.strip(), limit=limit, cursor=cursor,
        )
    except project_repo.InvalidCursor:
        raise ApiError(400, "invalid_cursor", "This list position is no longer valid. Start again from the first page.")
    except PyMongoError:
        logger.exception("Project list failed")
        raise _store_unavailable()
    return ProjectPage(items=[_view(d, user["sub"]) for d in docs], next_cursor=next_cursor)


@router.get("/summary", response_model=ProjectSummary, responses=_ERRORS)
async def project_summary(user: dict = Depends(get_current_user)):
    """Counts of the caller's own projects per state, plus legacy projects
    assigned to them. Real counts from the store; nothing is estimated."""
    try:
        return ProjectSummary(**await project_repo.summary(user["sub"]))
    except PyMongoError:
        logger.exception("Project summary failed")
        raise _store_unavailable()


# --- retired marketplace workflow (ADR 0008) ---------------------------------

def _retired() -> ApiError:
    return ApiError(
        410, "endpoint_retired",
        "This endpoint was retired with the project marketplace in upgrade Phase 2 "
        "(docs/architecture/decisions/0008-retire-project-marketplace.md).",
    )


@router.get("/marketplace", deprecated=True, status_code=410)
async def retired_marketplace():
    raise _retired()


@router.patch("/{project_id}/accept", deprecated=True, status_code=410)
@router.post("/{project_id}/upload-init", deprecated=True, status_code=410)
@router.post("/{project_id}/review", deprecated=True, status_code=410)
@router.post("/{project_id}/chat", deprecated=True, status_code=410)
async def retired_project_action(project_id: str):
    raise _retired()


# --- one project --------------------------------------------------------------

async def _readable_or_404(project_id: str, username: str) -> dict:
    if not project_repo.is_project_id(project_id):
        raise _not_found()
    try:
        doc = await project_repo.get_readable(project_id, username)
    except PyMongoError:
        logger.exception("Project read failed")
        raise _store_unavailable()
    if doc is None:
        raise _not_found()
    return doc


@router.get("/{project_id}", response_model=ProjectResponse, responses=_ERRORS)
async def get_project(project_id: str, user: dict = Depends(get_current_user)):
    return _view(await _readable_or_404(project_id, user["sub"]), user["sub"])


async def _mutate(project_id: str, user: dict, *, revision: int, lifecycle: str,
                  changes: dict) -> ProjectResponse:
    """Conditional write; on a miss, explain it only to someone allowed to know."""
    username = user["sub"]
    if not project_repo.is_project_id(project_id):
        raise _not_found()
    try:
        doc = await project_repo.conditional_update(
            project_id, username, revision=revision, lifecycle=lifecycle, changes=changes
        )
        if doc is not None:
            return _view(doc, username)
        current = await project_repo.get_readable(project_id, username)
    except PyMongoError:
        logger.exception("Project update failed")
        raise _store_unavailable()
    if current is None:
        logger.warning("Denied a project change by a non-participant")
        raise _not_found()
    if current.get("owner") != username:
        raise ApiError(403, "read_only", "This project is shared with you read-only.")
    if current["lifecycle"] != lifecycle:
        raise ApiError(
            409, "lifecycle_conflict",
            "This project is archived. Restore it before editing."
            if current["lifecycle"] == project_repo.ARCHIVED
            else "This project is already active.",
            headers={"X-Current-Revision": str(current["revision"])},
        )
    raise ApiError(
        409, "revision_conflict",
        "This project was changed elsewhere. Reload it and try again.",
        headers={"X-Current-Revision": str(current["revision"])},
    )


_MUTATION_ERRORS = {**_ERRORS, 403: {"description": "Read-only access"},
                    409: {"description": "Stale revision or wrong state"}}


@router.patch("/{project_id}", response_model=ProjectResponse, responses=_MUTATION_ERRORS)
async def update_project(project_id: str, body: ProjectUpdate,
                         user: dict = Depends(get_current_user)):
    """Edit name and/or description. Archived projects must be restored first."""
    changes: dict = {}
    if body.name is not None:
        changes["name"] = body.name
        changes["name_key"] = project_repo.name_key(body.name)
    if body.description is not None:
        changes["description"] = body.description
    if body.brand_names is not None:
        changes["brand_names"] = body.brand_names
    if not changes:
        raise ApiError(422, "nothing_to_update", "Provide a name, a description or brand names to change.")
    return await _mutate(project_id, user, revision=body.revision,
                         lifecycle=project_repo.ACTIVE, changes=changes)


@router.post("/{project_id}/archive", response_model=ProjectResponse, responses=_MUTATION_ERRORS)
async def archive_project(project_id: str, body: RevisionBody,
                          user: dict = Depends(get_current_user)):
    """Archive: hidden from the active list, kept intact, restorable. Nothing
    attached to the project is deleted (there is no permanent delete)."""
    return await _mutate(
        project_id, user, revision=body.revision, lifecycle=project_repo.ACTIVE,
        changes={"lifecycle": project_repo.ARCHIVED, "archived_at": project_repo._now()},
    )


@router.post("/{project_id}/restore", response_model=ProjectResponse, responses=_MUTATION_ERRORS)
async def restore_project(project_id: str, body: RevisionBody,
                          user: dict = Depends(get_current_user)):
    return await _mutate(
        project_id, user, revision=body.revision, lifecycle=project_repo.ARCHIVED,
        changes={"lifecycle": project_repo.ACTIVE, "archived_at": None},
    )
