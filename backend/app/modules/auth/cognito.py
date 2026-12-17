"""Amazon Cognito access-token verification, attribute resolution, and safe user provisioning."""

from dataclasses import dataclass
import hmac
import json
import logging
import threading
import time
from typing import Any

import boto3
from botocore import UNSIGNED
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError
import httpx
import jwt
from jwt import InvalidTokenError
from jwt.algorithms import RSAAlgorithm
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.domain import User
from app.repositories.sqlalchemy_repos import SQLAlchemyUserRepository

logger = logging.getLogger(__name__)


class CognitoAuthError(Exception):
    """Raised when a Cognito JWT fails validation or cannot be verified."""


@dataclass(frozen=True)
class CognitoVerifiedClaims:
    sub: str
    username: str | None
    email: str | None
    email_verified: bool
    name: str | None
    client_id: str


class _JwksCache:
    """Thread-safe TTL cache for Cognito JWKS public keys keyed by issuer."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, tuple[float, dict[str, Any]]] = {}

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def get_keys(
        self, jwks_url: str, ttl_seconds: int, force_refresh: bool = False
    ) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            cached = self._entries.get(jwks_url)
            if not force_refresh and cached is not None and cached[0] > now:
                return cached[1]

        try:
            response = httpx.get(jwks_url, timeout=5.0)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise CognitoAuthError("Unable to retrieve Cognito signing keys.") from exc

        raw_keys = payload.get("keys")
        if not isinstance(raw_keys, list):
            raise CognitoAuthError("Invalid JWKS response from Cognito.")

        parsed_keys: dict[str, Any] = {}
        for jwk in raw_keys:
            if isinstance(jwk, dict) and isinstance(jwk.get("kid"), str):
                parsed_keys[jwk["kid"]] = RSAAlgorithm.from_jwk(json.dumps(jwk))

        if not parsed_keys:
            raise CognitoAuthError("No usable RSA signing keys found in Cognito JWKS.")

        expires_at = time.monotonic() + max(60, ttl_seconds)
        with self._lock:
            self._entries[jwks_url] = (expires_at, parsed_keys)
        return parsed_keys


_jwks_cache = _JwksCache()


def clear_jwks_cache() -> None:
    """Clear cached JWKS keys (useful in tests or key rotation)."""
    _jwks_cache.clear()


class CognitoJwtVerifier:
    """Verifies Amazon Cognito RS256 access tokens against User Pool JWKS."""

    def __init__(self, settings: Settings) -> None:
        if not settings.cognito_enabled:
            raise CognitoAuthError("Amazon Cognito is not configured.")
        self._region = settings.aws_region.strip()
        self._user_pool_id = (settings.cognito_user_pool_id or "").strip()
        self._app_client_id = (settings.cognito_app_client_id or "").strip()
        self._ttl_seconds = settings.cognito_jwks_cache_ttl_seconds

    @property
    def issuer(self) -> str:
        return f"https://cognito-idp.{self._region}.amazonaws.com/{self._user_pool_id}"

    @property
    def jwks_url(self) -> str:
        return f"{self.issuer}/.well-known/jwks.json"

    def _resolve_signing_key(self, kid: str) -> Any:
        keys = _jwks_cache.get_keys(self.jwks_url, self._ttl_seconds, force_refresh=False)
        if kid in keys:
            return keys[kid]

        refreshed = _jwks_cache.get_keys(
            self.jwks_url, self._ttl_seconds, force_refresh=True
        )
        if kid in refreshed:
            return refreshed[kid]

        raise CognitoAuthError("Token signing key could not be verified.")

    def verify_access_token(self, token: str) -> CognitoVerifiedClaims:
        if not token or not token.strip():
            raise CognitoAuthError("Missing bearer access token.")

        try:
            header = jwt.get_unverified_header(token)
        except InvalidTokenError as exc:
            raise CognitoAuthError("Malformed JWT header.") from exc

        alg = header.get("alg")
        kid = header.get("kid")
        if alg != "RS256" or not isinstance(kid, str) or not kid.strip():
            raise CognitoAuthError("Unsupported or missing JWT signing metadata.")

        signing_key = self._resolve_signing_key(kid)

        try:
            claims = jwt.decode(
                token,
                key=signing_key,
                algorithms=["RS256"],
                issuer=self.issuer,
                options={
                    "require": ["exp", "iss", "sub", "token_use"],
                    "verify_aud": False,
                },
            )
        except InvalidTokenError as exc:
            raise CognitoAuthError("Invalid or expired Cognito access token.") from exc

        token_use = claims.get("token_use")
        if token_use != "access":
            raise CognitoAuthError("Invalid token_use; expected Cognito access token.")

        client_id = claims.get("client_id")
        if not isinstance(client_id, str) or not hmac.compare_digest(
            client_id, self._app_client_id
        ):
            raise CognitoAuthError("Token client_id does not match configured App Client.")

        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub.strip():
            raise CognitoAuthError("Token is missing a valid Cognito subject (sub).")

        raw_email = claims.get("email")
        email = raw_email.strip().lower() if isinstance(raw_email, str) and raw_email.strip() else None
        raw_username = claims.get("username") or claims.get("cognito:username")
        username = (
            raw_username.strip()
            if isinstance(raw_username, str) and raw_username.strip()
            else None
        )
        raw_name = claims.get("name")
        name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else None

        return CognitoVerifiedClaims(
            sub=sub.strip(),
            username=username,
            email=email,
            email_verified=bool(claims.get("email_verified") is True),
            name=name,
            client_id=client_id,
        )


def fetch_cognito_profile_attributes(
    access_token: str,
    settings: Settings,
) -> tuple[str | None, bool, str | None]:
    """Fetch verified Cognito attributes via cognito-idp:GetUser using the caller's access token."""
    try:
        client = boto3.client(
            "cognito-idp",
            region_name=settings.aws_region.strip(),
            config=BotoConfig(
                signature_version=UNSIGNED,
                connect_timeout=float(settings.cognito_userinfo_timeout_seconds),
                read_timeout=float(settings.cognito_userinfo_timeout_seconds),
                retries={"max_attempts": 1},
            ),
        )
        response = client.get_user(AccessToken=access_token)
    except ClientError as exc:
        error_code = str(exc.response.get("Error", {}).get("Code", ""))
        if error_code in {"NotAuthorizedException", "UserNotFoundException"}:
            raise CognitoAuthError("Cognito session is revoked or no longer valid.") from exc
        logger.warning("Cognito GetUser attribute lookup returned %s.", error_code)
        return None, False, None
    except (BotoCoreError, TimeoutError, Exception) as exc:
        logger.warning("Cognito GetUser attribute lookup failed (%s).", type(exc).__name__)
        return None, False, None

    attrs: dict[str, str] = {}
    for item in response.get("UserAttributes", []):
        if isinstance(item, dict) and isinstance(item.get("Name"), str):
            val = item.get("Value")
            if isinstance(val, str):
                attrs[item["Name"]] = val

    email = attrs.get("email", "").strip().lower() or None
    email_verified = attrs.get("email_verified", "").strip().lower() == "true"
    name = attrs.get("name", "").strip() or None
    return email, email_verified, name


