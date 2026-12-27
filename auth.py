"""JWT authentication helpers for agent-to-agent handoffs in agent-trust-net."""

from datetime import datetime, timedelta, timezone
import os
from typing import Any, Optional

from dotenv import load_dotenv
import jwt

load_dotenv()

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "agent-trust-net"


def _get_default_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET")
    if not secret:
        raise RuntimeError("JWT_SECRET environment variable is not set.")
    return secret


def create_agent_token(
    agent_id: str,
    name: str,
    permissions: list[str],
    secret: Optional[str] = None,
    expires_minutes: int = 60,
    extra_claims: Optional[dict[str, Any]] = None,
) -> str:
    """Create a signed HS256 JWT for an agent handoff.

    When ``secret`` is provided (e.g. the agent's DB secret fetched internally),
    the token is signed with that per-agent secret; otherwise ``JWT_SECRET``
    from the environment is used.
    """
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": agent_id,
        "agent_id": agent_id,
        "name": name,
        "permissions": permissions,
        "iss": JWT_ISSUER,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)

    signing_key = secret if secret is not None else _get_default_jwt_secret()
    return jwt.encode(payload, signing_key, algorithm=JWT_ALGORITHM)


def peek_token_issuer(token: str) -> Optional[str]:
    """Read the unverified ``sub``/``agent_id`` claim solely to look up an issuer's DB secret.

    Do NOT trust the returned value until ``verify_agent_token`` succeeds.
    """
    try:
        claims = jwt.decode(
            token,
            options={"verify_signature": False, "verify_exp": False},
            algorithms=[JWT_ALGORITHM],
        )
    except jwt.PyJWTError:
        return None
    issuer = claims.get("sub") or claims.get("agent_id")
    return str(issuer) if issuer else None


def verify_agent_token(
    token: str,
    secret: Optional[str] = None,
) -> dict[str, Any]:
    """Cryptographically verify a handoff JWT and return its decoded claims.

    Raises ``jwt.PyJWTError`` (or ``ValueError`` if empty) on any failure.
    """
    if not token or not isinstance(token, str):
        raise ValueError("Missing or empty agent JWT token.")

    verification_key = secret if secret is not None else _get_default_jwt_secret()
    return jwt.decode(
        token,
        verification_key,
        algorithms=[JWT_ALGORITHM],
        issuer=JWT_ISSUER,
        options={"require": ["sub", "agent_id", "iat", "exp", "iss"]},
    )
