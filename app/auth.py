"""Demo authentication: an API key maps to a user and their roles.

Production swap: validate an OIDC/JWT access token and read roles from the IdP's group
claims. Nothing else in the pipeline changes, because it only depends on `User`.
"""
from __future__ import annotations

import hmac
from pathlib import Path

import yaml

from app.models import User


class UserDirectory:
    def __init__(self, users_file: Path):
        raw = yaml.safe_load(users_file.read_text(encoding="utf-8"))["users"]
        self._by_key = {u["api_key"]: User(username=u["username"], roles=u["roles"]) for u in raw}

    def authenticate(self, api_key: str | None) -> User | None:
        if not api_key:
            return None
        for key, user in self._by_key.items():
            if hmac.compare_digest(key, api_key):  # constant-time comparison
                return user
        return None

    def demo_accounts(self) -> list[dict]:
        return [{"username": u.username, "roles": u.roles, "api_key": k} for k, u in self._by_key.items()]
