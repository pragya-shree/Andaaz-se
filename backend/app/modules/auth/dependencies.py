"""Authentication dependencies supporting Amazon Cognito and explicit local dev auth."""

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
import jwt
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.models.domain import User
from app.modules.auth.cognito import (
    CognitoAuthError,
    CognitoJwtVerifier,
    upsert_cognito_user,
)
from app.modules.auth.jwt import LocalJwtError, verify_local_access_token
from app.repositories.sqlalchemy_repos import SQLAlchemyUserRepository

dev_user_header = APIKeyHeader(
    name="X-Dev-User-Id",
    auto_error=False,
    description="Development-only user ID header. Disabled outside APP_ENV=development.",
)
bearer_scheme = HTTPBearer(
    auto_error=False,
    description="Bearer token (Cognito JWT access token, or `dev:<user_id>` in local development).",
)


def _extract_dev_user_id(
    header_user_id: str | None,
    bearer_creds: HTTPAuthorizationCredentials | None,
) -> str | None:
    if header_user_id and header_user_id.strip():
        return header_user_id.strip()
    if bearer_creds and bearer_creds.credentials.startswith("dev:"):
        candidate = bearer_creds.credentials[4:].strip()
        if candidate:
            return candidate
    return None


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    header_user_id: str | None = Security(dev_user_header),
    bearer_creds: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    """Resolve the authenticated user via local JWT, optional Cognito JWT, or gated dev auth."""
    # 1. Bearer JWT path (non-dev bearer tokens never fall back to dev auth)
    if bearer_creds is not None and not bearer_creds.credentials.startswith("dev:"):
        token = bearer_creds.credentials
        try:
            header = jwt.get_unverified_header(token)
        except InvalidTokenError as exc:
            raise _unauthorized("Malformed JWT header.") from exc

        alg = header.get("alg")
        if alg == "RS256":
            if not settings.cognito_enabled:
                raise _unauthorized("Cognito authentication is not configured on this server.")
            try:
                verifier = CognitoJwtVerifier(settings)
                claims = verifier.verify_access_token(token)
                return upsert_cognito_user(
                    db,
                    claims,
                    access_token=token,
                    settings=settings,
                )
            except CognitoAuthError as exc:
                raise _unauthorized(str(exc)) from exc

        if alg == "HS256":
            if not settings.local_jwt_enabled:
                raise _unauthorized("Local JWT authentication is not configured on this server.")
            try:
                local_claims = verify_local_access_token(token, settings)
            except LocalJwtError as exc:
                raise _unauthorized(str(exc)) from exc

            user = SQLAlchemyUserRepository(db).get_by_id(local_claims.sub)
            if user is None or user.token_version != local_claims.token_version:
                raise _unauthorized("Access token is no longer valid.")
            return user

        raise _unauthorized("Unsupported or missing JWT signing algorithm.")

    # 2. Development-only authentication path (strictly gated)
    if settings.dev_auth_allowed:
        dev_user_id = _extract_dev_user_id(header_user_id, bearer_creds)
        if dev_user_id:
            user = SQLAlchemyUserRepository(db).get_by_id(dev_user_id)
            if user is None:
                raise _unauthorized("Authenticated user could not be verified.")
            return user

    if not settings.dev_auth_allowed and (header_user_id or bearer_creds):
        raise _unauthorized(
            "Development authentication is disabled outside development environments."
        )

    raise _unauthorized("Authentication required.")