def upsert_cognito_user(
    db: Session,
    claims: CognitoVerifiedClaims,
    *,
    access_token: str | None = None,
    settings: Settings | None = None,
) -> User:
    """Resolve or safely provision a persisted User from verified Cognito identity."""
    users = SQLAlchemyUserRepository(db)

    existing_by_sub = users.get_by_cognito_sub(claims.sub)
    if existing_by_sub is not None:
        changed = False
        # Preserve profile names edited via PATCH /users/me; only backfill blank placeholders.
        if (
            not existing_by_sub.name.strip()
            or existing_by_sub.name == "Family Member"
        ) and claims.name:
            existing_by_sub.name = claims.name
            changed = True
        if (
            claims.email
            and claims.email_verified
            and claims.email != existing_by_sub.email
            and users.get_by_email(claims.email) is None
        ):
            existing_by_sub.email = claims.email
            changed = True
        if changed:
            db.commit()
            db.refresh(existing_by_sub)
        return existing_by_sub

    resolved_claims_email = claims.email
    resolved_claims_email_verified = claims.email_verified
    resolved_claims_name = claims.name

    # Standard Cognito access tokens omit email and name unless enriched;
    # resolve them once from Cognito GetUser when provisioning a new identity.
    if (
        access_token
        and settings is not None
        and (resolved_claims_email is None or resolved_claims_name is None)
    ):
        attr_email, attr_verified, attr_name = fetch_cognito_profile_attributes(
            access_token, settings
        )
        if resolved_claims_email is None and attr_email is not None:
            resolved_claims_email = attr_email
            resolved_claims_email_verified = attr_verified
        elif resolved_claims_email is not None and attr_verified:
            resolved_claims_email_verified = True
        if resolved_claims_name is None and attr_name is not None:
            resolved_claims_name = attr_name

    # Never link an existing unlinked account unless Cognito confirmed email_verified=True.
    if resolved_claims_email and resolved_claims_email_verified:
        existing_by_email = users.get_by_email(resolved_claims_email)
        if existing_by_email is not None:
            if existing_by_email.cognito_sub is not None:
                raise CognitoAuthError(
                    "Email is already linked to a different Cognito identity."
                )
            existing_by_email.cognito_sub = claims.sub
            if (
                (not existing_by_email.name.strip() or existing_by_email.name == "Family Member")
                and resolved_claims_name
            ):
                existing_by_email.name = resolved_claims_name
            db.commit()
            db.refresh(existing_by_email)
            return existing_by_email

    resolved_email = (
        resolved_claims_email
        if (resolved_claims_email and resolved_claims_email_verified)
        else f"{claims.sub}@cognito.local"
    )
    if users.get_by_email(resolved_email) is not None:
        resolved_email = f"{claims.sub}@cognito.local"

    resolved_name = resolved_claims_name or claims.username or "Family Member"
    new_user = User(
        cognito_sub=claims.sub,
        name=resolved_name,
        email=resolved_email,
        preferred_language="Hinglish",
    )
    users.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user
