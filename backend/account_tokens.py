"""Single-use invitations and password-recovery links (ADR 0033).

    python account_tokens.py invite reviewer@example.com [--hours 48]
    python account_tokens.py recover reviewer@example.com [--minutes 30]

NovaFlow sends no email. The OPERATOR runs one of these and hands the printed
link to the person over a channel they already trust. There is deliberately no
web route that creates a token, so nothing here can be asked for by a visitor
and nothing can be used to learn which addresses have accounts.

- 256-bit random tokens; only the SHA-256 digest is stored.
- Bound to one address and one purpose, short-lived, spent by a single atomic
  write, and replaced by the next one issued for the same address.
- The link carries the token after `#`, which browsers never send to a server,
  so it does not reach access logs or a Referer header.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import secrets
import sys
from datetime import datetime, timedelta, timezone

from db import get_database
from sessions import token_digest

COLLECTION = "account_tokens"
INVITE, RECOVERY = "invite", "recovery"
MAX_LENGTH = 64
MAX_INVITE_HOURS, MAX_RECOVERY_MINUTES = 24 * 7, 60


async def ensure_indexes(database=None) -> None:
    database = database if database is not None else await get_database()
    # Cleanup only; expiry is always checked when a token is spent.
    await database[COLLECTION].create_index("expires_at", expireAfterSeconds=0)


async def issue(purpose: str, subject: str, lifetime: timedelta) -> str:
    """Store a new token for `subject` and return its only readable copy."""
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    tokens = (await get_database())[COLLECTION]
    await tokens.update_many({"purpose": purpose, "subject": subject, "used_at": None},
                             {"$set": {"used_at": now}})
    await tokens.insert_one({"_id": token_digest(token), "purpose": purpose, "subject": subject,
                             "created_at": now, "expires_at": now + lifetime, "used_at": None})
    return token


async def spend(purpose: str, token: str, subject: str | None = None) -> str | None:
    """Use a token up. Its subject, or None for any reason it is not valid:
    the caller must not say which. Of two concurrent uses one succeeds."""
    if not token or len(token) > MAX_LENGTH or not token.isascii():
        return None
    now = datetime.now(timezone.utc)
    query = {"_id": token_digest(token), "purpose": purpose, "used_at": None,
             "expires_at": {"$gt": now}}
    if subject is not None:
        query["subject"] = subject
    spent = await (await get_database())[COLLECTION].find_one_and_update(
        query, {"$set": {"used_at": now}})
    return spent["subject"] if spent else None


async def _main(args) -> int:
    from auth import normalize_email

    users = (await get_database())["users"]
    if args.command == "invite":
        email = normalize_email(args.account)
        if email is None:
            print("not a valid email address", file=sys.stderr)
            return 2
        if await users.find_one({"email": email}):
            print("an account with this address already exists; use `recover`", file=sys.stderr)
            return 1
        lifetime, page = timedelta(hours=min(args.hours, MAX_INVITE_HOURS)), "sign-up#invite="
        token = await issue(INVITE, email, lifetime)
    else:
        user = await users.find_one({"email": normalize_email(args.account)} if "@" in args.account
                                    else {"username": args.account})
        if user is None:
            print("no such account", file=sys.stderr)
            return 1
        lifetime, page = timedelta(minutes=min(args.minutes, MAX_RECOVERY_MINUTES)), "recover#token="
        token = await issue(RECOVERY, user["username"], lifetime)
    if args.token_only:
        print(token)
        return 0
    origin = (os.getenv("CORS_ALLOWED_ORIGINS") or "http://localhost:3000").split(",")[0].strip()
    print(f"{origin}/{page}{token}")
    print(f"Single use, valid for {lifetime}. Give it only to {args.account}.", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    invite, recover = sub.add_parser(INVITE), sub.add_parser("recover")
    for each in (invite, recover):
        each.add_argument("account")
        each.add_argument("--token-only", action="store_true")
    invite.add_argument("--hours", type=float, default=48)
    recover.add_argument("--minutes", type=float, default=30)
    return asyncio.run(_main(parser.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
