from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass
from typing import Callable, Optional

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

VALID_ROLES = {"customer", "loan_servicing_agent", "relationship_manager"}

# Ephemeral per-process fallback used ONLY in non-production local/test runs
# when AUTH_SECRET_KEY is not configured in the environment.
_DEV_EPHEMERAL_SECRET: Optional[str] = None

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    actor_id: str
    role: str
    customer_id: Optional[str] = None
    env: str = "development"


def _get_app_env() -> str:
    load_dotenv()
    return os.getenv("APP_ENV", "development").strip().lower()


def _get_signing_secret() -> str:
    load_dotenv()
    configured = os.getenv("AUTH_SECRET_KEY", "").strip()
    app_env = _get_app_env()
    if configured:
        return configured
    if app_env == "production":
        raise RuntimeError("AUTH_SECRET_KEY must be configured in production")
    global _DEV_EPHEMERAL_SECRET
    if _DEV_EPHEMERAL_SECRET is None:
        _DEV_EPHEMERAL_SECRET = secrets.token_urlsafe(32)
    return _DEV_EPHEMERAL_SECRET


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_access_token(
    actor_id: str,
    role: str,
    customer_id: Optional[str] = None,
    expires_in_seconds: int = 3600,
    env: Optional[str] = None,
) -> str:
    """Create a signed HMAC-SHA256 Bearer token with explicit expiry and role claims."""
    if not isinstance(actor_id, str) or not actor_id.strip():
        raise ValueError("actor_id is required")
    if role not in VALID_ROLES:
        raise ValueError(f"Invalid role '{role}'. Must be one of: {sorted(VALID_ROLES)}")
    if role == "customer" and (not isinstance(customer_id, str) or not customer_id.strip()):
        raise ValueError("customer_id is required for customer tokens")

    now = int(time.time())
    token_env = (env or _get_app_env()).strip().lower()
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": actor_id.strip(),
        "role": role,
        "customer_id": customer_id.strip() if isinstance(customer_id, str) and customer_id.strip() else None,
        "iat": now,
        "exp": now + int(expires_in_seconds),
        "env": token_env,
    }

    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(_get_signing_secret().encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> AuthenticatedUser:
    """Verify HMAC signature, expiry, role, actor identity, and environment rules."""
    if not isinstance(token, str) or token.count(".") != 2:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token",
        )

    h_b64, p_b64, s_b64 = token.split(".")
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    try:
        secret = _get_signing_secret()
        expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        provided_sig = _b64url_decode(s_b64)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token signature",
        )

    if not hmac.compare_digest(expected_sig, provided_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token signature",
        )

    try:
        payload = json.loads(_b64url_decode(p_b64).decode("utf-8"))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
        )

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or int(time.time()) >= int(exp):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired",
        )

    actor_id = payload.get("sub")
    role = payload.get("role")
    customer_id = payload.get("customer_id")
    token_env = str(payload.get("env") or "development").strip().lower()

    if not isinstance(actor_id, str) or not actor_id.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing actor identity",
        )
    if role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has invalid role",
        )
    if role == "customer" and (not isinstance(customer_id, str) or not customer_id.strip()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Customer token missing customer_id claim",
        )
    if _get_app_env() == "production" and token_env != "production":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Development tokens are not valid in production",
        )

    return AuthenticatedUser(
        actor_id=actor_id.strip(),
        role=role,
        customer_id=customer_id.strip() if isinstance(customer_id, str) and customer_id.strip() else None,
        env=token_env,
    )


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer authentication token",
        )
    return decode_access_token(credentials.credentials)


def require_roles(*allowed_roles: str) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    def _dependency(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not permitted for this action",
            )
        return user

    return _dependency


def enforce_customer_ownership(user: AuthenticatedUser, target_customer_id: str) -> None:
    """Verify customer users can only access or modify their own records."""
    if user.role == "customer" and user.customer_id != target_customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customers can only access their own loan servicing requests",
        )


def _cli_main() -> int:
    """Supported developer CLI for generating scoped, expiring test/demo Bearer tokens."""
    import argparse
    import sys

    if _get_app_env() == "production":
        print("Error: development token CLI is disabled when APP_ENV=production", file=sys.stderr)
        return 1

    parser = argparse.ArgumentParser(
        description="Generate a signed non-production Bearer token for local POC testing."
    )
    parser.add_argument("--role", required=True, choices=sorted(VALID_ROLES))
    parser.add_argument("--actor-id", required=True, help="Actor identifier (e.g. lsa-01, rm-01, cust-01)")
    parser.add_argument("--customer-id", default=None, help="Required when --role customer")
    parser.add_argument("--expires-in", type=int, default=3600, help="Token lifetime in seconds (default: 3600)")
    args = parser.parse_args()

    token = create_access_token(
        actor_id=args.actor_id,
        role=args.role,
        customer_id=args.customer_id,
        expires_in_seconds=args.expires_in,
        env="development",
    )
    print(token)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli_main())
