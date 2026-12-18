"""Optional per-user authentication for the API.

Off by default (local use; or the single shared TOOLSCOPE_API_TOKEN used by the dashboard proxy). When
TOOLSCOPE_USERS is set, every mutating request must carry a named user's token, and:
  * roles gate what the user may do: "operator" starts runs, "reviewer" approves/rejects;
  * the approval actor is the authenticated user name, never a value from the request body;
  * a user may not approve or reject a run they started themselves (unless TOOLSCOPE_ALLOW_SELF_APPROVAL=1).

TOOLSCOPE_USERS is a JSON object: {"alice": {"token": "<16+ chars>", "roles": ["operator"]}, "bob": {"token": "...", "roles": ["reviewer"]}}
Tokens are bearer secrets: keep them out of git and out of logs. A malformed value stops startup (fail closed).
"""
from __future__ import annotations

import hmac
import json
import re
from dataclasses import dataclass

from ..utils.config import Settings

ROLES = ("operator", "reviewer")
MIN_TOKEN_CHARS = 16
_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")


@dataclass(frozen=True)
class User:
    name: str
    roles: frozenset[str]


class AuthConfigError(ValueError):
    pass


def load_users(settings: Settings) -> dict[str, tuple[bytes, User]]:
    """Return {name: (token_bytes, User)}; empty dict when per-user auth is not configured."""
    raw = settings.toolscope_users.get_secret_value().strip() if settings.toolscope_users else ""
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise AuthConfigError("TOOLSCOPE_USERS is not valid JSON") from None
    if not isinstance(data, dict) or not data:
        raise AuthConfigError("TOOLSCOPE_USERS must be a non-empty JSON object")
    users: dict[str, tuple[bytes, User]] = {}
    seen: set[str] = set()
    for name, spec in data.items():
        if not _NAME.match(name):
            raise AuthConfigError(f"invalid user name {name!r}")
        token, roles = (spec or {}).get("token"), (spec or {}).get("roles")
        if not isinstance(token, str) or len(token) < MIN_TOKEN_CHARS:
            raise AuthConfigError(f"user {name!r}: token must be a string of at least {MIN_TOKEN_CHARS} characters")
        if token in seen:
            raise AuthConfigError("two users share a token")
        seen.add(token)
        if not isinstance(roles, list) or not roles or not set(roles) <= set(ROLES):
            raise AuthConfigError(f"user {name!r}: roles must be a non-empty list drawn from {list(ROLES)}")
        users[name] = (token.encode(), User(name, frozenset(roles)))
    return users


def authenticate(users: dict[str, tuple[bytes, User]], supplied: str) -> User | None:
    """Constant-time match against every user (no early exit on the first hit)."""
    found: User | None = None
    s = supplied.encode()
    for token, user in users.values():
        if hmac.compare_digest(s, token):
            found = user
    return found
