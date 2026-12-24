"""Accounts, browser sessions, CSRF, media tokens and authorization dependencies.

Upgrade Phase 2 (ADR 0007) replaced the stateless bearer JWT with opaque
server-side sessions (`sessions.py`) carried in an HttpOnly cookie:

  * Sign-in, sign-up, password change and "sign out other sessions" each issue
    a NEW session; a session value is never accepted from the client.
  * Every cookie-authenticated POST/PUT/PATCH/DELETE must carry the session's
    CSRF token in `X-CSRF-Token` (compared in constant time). The trusted
    `Origin` check for every unsafe request lives in `app.py`.
  * A password change or "sign out other sessions" increments the account's
    `auth_epoch` with a conditional write, which invalidates every earlier
    session, including one created concurrently from the old password.
  * PyJWT is used ONLY for media tokens: short-lived grants for one video,
    bound to the session that minted them (a `<video>` element cannot send a
    cookie-independent header, and the API host may differ from the app host).

Kept from Phase 3: Argon2id hashing with transparent legacy SHA-256 upgrade,
server-assigned roles, generic authentication failures, `require_roles`.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Callable

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import HashingError, InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.security import APIKeyCookie
from limits import parse as parse_limit
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

import account_tokens
import sessions
from api_errors import ApiError
from config import DEFAULT_SIGNUP_ROLE, VALID_ROLES, get_settings
from db import get_database

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

# argon2-cffi defaults are Argon2id with time_cost=3, memory_cost=64 MiB,
# parallelism=4, which is a reasonable interactive-login profile. Parameters
# live in one place so they can be raised later without touching call sites.
_password_hasher = PasswordHasher()

# A legacy record is exactly 64 lowercase hex characters: the hexdigest of the
# previous unsalted SHA-256 scheme. Anchored so a malformed or attacker-chosen
# value cannot be mistaken for a legacy hash.
_LEGACY_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

# Argon2 encoded hashes are self-describing and start with the variant.
_ARGON2_PREFIX = "$argon2"


def hash_password(password: str) -> str:
    """Return an Argon2id encoded hash (includes salt and parameters)."""
    return _password_hasher.hash(password)


def _legacy_sha256_hexdigest(password: str) -> str:
    """The previous, insecure scheme. Retained only to verify old records."""
    return hashlib.sha256(password.encode()).hexdigest()


def is_legacy_hash(stored: object) -> bool:
    """True only for a value that is unambiguously an old SHA-256 hexdigest."""
    return isinstance(stored, str) and bool(_LEGACY_SHA256_RE.fullmatch(stored))


def is_argon2_hash(stored: object) -> bool:
    return isinstance(stored, str) and stored.startswith(_ARGON2_PREFIX)


class PasswordCheck:
    """Outcome of verifying a password against a stored hash.

    `needs_rehash` is True when the password was correct but the stored hash
    should be replaced, either because it used the legacy scheme or because the
    Argon2 parameters have since changed.
    """

    __slots__ = ("ok", "needs_rehash", "was_legacy")

    def __init__(self, ok: bool, needs_rehash: bool = False, was_legacy: bool = False):
        self.ok = ok
        self.needs_rehash = needs_rehash
        self.was_legacy = was_legacy

    def __bool__(self) -> bool:
        return self.ok


def check_password(password: str, stored: object) -> PasswordCheck:
    """Verify `password` against `stored`, reporting whether a rehash is due.

    Recognises exactly two formats. Anything else (None, empty, truncated, a
    bcrypt hash, arbitrary text) is rejected outright rather than being
    guessed at, so a malformed record can never authenticate.
    """
    if is_argon2_hash(stored):
        try:
            _password_hasher.verify(stored, password)  # type: ignore[arg-type]
        except VerifyMismatchError:
            return PasswordCheck(False)
        except (InvalidHashError, HashingError):
            # Stored value claims to be Argon2 but cannot be parsed.
            logger.warning("Stored password hash is malformed; rejecting login")
            return PasswordCheck(False)
        # Parameters may have been raised since this hash was written.
        try:
            needs = _password_hasher.check_needs_rehash(stored)  # type: ignore[arg-type]
        except Exception:  # pragma: no cover - defensive
            needs = False
        return PasswordCheck(True, needs_rehash=needs)

    if is_legacy_hash(stored):
        # Constant-time comparison of the legacy digests.
        matched = hmac.compare_digest(
            _legacy_sha256_hexdigest(password), stored  # type: ignore[arg-type]
        )
        if not matched:
            return PasswordCheck(False)
        return PasswordCheck(True, needs_rehash=True, was_legacy=True)

    # Unrecognised format: refuse rather than fall through to a weaker check.
    return PasswordCheck(False)


# Argon2id deliberately costs ~64 MiB and tens of milliseconds. Called directly
# in an async route it would block the event loop, so every other request -
# including health probes - would wait behind each sign-in. argon2-cffi releases
# the GIL, so the thread pool also lets several hashes run in parallel.
async def hash_password_async(password: str) -> str:
    return await run_in_threadpool(hash_password, password)


async def check_password_async(password: str, stored: object) -> "PasswordCheck":
    return await run_in_threadpool(check_password, password, stored)


def verify_password(password: str, hashed: object) -> bool:
    """Backwards-compatible boolean wrapper around check_password."""
    return bool(check_password(password, hashed))

# ---------------------------------------------------------------------------
# Media tokens (PyJWT)
# ---------------------------------------------------------------------------

SCOPE_MEDIA = "media"
TOKEN_ISSUER = "novaflow"
MEDIA_AUDIENCE = "novaflow-playback"
_MEDIA_REQUIRED_CLAIMS = ["exp", "iat", "iss", "aud", "sub", "scope", "vid", "sid"]


def create_media_token(username: str, video_id: str, session_id: str) -> str:
    """Mint a short-lived token that grants read access to one video only.

    Bound to the session that minted it: playback re-checks that session, so
    signing out, a password change or "sign out other sessions" ends playback
    access too, not just the media token's own expiry.
    """
    settings = get_settings()
    now = datetime.now(timezone.utc)
    claims = {
        "iss": TOKEN_ISSUER,
        "aud": MEDIA_AUDIENCE,
        "sub": username,
        "scope": SCOPE_MEDIA,
        "vid": video_id,
        "sid": session_id,
        "iat": now,
        "exp": now + timedelta(minutes=settings.media_token_ttl_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)


# One generic message for every authentication failure, so responses cannot be
# used to distinguish "expired" from "bad signature" from "unknown user".
def _not_authenticated() -> ApiError:
    return ApiError(
        status.HTTP_401_UNAUTHORIZED, "not_authenticated", "Could not validate credentials"
    )


def decode_media_token(token: str) -> dict:
    """Validate a media token and return its claims, or raise a generic 401.

    The accepted algorithm is pinned to the configured one, so a header that
    advertises another algorithm - including "none" - is rejected before any
    signature check. Issuer, audience and every claim are required.
    """
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            audience=MEDIA_AUDIENCE,
            issuer=TOKEN_ISSUER,
            options={"require": _MEDIA_REQUIRED_CLAIMS},
        )
    except jwt.PyJWTError:
        # Logged without the token itself.
        logger.info("Rejected a media token that failed validation")
        raise _not_authenticated()
    if payload.get("scope") != SCOPE_MEDIA:
        raise _not_authenticated()
    for claim in ("sub", "vid", "sid"):
        value = payload.get(claim)
        if not isinstance(value, str) or not value.strip():
            raise _not_authenticated()
    return payload


# ---------------------------------------------------------------------------
# Session dependencies
# ---------------------------------------------------------------------------

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
CSRF_HEADER = "X-CSRF-Token"

# Declares the cookie in OpenAPI. auto_error=False: the dependency below gives
# the uniform 401 itself.
session_cookie = APIKeyCookie(name=get_settings().session_cookie_name, auto_error=False)


def _service_unavailable() -> ApiError:
    return ApiError(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "auth_unavailable",
        "Sign-in is temporarily unavailable. Try again shortly.",
    )


def _csrf_ok(request: Request, session: sessions.Session) -> bool:
    supplied = request.headers.get(CSRF_HEADER, "")
    return hmac.compare_digest(supplied.encode("utf-8"), session.csrf_token.encode("utf-8"))


async def _resolve_session(token: str | None):
    try:
        return await sessions.resolve(token)
    except sessions.SessionStoreUnavailable:
        # A database outage is not a sign-out: answer 503 so the browser keeps
        # its session and retries, rather than treating it as expired.
        raise _service_unavailable()


async def get_current_user(
    request: Request, token: str | None = Depends(session_cookie)
) -> dict:
    """Resolve the caller from the session cookie, or raise.

    Returns {"sub": username, "role": role, "sid": session id}. The role is
    read from the account record on every request, so a role change applies
    immediately. Unsafe methods must also present the session's CSRF token.
    """
    resolved = await _resolve_session(token)
    if resolved is None:
        raise _not_authenticated()
    session, user = resolved
    role = user.get("role")
    if role not in VALID_ROLES:
        logger.error("Account has an unrecognised stored role; refusing the session")
        raise _not_authenticated()
    if request.method not in SAFE_METHODS and not _csrf_ok(request, session):
        raise ApiError(status.HTTP_403_FORBIDDEN, "csrf_failed", "CSRF token missing or invalid")
    request.state.session = session
    request.state.user = user
    return {"sub": session.username, "role": role, "sid": session.id}


def require_roles(*roles: str) -> Callable:
    """Build a dependency that admits only the given roles.

    The role comes from stored account data, never from a request body.
    """
    allowed = frozenset(roles)
    unknown = allowed - VALID_ROLES
    if unknown:
        raise ValueError(f"unknown role(s) in require_roles: {sorted(unknown)}")

    async def _dependency(user: dict = Depends(get_current_user)) -> dict:
        if user.get("role") not in allowed:
            raise ApiError(
                status.HTTP_403_FORBIDDEN, "forbidden", "Insufficient role for this operation"
            )
        return user

    return _dependency


def _set_session_cookie(response: Response, token: str, expires_at: datetime) -> None:
    settings = get_settings()
    max_age = max(0, int((expires_at - datetime.now(timezone.utc)).total_seconds()))
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=max_age,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="strict",
    )


def _clear_session_cookie(response: Response) -> None:
    # Same attributes as when set, or some browsers keep the original cookie.
    settings = get_settings()
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        secure=settings.session_cookie_secure,
        httponly=True,
        samesite="strict",
    )


# ---------------------------------------------------------------------------
# Account input rules
# ---------------------------------------------------------------------------

# New passwords: long passphrases welcome, no composition rules, never
# truncated (Argon2 hashes the full input). The upper bound limits the work an
# unauthenticated request can cause.
NEW_PASSWORD_MIN = 12
NEW_PASSWORD_MAX = 256
# Existing passwords may predate the policy, so sign-in only bounds the size.
LOGIN_PASSWORD_MAX = 1024

EMAIL_MAX = 254
# Conservative: ASCII local part without quoting, dotted ASCII domain with a
# 2-63 letter TLD. Rejects some valid but rare addresses (quoted local parts,
# IP literals, internationalised domains) rather than accepting junk. Format
# says nothing about whether the mailbox exists or belongs to the user.
_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}"
    r"@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$"
)

DISPLAY_NAME_MAX = 80

# Internal account ids for accounts created from Phase 2 on. Stored in the
# `username` field, which is the immutable ownership key on videos, projects
# and remediations; it is never a sign-in credential for these accounts.
_INTERNAL_ID_RE = re.compile(r"^usr_[0-9a-f]{32}$")


def normalize_email(value: str) -> str | None:
    """Trim and lowercase, then validate. None if it is not an acceptable address.

    Lowercasing the local part is a simplification: RFC 5321 lets a server
    treat `Bob@` and `bob@` as different mailboxes, almost none do.
    """
    candidate = value.strip().lower()
    if len(candidate) > EMAIL_MAX or not _EMAIL_RE.fullmatch(candidate):
        return None
    return candidate


def clean_display_name(value: str) -> str:
    name = value.strip()
    if not 1 <= len(name) <= DISPLAY_NAME_MAX:
        raise ValueError(f"display name must be 1 to {DISPLAY_NAME_MAX} characters")
    if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in name):
        raise ValueError("display name must not contain control characters")
    return name


def new_internal_id() -> str:
    return "usr_" + secrets.token_hex(16)


# ---------------------------------------------------------------------------
# Per-account sign-in throttle
# ---------------------------------------------------------------------------

# Complements the per-address limit in rate_limit.py: counts FAILED sign-ins
# for one login identifier from any address. Moving window, never a lockout.
# shortcut: in-process memory, like the per-address limiter; multiply by the
# process count. A shared store (Redis) is a Phase 11 decision.
_account_storage = MemoryStorage()
_account_limiter = MovingWindowRateLimiter(_account_storage)


def _account_key(login: str) -> str:
    # Hashed so identifiers never sit in memory dumps or logs verbatim.
    return hashlib.sha256(login.strip().lower().encode("utf-8")).hexdigest()


def reset_account_throttle() -> None:
    _account_storage.reset()


async def _account_allowed(limit, key: str) -> bool:
    """Per-account failure budget, shared across processes in production."""
    from config import load_rate_limit_backend

    if load_rate_limit_backend() == "mongodb":
        try:
            import shared_limits

            return await shared_limits.test(limit, "acct", key)
        except Exception:
            logger.warning("Shared account throttle unavailable; using the per-process limit")
    return _account_limiter.test(limit, key)


async def _account_failure(limit, key: str) -> None:
    from config import load_rate_limit_backend

    if load_rate_limit_backend() == "mongodb":
        try:
            import shared_limits

            await shared_limits.hit(limit, "acct", key)
            return
        except Exception:
            logger.warning("Shared account throttle unavailable; using the per-process limit")
    _account_limiter.hit(limit, key)


def _account_limit():
    return parse_limit(get_settings().login_failures_per_account.split(";")[0])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

_STRICT = ConfigDict(extra="forbid")


class SignupRequest(BaseModel):
    """Public registration. Unknown fields - including `role` - are refused."""

    model_config = _STRICT
    email: str = Field(max_length=EMAIL_MAX)
    password: str = Field(min_length=NEW_PASSWORD_MIN, max_length=NEW_PASSWORD_MAX)
    display_name: str = Field(max_length=DISPLAY_NAME_MAX * 2)
    invite: str | None = Field(default=None, max_length=account_tokens.MAX_LENGTH)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        normalized = normalize_email(value)
        if normalized is None:
            raise ValueError("enter a valid email address")
        return normalized

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, value: str) -> str:
        return clean_display_name(value)


class LoginRequest(BaseModel):
    """`login` is an email address, or a legacy (pre-Phase 2) username."""

    model_config = _STRICT
    login: str = Field(min_length=1, max_length=EMAIL_MAX)
    password: str = Field(min_length=1, max_length=LOGIN_PASSWORD_MAX)


class ProfileUpdate(BaseModel):
    model_config = _STRICT
    display_name: str = Field(max_length=DISPLAY_NAME_MAX * 2)

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, value: str) -> str:
        return clean_display_name(value)


class PasswordChange(BaseModel):
    model_config = _STRICT
    current_password: str = Field(min_length=1, max_length=LOGIN_PASSWORD_MAX)
    new_password: str = Field(min_length=NEW_PASSWORD_MIN, max_length=NEW_PASSWORD_MAX)


class PasswordRecovery(BaseModel):
    model_config = _STRICT
    token: str = Field(min_length=1, max_length=account_tokens.MAX_LENGTH)
    new_password: str = Field(min_length=NEW_PASSWORD_MIN, max_length=NEW_PASSWORD_MAX)


class AccountResponse(BaseModel):
    id: str
    email: str | None
    display_name: str
    role: str
    created_at: datetime | None


class AccountDetailResponse(AccountResponse):
    active_sessions: int


class SessionResponse(BaseModel):
    user: AccountResponse
    csrf_token: str
    expires_at: datetime


def _account(user: dict) -> AccountResponse:
    created = user.get("created_at")
    if isinstance(created, datetime) and created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return AccountResponse(
        id=user["username"],
        email=user.get("email"),
        # Legacy accounts have no display name; their username is what they know.
        display_name=user.get("display_name") or user["username"],
        role=user["role"],
        created_at=created,
    )


async def _start_session(response: Response, user: dict) -> SessionResponse:
    try:
        token, session = await sessions.create(user["username"], user.get("auth_epoch", 0))
    except sessions.SessionStoreUnavailable:
        raise _service_unavailable()
    _set_session_cookie(response, token, session.expires_at)
    return SessionResponse(
        user=_account(user), csrf_token=session.csrf_token, expires_at=session.expires_at
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/auth", tags=["auth"])

_AUTH_ERRORS = {401: {"description": "Not signed in"}, 503: {"description": "Store unavailable"}}


@router.post("/signup", response_model=SessionResponse, status_code=201,
             responses={403: {"description": "Invitation required"},
                        409: {"description": "Email already registered"}})
async def signup(body: SignupRequest, response: Response):
    """Create an account with the least-privileged role and sign it in.

    Says plainly when an email is already registered. Without an email service
    there is no way to hide that (a "check your inbox" reply would be a lie),
    so the trade-off is accepted and bounded by the sign-up rate limit.

    With SIGNUP_MODE=invite the invitation is checked FIRST and is bound to
    the address, so an uninvited visitor learns nothing about any account.
    """
    if get_settings().signup_mode == "invite":
        try:
            invited = await account_tokens.spend(account_tokens.INVITE, body.invite or "", body.email)
        except PyMongoError:
            raise _service_unavailable()
        if invited is None:
            raise ApiError(403, "invite_required",
                           "Accounts here are by invitation. Use the link you were given, with the "
                           "email address it was made for.")
    try:
        database = await get_database()
        users = database["users"]
        if await users.find_one({"email": body.email}) or await users.find_one(
            # A legacy username that IS this address (any case) would make the
            # sign-in identifier ambiguous; refuse the new account instead.
            {"username": {"$regex": f"^{re.escape(body.email)}$", "$options": "i"}}
        ):
            raise ApiError(409, "email_taken", "An account with this email already exists.")
        now = datetime.now(timezone.utc)
        password_hash = await hash_password_async(body.password)
        for _attempt in range(3):
            user = {
                "username": new_internal_id(),
                "email": body.email,
                "display_name": body.display_name,
                "password": password_hash,
                "password_algo": "argon2id",
                "role": DEFAULT_SIGNUP_ROLE,
                "auth_epoch": 0,
                "created_at": now,
                "updated_at": now,
            }
            try:
                await users.insert_one(user)
                break
            except DuplicateKeyError as exc:
                if "email" in str(getattr(exc, "details", None) or exc):
                    # Lost a race with a concurrent sign-up for the same address.
                    raise ApiError(409, "email_taken", "An account with this email already exists.")
                # A 128-bit id collided with an existing username; draw again.
                continue
        else:  # pragma: no cover - three 128-bit collisions in a row
            raise ApiError(503, "auth_unavailable", "Could not create the account. Try again.")
    except PyMongoError:
        raise _service_unavailable()
    return await _start_session(response, user)


@router.post("/login", response_model=SessionResponse,
             responses={401: {"description": "Invalid credentials"}, 429: {"description": "Throttled"}})
async def login(body: LoginRequest, response: Response):
    """Sign in with an email address, or a legacy username.

    Lookup is deterministic: an email-shaped identifier is matched against
    `email` first; otherwise the identifier is matched exactly against the
    `username` of accounts WITHOUT an email (pre-Phase 2 accounts). Generated internal ids are never credentials,
    and sign-up refuses an email equal to any legacy username, so one string
    can never reach two accounts.
    """
    key = _account_key(body.login)
    limit = _account_limit()
    if not await _account_allowed(limit, key):
        raise ApiError(429, "too_many_attempts",
                       "Too many attempts for this account. Wait a few minutes and try again.")
    try:
        database = await get_database()
        users = database["users"]
        email = normalize_email(body.login) if "@" in body.login else None
        user = await users.find_one({"email": email}) if email is not None else None
        if user is None:
            # Legacy usernames are matched exactly (never trimmed or folded),
            # and only on accounts that have no email.
            user = await users.find_one({"username": body.login, "email": {"$exists": False}})
    except PyMongoError:
        raise _service_unavailable()

    result = await check_password_async(body.password, user.get("password") if user else None)
    if not user or not result.ok or user.get("role") not in VALID_ROLES:
        await _account_failure(limit, key)
        if user and result.ok:
            logger.error("Account has an unrecognised stored role; refusing login")
        raise ApiError(401, "invalid_credentials", "Incorrect email or password.")

    if result.needs_rehash:
        await _upgrade_password_hash(users, user, body.password, was_legacy=result.was_legacy)
    return await _start_session(response, user)


async def _upgrade_password_hash(users, user: dict, password: str, was_legacy: bool) -> None:
    """Replace a verified legacy or outdated hash with a fresh Argon2id hash.

    Conditional on the hash just verified, so a concurrent change wins. A
    failure is logged and swallowed: the user is already authenticated.
    """
    try:
        result = await users.update_one(
            {"_id": user["_id"], "password": user.get("password")},
            {"$set": {"password": await hash_password_async(password), "password_algo": "argon2id",
                      "password_migrated_at": datetime.now(timezone.utc)}},
        )
        if result.modified_count == 1:
            logger.info("Upgraded a stored password hash to Argon2id (legacy=%s)", was_legacy)
        else:
            logger.info("Password hash upgrade skipped; record already changed")
    except Exception:
        logger.exception("Password hash upgrade failed; login still succeeded")


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response,
                 token: str | None = Depends(session_cookie)):
    """Revoke this session and clear the cookie. Repeating it is harmless.

    A request that had already been authorized before the revocation was
    written can still finish; revocation affects requests that start after it.
    """
    resolved = await _resolve_session(token)
    if resolved is not None:
        session, _user = resolved
        if not _csrf_ok(request, session):
            raise ApiError(403, "csrf_failed", "CSRF token missing or invalid")
        try:
            await sessions.revoke(session.id)
        except sessions.SessionStoreUnavailable:
            raise _service_unavailable()
    _clear_session_cookie(response)
    response.status_code = 204
    return response


@router.get("/session", response_model=SessionResponse, responses=_AUTH_ERRORS)
async def current_session(request: Request, _user: dict = Depends(get_current_user)):
    """Restore a browser session after a reload: the account plus the CSRF
    token, which the browser keeps in memory only."""
    session: sessions.Session = request.state.session
    return SessionResponse(user=_account(request.state.user),
                           csrf_token=session.csrf_token, expires_at=session.expires_at)


@router.get("/me", response_model=AccountDetailResponse, responses=_AUTH_ERRORS)
async def me(request: Request, _user: dict = Depends(get_current_user)):
    """The caller's account, re-read from storage, with its active session count."""
    user = request.state.user
    try:
        count = await sessions.count_active(user["username"], user.get("auth_epoch", 0))
    except sessions.SessionStoreUnavailable:
        raise _service_unavailable()
    return AccountDetailResponse(**_account(user).model_dump(), active_sessions=count)


