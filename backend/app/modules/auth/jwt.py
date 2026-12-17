"""Local HS256 JWT access-token issuance and strict validation."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from jwt import InvalidTokenError

from app.core.config import Settings
from app.models.domain import User


class LocalJwtError(Exception):
    """Raised when a local JWT access token is invalid, expired, or misconfigured."""


@dataclass(frozen=True)
class LocalJwtClaims:
    sub: str
    token_version: int
    exp: int
    iat: int


def _require_signing_secret(settings: Settings) -> str:
    if not settings.local_jwt_enabled:
        raise LocalJwtError("Local JWT authentication is not configured on this server.")
    if settings.jwt_algorithm.strip().upper() != "HS256":
        raise LocalJwtError("Unsupported local JWT signing algorithm configured.")
    secret = (settings.jwt_secret_key or "").strip()
    if len(secret) < 32:
        raise LocalJwtError("Configured JWT_SECRET_KEY is too short.")
    return secret


def create_access_token(user: User, settings: Settings) -> tuple[str, int]:
    """Issue a signed HS256 JWT access token for an authenticated User."""
    secret = _require_signing_secret(settings)
    now = datetime.now(timezone.utc)
    expires_in = max(60, int(settings.jwt_access_token_expire_minutes) * 60)
    exp_at = now + timedelta(seconds=expires_in)

    payload = {
        "sub": user.user_id,
        "token_use": "access",
        "ver": int(user.token_version),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int(exp_at.timestamp()),
    }
    token = jwt.encode(payload, secret, algorithm="HS256")
    return token, expires_in


def verify_local_access_token(token: str, settings: Settings) -> LocalJwtClaims:
    """Verify an HS256 JWT access token and return validated claims."""
    if not token or not token.strip():
        raise LocalJwtError("Missing bearer access token.")

    secret = _require_signing_secret(settings)

    try:
        header = jwt.get_unverified_header(token)
    except InvalidTokenError as exc:
        raise LocalJwtError("Malformed JWT header.") from exc

    if header.get("alg") != "HS256":
        raise LocalJwtError("Unsupported JWT signing algorithm.")

    try:
        claims = jwt.decode(
            token,
            key=secret,
            algorithms=["HS256"],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={
                "require": ["exp", "iat", "iss", "aud", "sub", "token_use", "ver"],
            },
        )
    except InvalidTokenError as exc:
        raise LocalJwtError("Invalid or expired access token.") from exc

    if claims.get("token_use") != "access":
        raise LocalJwtError("Invalid token_use; expected access token.")

    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise LocalJwtError("Token is missing a valid subject.")

    ver = claims.get("ver")
    if isinstance(ver, bool) or not isinstance(ver, int):
        raise LocalJwtError("Token is missing a valid version claim.")

    exp = claims.get("exp")
    iat = claims.get("iat")
    if isinstance(exp, bool) or not isinstance(exp, int) or isinstance(iat, bool) or not isinstance(iat, int):
        raise LocalJwtError("Token has invalid timestamp claims.")

    return LocalJwtClaims(
        sub=sub.strip(),
        token_version=ver,
        exp=exp,
        iat=iat,
    )
