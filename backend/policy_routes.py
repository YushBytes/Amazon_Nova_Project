"""Brand policy routes (upgrade Phase 4, ADR 0010).

Policies are private to their owner: every lookup is owner-scoped and a
policy the caller does not own is "404 Policy not found", identical for a
malformed id, a missing policy and someone else's. Mutations are conditional
on the policy's `revision` (409 revision_conflict on a stale one).

    GET   /policies                        the caller's policies (active|archived)
    POST  /policies                        create (empty draft)
    POST  /policies/preview                validate rules without saving
    GET   /policies/{id}                   draft, versions, usage
    PATCH /policies/{id}                   edit name/description/draft rules
    POST  /policies/{id}/publish           snapshot the draft as version n+1
    GET   /policies/{id}/versions/{n}      one immutable published version
    POST  /policies/{id}/archive|restore
    POST  /projects/{id}/policy            pin a project to a published version
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo.errors import PyMongoError

import brand_policy
import policy_repo
import project_repo
import projects
from api_errors import ApiError
from auth import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(tags=["policies"])

_STRICT = ConfigDict(extra="forbid")


def _name(value: str) -> str:
    return brand_policy._clean_text(value, field="name", maximum=brand_policy.NAME_MAX,
                                    required=True)


def _description(value: str) -> str:
    return brand_policy._clean_text(value, field="description",
                                    maximum=brand_policy.POLICY_DESCRIPTION_MAX, required=False)


class PolicyCreate(BaseModel):
    model_config = _STRICT
    name: str = Field(max_length=brand_policy.NAME_MAX * 2)
    description: str = Field(default="", max_length=brand_policy.POLICY_DESCRIPTION_MAX * 2)

    @field_validator("name")
    @classmethod
    def _n(cls, value: str) -> str:
        return _name(value)

    @field_validator("description")
    @classmethod
    def _d(cls, value: str) -> str:
        return _description(value)


class PolicyUpdate(BaseModel):
    model_config = _STRICT
    revision: int = Field(ge=1)
    name: str | None = Field(default=None, max_length=brand_policy.NAME_MAX * 2)
    description: str | None = Field(default=None,
                                    max_length=brand_policy.POLICY_DESCRIPTION_MAX * 2)
    # Validated by brand_policy.validate_rules (rule-level messages), not here.
    rules: list[dict] | None = Field(default=None, max_length=brand_policy.MAX_RULES * 2)

    @field_validator("name")
    @classmethod
    def _n(cls, value):
        return None if value is None else _name(value)

    @field_validator("description")
    @classmethod
    def _d(cls, value):
        return None if value is None else _description(value)


class RulesBody(BaseModel):
    model_config = _STRICT
    rules: list[dict] = Field(max_length=brand_policy.MAX_RULES * 2)


class RevisionBody(BaseModel):
    model_config = _STRICT
    revision: int = Field(ge=1)


class RuleView(BaseModel):
    rule_id: str
    kind: brand_policy.Kind
    title: str
    description: str
    category: str
    severity: brand_policy.Severity
    check: brand_policy.MediaCheck | None = None
    value: float | str | None = None
    phrases: list[str] | None = None
    phrase_mode: brand_policy.PhraseMode | None = None
    allowed_phrases: list[str] | None = None


class RuleCounts(BaseModel):
    model_judged: int
    deterministic: int
    not_checked: int


class IssueView(BaseModel):
    rule_index: int | None = None
    field: str | None = None
    message: str


class PreviewView(BaseModel):
    valid: bool
    issues: list[IssueView]
    counts: RuleCounts
    compiled_chars: int
    max_compiled_chars: int
    max_rules: int


class VersionSummary(BaseModel):
    version: int
    published_at: datetime
    rule_count: int
    content_sha256: str


class PolicyView(BaseModel):
    policy_id: str
    name: str
    description: str
    lifecycle: Literal["active", "archived"]
    revision: int
    latest_version: int
    draft_rules: list[RuleView]
    draft_counts: RuleCounts
    # True when the draft differs from the newest published version.
    unpublished_changes: bool
    versions: list[VersionSummary]
    projects_using: int
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None


class PolicySummaryView(BaseModel):
    policy_id: str
    name: str
    description: str
    lifecycle: Literal["active", "archived"]
    latest_version: int
    rule_count: int
    updated_at: datetime


class PolicyList(BaseModel):
    items: list[PolicySummaryView]


class VersionView(BaseModel):
    policy_id: str
    version: int
    name: str
    description: str
    rules: list[RuleView]
    counts: RuleCounts
    content_sha256: str
    template_version: str
    published_at: datetime


class AssignPolicy(BaseModel):
    model_config = _STRICT
    revision: int = Field(ge=1)
    policy_id: str | None = None
    version: int | None = Field(default=None, ge=1)


def _not_found() -> ApiError:
    return ApiError(404, "policy_not_found", "Policy not found")


def _unavailable() -> ApiError:
    return ApiError(503, "store_unavailable", "Policies are temporarily unavailable. Try again shortly.")


_ERRORS = {401: {"description": "Not signed in"}, 404: {"description": "Policy not found"},
           503: {"description": "Policy store unavailable"}}
_MUTATION_ERRORS = {**_ERRORS, 409: {"description": "Stale revision or wrong state"},
                    422: {"description": "Invalid rules"}}


async def _owned(policy_id: str, owner: str) -> dict:
    if not policy_repo.is_policy_id(policy_id):
        raise _not_found()
    try:
        doc = await policy_repo.get_owned(policy_id, owner)
    except PyMongoError:
        logger.exception("Policy read failed")
        raise _unavailable()
    if doc is None:
        raise _not_found()
    return doc


def _counts(rules) -> RuleCounts:
    return RuleCounts(**brand_policy.classify(rules))


async def _view(doc: dict, owner: str) -> PolicyView:
    try:
        versions = await policy_repo.list_versions(doc["policy_id"], owner)
        using = await policy_repo.projects_using(doc["policy_id"], owner)
    except PyMongoError:
        logger.exception("Policy read failed")
        raise _unavailable()
    rules = doc.get("draft_rules") or []
    latest = versions[0] if versions else None
    unpublished = latest is None or latest["content_sha256"] != brand_policy.content_sha256(
        rules, doc["name"], doc.get("description") or "")
    return PolicyView(
        policy_id=doc["policy_id"], name=doc["name"], description=doc.get("description") or "",
        lifecycle=doc["lifecycle"], revision=doc["revision"],
        latest_version=int(latest["version"]) if latest else 0,
        draft_rules=[RuleView(**r) for r in rules], draft_counts=_counts(rules),
        unpublished_changes=bool(rules) and unpublished,
        versions=[VersionSummary(version=v["version"], published_at=projects._utc(v["published_at"]),
                                 rule_count=len(v["rules"]), content_sha256=v["content_sha256"])
                  for v in versions],
        projects_using=using,
        created_at=projects._utc(doc["created_at"]), updated_at=projects._utc(doc["updated_at"]),
        archived_at=projects._utc(doc.get("archived_at")),
    )


async def _explain_miss(policy_id: str, owner: str, lifecycle: str) -> ApiError:
    current = await _owned(policy_id, owner)
    if current["lifecycle"] != lifecycle:
        return ApiError(409, "lifecycle_conflict",
                        "This policy is archived. Restore it before changing it."
                        if current["lifecycle"] == policy_repo.ARCHIVED
                        else "This policy is already active.",
                        headers={"X-Current-Revision": str(current["revision"])})
    return ApiError(409, "revision_conflict",
                    "This policy was changed elsewhere. Reload it and try again.",
                    headers={"X-Current-Revision": str(current["revision"])})


def _invalid(issues) -> ApiError:
    first = issues[0]
    where = f"Rule {first.rule_index + 1}: " if first.rule_index is not None else ""
    more = f" ({len(issues) - 1} more problem(s))" if len(issues) > 1 else ""
    return ApiError(422, "invalid_rules", f"{where}{first.message}{more}")


@router.get("/policies", response_model=PolicyList, responses=_ERRORS)
async def list_policies(lifecycle: Literal["active", "archived"] = Query(default="active"),
                        user: dict = Depends(get_current_user)):
    try:
        docs = await policy_repo.list_owned(user["sub"], lifecycle)
    except PyMongoError:
        logger.exception("Policy list failed")
        raise _unavailable()
    return PolicyList(items=[PolicySummaryView(
        policy_id=d["policy_id"], name=d["name"], description=d.get("description") or "",
        lifecycle=d["lifecycle"], latest_version=int(d.get("latest_version") or 0),
        rule_count=len(d.get("draft_rules") or []), updated_at=projects._utc(d["updated_at"]),
    ) for d in docs])


@router.post("/policies", response_model=PolicyView, status_code=201, responses=_MUTATION_ERRORS)
async def create_policy(body: PolicyCreate, user: dict = Depends(get_current_user)):
    try:
        if await policy_repo.count_owned(user["sub"]) >= policy_repo.MAX_POLICIES_PER_ACCOUNT:
            raise ApiError(409, "policy_limit",
                           f"An account can hold at most {policy_repo.MAX_POLICIES_PER_ACCOUNT} policies.")
        doc = await policy_repo.create(user["sub"], body.name, body.description)
    except PyMongoError:
        logger.exception("Policy create failed")
        raise _unavailable()
    return await _view(doc, user["sub"])


@router.post("/policies/preview", response_model=PreviewView, responses=_ERRORS)
async def preview_rules(body: RulesBody, user: dict = Depends(get_current_user)):
    """Validate a rule list and measure its compiled size. Saves nothing."""
    rules, issues = brand_policy.validate_rules(body.rules)
    compiled = len(brand_policy.compile_instructions(rules)) if rules else 0
    return PreviewView(valid=not issues, issues=[IssueView(**i.model_dump()) for i in issues],
                       counts=_counts(rules), compiled_chars=compiled,
                       max_compiled_chars=brand_policy.MAX_COMPILED_CHARS,
                       max_rules=brand_policy.MAX_RULES)


@router.get("/policies/{policy_id}", response_model=PolicyView, responses=_ERRORS)
async def get_policy(policy_id: str, user: dict = Depends(get_current_user)):
    return await _view(await _owned(policy_id, user["sub"]), user["sub"])


@router.patch("/policies/{policy_id}", response_model=PolicyView, responses=_MUTATION_ERRORS)
async def update_policy(policy_id: str, body: PolicyUpdate,
                        user: dict = Depends(get_current_user)):
    """Edit the draft. Published versions are never changed by this."""
    await _owned(policy_id, user["sub"])
    changes: dict = {}
    if body.name is not None:
        changes["name"] = body.name
    if body.description is not None:
        changes["description"] = body.description
    if body.rules is not None:
        rules, issues = brand_policy.validate_rules(body.rules)
        if issues:
            raise _invalid(issues)
        changes["draft_rules"] = [r.stored() for r in rules]
    if not changes:
        raise ApiError(422, "nothing_to_update", "Provide a name, description or rules to change.")
    try:
        doc = await policy_repo.conditional_update(
            policy_id, user["sub"], revision=body.revision, lifecycle=policy_repo.ACTIVE,
            changes=changes)
        if doc is None:
            raise await _explain_miss(policy_id, user["sub"], policy_repo.ACTIVE)
    except PyMongoError:
        logger.exception("Policy update failed")
        raise _unavailable()
    return await _view(doc, user["sub"])


@router.post("/policies/{policy_id}/publish", response_model=PolicyView,
             responses=_MUTATION_ERRORS)
async def publish_policy(policy_id: str, body: RevisionBody,
                         user: dict = Depends(get_current_user)):
    """Snapshot the draft as the next immutable version."""
    doc = await _owned(policy_id, user["sub"])
    if doc["revision"] != body.revision or doc["lifecycle"] != policy_repo.ACTIVE:
        raise await _explain_miss(policy_id, user["sub"], policy_repo.ACTIVE)
    rules = doc.get("draft_rules") or []
    if not rules:
        raise ApiError(422, "empty_policy", "Add at least one rule before publishing.")
    _, issues = brand_policy.validate_rules(rules)
    if issues:
        raise _invalid(issues)
    try:
        published = await policy_repo.publish(doc, user["sub"])
        if published is None:
            raise await _explain_miss(policy_id, user["sub"], policy_repo.ACTIVE)
    except PyMongoError:
        logger.exception("Policy publish failed")
        raise _unavailable()
    logger.info("Published policy version %d", published[1]["version"])
    return await _view(published[0], user["sub"])


@router.get("/policies/{policy_id}/versions/{version}", response_model=VersionView,
            responses=_ERRORS)
async def get_policy_version(policy_id: str, version: int,
                             user: dict = Depends(get_current_user)):
    await _owned(policy_id, user["sub"])
    try:
        doc = await policy_repo.get_version(policy_id, version, user["sub"])
    except PyMongoError:
        logger.exception("Policy version read failed")
        raise _unavailable()
    if doc is None:
        raise ApiError(404, "policy_version_not_found", "That version of the policy does not exist.")
    return VersionView(
        policy_id=doc["policy_id"], version=doc["version"], name=doc["name"],
        description=doc.get("description") or "", rules=[RuleView(**r) for r in doc["rules"]],
        counts=_counts(doc["rules"]), content_sha256=doc["content_sha256"],
        template_version=doc["template_version"],
        published_at=projects._utc(doc["published_at"]),
    )


@router.post("/policies/{policy_id}/archive", response_model=PolicyView,
             responses=_MUTATION_ERRORS)
async def archive_policy(policy_id: str, body: RevisionBody,
                         user: dict = Depends(get_current_user)):
    """Archive. Refused while a project pins it; published versions are kept."""
    await _owned(policy_id, user["sub"])
    try:
        using = await policy_repo.projects_using(policy_id, user["sub"])
        if using:
            raise ApiError(409, "policy_in_use",
                           f"{using} project(s) use this policy. Assign them another "
                           "policy (or none) before archiving it.")
        doc = await policy_repo.conditional_update(
            policy_id, user["sub"], revision=body.revision, lifecycle=policy_repo.ACTIVE,
            changes={"lifecycle": policy_repo.ARCHIVED, "archived_at": policy_repo._now()})
        if doc is None:
            raise await _explain_miss(policy_id, user["sub"], policy_repo.ACTIVE)
    except PyMongoError:
        logger.exception("Policy archive failed")
        raise _unavailable()
    return await _view(doc, user["sub"])


@router.post("/policies/{policy_id}/restore", response_model=PolicyView,
             responses=_MUTATION_ERRORS)
async def restore_policy(policy_id: str, body: RevisionBody,
                         user: dict = Depends(get_current_user)):
    await _owned(policy_id, user["sub"])
    try:
        doc = await policy_repo.conditional_update(
            policy_id, user["sub"], revision=body.revision, lifecycle=policy_repo.ARCHIVED,
            changes={"lifecycle": policy_repo.ACTIVE, "archived_at": None})
        if doc is None:
            raise await _explain_miss(policy_id, user["sub"], policy_repo.ARCHIVED)
    except PyMongoError:
        logger.exception("Policy restore failed")
        raise _unavailable()
    return await _view(doc, user["sub"])


@router.post("/projects/{project_id}/policy", response_model=projects.ProjectResponse,
            responses={**_MUTATION_ERRORS, 403: {"description": "Read-only access"}})
async def assign_policy(project_id: str, body: AssignPolicy,
                        user: dict = Depends(get_current_user)):
    """Pin the project to one published version, or to none (baseline).

    Applies to analyses STARTED after the change; a queued or running job
    keeps the version it was started with.
    """
    pin = None
    if body.policy_id is not None or body.version is not None:
        if body.policy_id is None or body.version is None:
            raise ApiError(422, "invalid_assignment", "Give both a policy and a version, or neither.")
        policy = await _owned(body.policy_id, user["sub"])
        if policy["lifecycle"] != policy_repo.ACTIVE:
            raise ApiError(409, "policy_archived", "Archived policies cannot be assigned.")
        try:
            version = await policy_repo.get_version(body.policy_id, body.version, user["sub"])
        except PyMongoError:
            logger.exception("Policy version read failed")
            raise _unavailable()
        if version is None:
            raise ApiError(404, "policy_version_not_found",
                           "That version of the policy does not exist.")
        pin = {"policy_id": body.policy_id, "version": body.version, "name": version["name"]}
    return await projects._mutate(project_id, user, revision=body.revision,
                                  lifecycle=project_repo.ACTIVE, changes={"policy": pin})