@router.patch("/me", response_model=AccountResponse, responses=_AUTH_ERRORS)
async def update_me(body: ProfileUpdate, request: Request,
                    _user: dict = Depends(get_current_user)):
    """Change the display name. Email, role and id are not editable here; the
    request model refuses any other field."""
    user = request.state.user
    try:
        database = await get_database()
        updated = await database["users"].find_one_and_update(
            {"username": user["username"]},
            {"$set": {"display_name": body.display_name,
                      "updated_at": datetime.now(timezone.utc)}},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError:
        raise _service_unavailable()
    if updated is None:
        raise _not_authenticated()
    return _account(updated)


async def _bump_epoch_and_reissue(response: Response, query: dict, update: dict) -> SessionResponse:
    """Apply a conditional update that also increments `auth_epoch`, then sign
    every session out and issue a fresh one for this browser.

    Raises 409 when the condition no longer holds (a concurrent change won).
    """
    try:
        database = await get_database()
        updated = await database["users"].find_one_and_update(
            query,
            {**update, "$inc": {"auth_epoch": 1}},
            return_document=ReturnDocument.AFTER,
        )
    except PyMongoError:
        raise _service_unavailable()
    if updated is None:
        raise ApiError(409, "account_changed",
                       "Your account was changed by another request. Sign in again.")
    await sessions.revoke_all(updated["username"])
    return await _start_session(response, updated)


@router.post("/password", response_model=SessionResponse,
             responses={**_AUTH_ERRORS, 400: {"description": "Current password incorrect"},
                        409: {"description": "Concurrent change"}})
async def change_password(body: PasswordChange, request: Request, response: Response,
                          _user: dict = Depends(get_current_user)):
    """Change the password and sign out every other session.

    The write is conditional on the stored hash that was just verified, so of
    two concurrent changes exactly one succeeds. It increments `auth_epoch`,
    so every earlier session - and any session a concurrent sign-in creates
    with the old password - is invalid from that moment.
    """
    user = request.state.user
    stored = user.get("password")
    if not (await check_password_async(body.current_password, stored)).ok:
        raise ApiError(400, "invalid_current_password", "The current password is incorrect.")
    if body.new_password == body.current_password:
        raise ApiError(400, "password_unchanged", "Choose a password you have not used here.")
    now = datetime.now(timezone.utc)
    new_hash = await hash_password_async(body.new_password)
    return await _bump_epoch_and_reissue(
        response,
        {"username": user["username"], "password": stored},
        {"$set": {"password": new_hash, "password_algo": "argon2id",
                  "password_changed_at": now, "updated_at": now}},
    )


@router.post("/recover", response_model=SessionResponse,
             responses={400: {"description": "Link not valid"}, 429: {"description": "Throttled"},
                        503: {"description": "Store unavailable"}})
async def recover_password(body: PasswordRecovery, response: Response):
    """Set a new password with a single-use link an operator issued.

    An unknown, used, expired or replaced link gets one identical answer. The
    epoch increment signs out every earlier session, as a password change does.
    """
    try:
        username = await account_tokens.spend(account_tokens.RECOVERY, body.token)
    except PyMongoError:
        raise _service_unavailable()
    if username is None:
        raise ApiError(400, "invalid_recovery_link",
                       "This link is not valid any more. Ask for a new one.")
    now = datetime.now(timezone.utc)
    new_hash = await hash_password_async(body.new_password)
    logger.info("Password reset with an operator-issued recovery link")
    return await _bump_epoch_and_reissue(
        response, {"username": username},
        {"$set": {"password": new_hash, "password_algo": "argon2id",
                  "password_changed_at": now, "updated_at": now}},
    )


@router.post("/sessions/revoke-others", response_model=SessionResponse,
             responses=_AUTH_ERRORS)
async def revoke_other_sessions(request: Request, response: Response,
                                _user: dict = Depends(get_current_user)):
    """Sign out everywhere else. This browser gets a fresh session."""
    user = request.state.user
    return await _bump_epoch_and_reissue(
        response,
        {"username": user["username"], "auth_epoch": user.get("auth_epoch", 0)}
        if "auth_epoch" in user else
        {"username": user["username"], "auth_epoch": {"$exists": False}},
        {"$set": {"updated_at": datetime.now(timezone.utc)}},
    )
