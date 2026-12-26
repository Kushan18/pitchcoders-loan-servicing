from __future__ import annotations

import hashlib
import os
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Protocol

import bcrypt
from fastapi import HTTPException, status

from backend.app.core.auth import AuthenticatedUser, create_access_token
from backend.app.core.config import get_app_env, get_settings
from backend.app.workflows.persistence import WorkflowStore

DEFAULT_MAX_ACCOUNT_FAILURES = 5
DEFAULT_LOCKOUT_SECONDS = 300
_DUMMY_BCRYPT_HASH: Optional[str] = None


def _get_dummy_bcrypt_hash() -> str:
    global _DUMMY_BCRYPT_HASH
    if _DUMMY_BCRYPT_HASH is None:
        _DUMMY_BCRYPT_HASH = hash_password("dummy-timing-shield-not-a-secret")
    return _DUMMY_BCRYPT_HASH


class IdentityProvider(Protocol):
    """Integration boundary for future enterprise IdP (e.g. Microsoft Entra ID / OIDC)."""

    def authenticate(self, username: str, password: str) -> Optional[Dict[str, Any]]: ...


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt with random per-password salt."""
    if not isinstance(plain_password, str) or not plain_password:
        raise ValueError("Password must be a non-empty string")
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash in constant time."""
    if not plain_password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def _hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def ensure_demo_users(store: WorkflowStore) -> int:
    """Seed fictional local development accounts ONLY when APP_ENV != production.

    Passwords are always stored as bcrypt hashes, never plaintext.
    """
    if get_app_env() == "production":
        return 0

    cust_pw = os.getenv("DEMO_CUSTOMER_PASSWORD", "DemoCustomer@2026")
    emp_pw = os.getenv("DEMO_EMPLOYEE_PASSWORD", "DemoEmployee@2026")
    cust_hash = hash_password(cust_pw)
    emp_hash = hash_password(emp_pw)

    demo_accounts = [
        ("user-cust-001", "cust001", cust_hash, "customer", "CUST-001", "Aarav Sharma (Demo Customer)"),
        ("user-cust-002", "cust002", cust_hash, "customer", "CUST-002", "Priya Patel (Demo Customer)"),
        ("user-cust-028", "cust028", cust_hash, "customer", "CUST-028", "Demo Customer (No Loans)"),
        ("lsa-employee-1", "lsa01", emp_hash, "loan_servicing_agent", None, "Ananya Iyer (Demo LSA)"),
        ("lsa-employee-2", "lsa02", emp_hash, "loan_servicing_agent", None, "Vikram Rao (Demo LSA)"),
        ("rm-manager-1", "rm01", emp_hash, "relationship_manager", None, "Rajesh Nair (Demo RM)"),
        ("rm-manager-2", "rm02", emp_hash, "relationship_manager", None, "Meera Menon (Demo RM)"),
    ]

    seeded = 0
    for user_id, username, pw_hash, role, customer_id, display_name in demo_accounts:
        existing = store.get_user_by_username(username)
        if existing is None:
            store.upsert_user(
                user_id=user_id,
                username=username,
                password_hash=pw_hash,
                role=role,
                customer_id=customer_id,
                display_name=display_name,
                is_demo_account=True,
                is_active=True,
            )
            seeded += 1
    return seeded


def _issue_session_tokens(
    store: WorkflowStore,
    *,
    actor_id: str,
    role: str,
    customer_id: Optional[str],
    display_name: str,
    username: str,
    is_demo_account: bool,
) -> Dict[str, Any]:
    settings = get_settings()
    env = settings["app_env"]
    access_ttl = settings["auth_access_token_ttl_seconds"]
    refresh_ttl = settings["auth_refresh_token_ttl_seconds"]

    access_jti = uuid.uuid4().hex
    access_token = create_access_token(
        actor_id=actor_id,
        role=role,
        customer_id=customer_id,
        expires_in_seconds=access_ttl,
        env=env,
        jti=access_jti,
    )

    raw_refresh = secrets.token_urlsafe(48)
    refresh_expires_at = int(time.time()) + refresh_ttl
    store.store_refresh_token(
        token_hash=_hash_refresh_token(raw_refresh),
        jti=uuid.uuid4().hex,
        actor_id=actor_id,
        role=role,
        customer_id=customer_id,
        env=env,
        expires_at=refresh_expires_at,
    )

    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in": access_ttl,
        "user": {
            "user_id": actor_id,
            "username": username,
            "role": role,
            "customer_id": customer_id,
            "display_name": display_name,
            "is_demo_account": bool(is_demo_account),
        },
    }


def authenticate_user(store: WorkflowStore, username: str, password: str) -> Dict[str, Any]:
    """Authenticate username/password with bcrypt verification and account lockout."""
    clean_username = (username or "").strip().lower()
    user = store.get_user_by_username(clean_username)
    if user is None or not int(user.get("is_active", 0)):
        # Constant-time dummy check to mitigate username enumeration timing
        verify_password(password or "invalid", _get_dummy_bcrypt_hash())
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    locked_until_raw = user.get("locked_until")
    if locked_until_raw:
        try:
            locked_dt = datetime.fromisoformat(locked_until_raw)
            if datetime.now(timezone.utc) < locked_dt:
                raise HTTPException(
                    status_code=status.HTTP_423_LOCKED,
                    detail="Account temporarily locked due to repeated failed login attempts. Try again later.",
                )
        except ValueError:
            pass

    if not verify_password(password, user["password_hash"]):
        store.record_login_failure(
            clean_username,
            max_attempts=DEFAULT_MAX_ACCOUNT_FAILURES,
            lockout_seconds=DEFAULT_LOCKOUT_SECONDS,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    store.reset_login_failures(clean_username)
    return _issue_session_tokens(
        store,
        actor_id=user["user_id"],
        role=user["role"],
        customer_id=user.get("customer_id"),
        display_name=user.get("display_name") or user["user_id"],
        username=user["username"],
        is_demo_account=bool(user.get("is_demo_account")),
    )


def rotate_refresh_token(store: WorkflowStore, raw_refresh_token: str) -> Dict[str, Any]:
    """Consume a refresh token once and issue a fresh access + refresh token pair."""
    if not raw_refresh_token or len(raw_refresh_token.strip()) < 20:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )
    token_hash = _hash_refresh_token(raw_refresh_token.strip())
    record = store.consume_refresh_token(token_hash)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is invalid or has already been used",
        )
    if int(time.time()) >= int(record["expires_at"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired",
        )
    if get_app_env() == "production" and str(record.get("env")) != "production":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Development refresh tokens are not valid in production",
        )

    user = store.get_user_by_id(record["actor_id"])
    if user is None or not int(user.get("is_active", 0)):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or unavailable",
        )

    return _issue_session_tokens(
        store,
        actor_id=user["user_id"],
        role=user["role"],
        customer_id=user.get("customer_id"),
        display_name=user.get("display_name") or user["user_id"],
        username=user["username"],
        is_demo_account=bool(user.get("is_demo_account")),
    )


def logout_user(
    store: WorkflowStore,
    user: AuthenticatedUser,
    raw_refresh_token: Optional[str] = None,
) -> None:
    """Revoke current access token JTI and optional refresh token."""
    if user.jti and user.exp:
        store.revoke_token(user.jti, user.actor_id, user.exp)
    if raw_refresh_token and raw_refresh_token.strip():
        store.revoke_refresh_token_by_hash(_hash_refresh_token(raw_refresh_token.strip()))
