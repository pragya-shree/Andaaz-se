from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import httpx
import jwt
from jwt.algorithms import RSAAlgorithm
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import create_engine_from_url, get_db, init_db
from app.main import create_app
from app.models import User
from app.modules.auth.cognito import clear_jwks_cache

_POOL_ID = "us-east-1_TestPool1"
_CLIENT_ID = "test-app-client-123"
_REGION = "us-east-1"
_ISSUER = f"https://cognito-idp.{_REGION}.amazonaws.com/{_POOL_ID}"


def _generate_rsa_pair(kid: str) -> tuple[Any, dict[str, Any]]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = kid
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "RS256"
    return private_key, public_jwk


def _make_token(
    private_key: Any,
    kid: str,
    *,
    sub: str = "cognito-sub-123",
    issuer: str = _ISSUER,
    client_id: str = _CLIENT_ID,
    token_use: str = "access",
    exp_delta: timedelta = timedelta(minutes=30),
    extra: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": sub,
        "iss": issuer,
        "client_id": client_id,
        "token_use": token_use,
        "username": "priya_mehta",
        "iat": int(now.timestamp()),
        "exp": int((now + exp_delta).timestamp()),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": kid})


@pytest.fixture()
def cognito_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[
    tuple[TestClient, sessionmaker[Session], Any, dict[str, Any], dict[str, int]],
    None,
    None,
]:
    clear_jwks_cache()
    private_key, public_jwk = _generate_rsa_pair("kid-primary")
    jwks_calls = {"count": 0}
    jwks_payload: dict[str, Any] = {"keys": [public_jwk]}

    def fake_httpx_get(url: str, timeout: float = 5.0) -> httpx.Response:
        assert url == f"{_ISSUER}/.well-known/jwks.json"
        jwks_calls["count"] += 1
        return httpx.Response(200, json=jwks_payload, request=httpx.Request("GET", url))

    monkeypatch.setattr("app.modules.auth.cognito.httpx.get", fake_httpx_get)
    monkeypatch.setattr(
        "app.modules.auth.cognito.fetch_cognito_profile_attributes",
        lambda _token, _settings: (None, False, None),
    )

    db_file = tmp_path / "cognito_auth.db"
    test_engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(test_engine)
    testing_session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    test_app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = testing_session_local()
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    test_settings = Settings(
        app_env="production",
        enable_dev_auth=False,
        aws_region=_REGION,
        cognito_user_pool_id=_POOL_ID,
        cognito_app_client_id=_CLIENT_ID,
    )
    test_app.dependency_overrides[get_db] = override_get_db
    test_app.dependency_overrides[get_settings] = lambda: test_settings

    with TestClient(test_app) as client:
        yield client, testing_session_local, private_key, jwks_payload, jwks_calls

    clear_jwks_cache()
    test_app.dependency_overrides.clear()
    test_engine.dispose()


def test_cognito_valid_token_provisions_by_sub_and_caches_jwks(
    cognito_env: tuple[TestClient, sessionmaker[Session], Any, dict[str, Any], dict[str, int]],
) -> None:
    client, session_factory, private_key, _, jwks_calls = cognito_env
    token = _make_token(
        private_key,
        "kid-primary",
        sub="sub-priya-001",
        extra={"email": "priya@example.com", "email_verified": True, "name": "Priya Mehta"},
    )

    res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    body = res.json()
    assert body["auth_mode"] == "cognito"
    assert body["user"]["email"] == "priya@example.com"
    assert body["user"]["name"] == "Priya Mehta"
    user_id = body["user"]["user_id"]

    # Second request reuses cached JWKS, resolves same user by cognito_sub,
    # and preserves existing User.name instead of overwriting profile edits.
    token_2 = _make_token(
        private_key,
        "kid-primary",
        sub="sub-priya-001",
        extra={"name": "Priya M."},
    )
    res_2 = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token_2}"})
    assert res_2.status_code == 200
    assert res_2.json()["user"]["user_id"] == user_id
    assert res_2.json()["user"]["name"] == "Priya Mehta"
    assert jwks_calls["count"] == 1

    # Explicit profile edit persists even across subsequent Cognito token logins
    patch_res = client.patch(
        "/api/v1/users/me",
        json={"name": "Priya Didi"},
        headers={"Authorization": f"Bearer {token_2}"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["name"] == "Priya Didi"

    res_3 = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token_2}"})
    assert res_3.status_code == 200
    assert res_3.json()["user"]["name"] == "Priya Didi"

    # Can create a family using Cognito identity
    fam_res = client.post(
        "/api/v1/families",
        json={"family_name": "Priya's Kitchen"},
        headers={"Authorization": f"Bearer {token_2}"},
    )
    assert fam_res.status_code == 201
    assert fam_res.json()["owner_id"] == user_id

    with session_factory() as db:
        stored = db.get(User, user_id)
        assert stored is not None
        assert stored.cognito_sub == "sub-priya-001"


def test_cognito_rejects_expired_wrong_client_wrong_issuer_id_token_and_malformed(
    cognito_env: tuple[TestClient, sessionmaker[Session], Any, dict[str, Any], dict[str, int]],
) -> None:
    client, _, private_key, _, _ = cognito_env

    expired = _make_token(private_key, "kid-primary", exp_delta=timedelta(minutes=-5))
    wrong_client = _make_token(private_key, "kid-primary", client_id="wrong-client")
    wrong_issuer = _make_token(
        private_key,
        "kid-primary",
        issuer="https://cognito-idp.us-east-1.amazonaws.com/us-east-1_Other",
    )
    id_token_use = _make_token(private_key, "kid-primary", token_use="id")
    other_key, _ = _generate_rsa_pair("kid-primary")
    bad_signature = _make_token(other_key, "kid-primary")
    unsigned_alg_none = jwt.encode(
        {
            "sub": "attacker",
            "iss": _ISSUER,
            "client_id": _CLIENT_ID,
            "token_use": "access",
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()),
        },
        key=None,
        algorithm="none",
    )

    for invalid_token in (
        expired,
        wrong_client,
        wrong_issuer,
        id_token_use,
        bad_signature,
        unsigned_alg_none,
        "not-a-jwt",
    ):
        res = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {invalid_token}"},
        )
        assert res.status_code == 401


def test_cognito_key_rotation_refreshes_jwks_and_blocks_dev_auth_in_production(
    cognito_env: tuple[TestClient, sessionmaker[Session], Any, dict[str, Any], dict[str, int]],
) -> None:
    client, session_factory, private_key, jwks_payload, jwks_calls = cognito_env

    # Warm JWKS cache with primary key
    primary_token = _make_token(private_key, "kid-primary", sub="sub-warmup")
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {primary_token}"}).status_code
        == 200
    )
    assert jwks_calls["count"] == 1

    # Dev auth & dev bootstrap are disabled in production even if Cognito is active
    with session_factory() as db:
        u = User(name="Dev User", email="dev@example.com")
        db.add(u)
        db.commit()
        db.refresh(u)
        dev_user_id = u.user_id

    assert client.post("/api/v1/auth/dev-bootstrap").status_code == 403
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"X-Dev-User-Id": dev_user_id},
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer dev:{dev_user_id}"},
        ).status_code
        == 401
    )

    # Rotate key in JWKS and ensure verifier refreshes once on unknown kid
    rotated_priv, rotated_pub = _generate_rsa_pair("kid-rotated")
    jwks_payload["keys"].append(rotated_pub)
    rotated_token = _make_token(rotated_priv, "kid-rotated", sub="sub-rotated-user")

    res = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {rotated_token}"},
    )
    assert res.status_code == 200
    assert res.json()["user"]["name"] == "priya_mehta"
    assert jwks_calls["count"] == 2


def test_cognito_missing_claims_resolves_via_get_user_and_guards_unverified_email(
    cognito_env: tuple[TestClient, sessionmaker[Session], Any, dict[str, Any], dict[str, int]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session_factory, private_key, _, _ = cognito_env

    # Pre-existing unlinked user must NOT be linked by unverified email,
    # and MUST be safely linked once GetUser confirms email_verified=True.
    with session_factory() as db:
        existing_unlinked = User(name="Asha Mehta", email="asha@example.com")
        db.add(existing_unlinked)
        db.commit()
        db.refresh(existing_unlinked)
        unlinked_id = existing_unlinked.user_id

    # Case 1: unverified email does not hijack existing account; creates isolated identity instead
    monkeypatch.setattr(
        "app.modules.auth.cognito.fetch_cognito_profile_attributes",
        lambda _token, _settings: ("asha@example.com", False, "Stranger"),
    )
    unverified_token = _make_token(
        private_key,
        "kid-primary",
        sub="sub-unverified-1",
    )
    res_unverified = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {unverified_token}"}
    )
    assert res_unverified.status_code == 200
    assert res_unverified.json()["user"]["user_id"] != unlinked_id
    assert res_unverified.json()["user"]["email"] == "sub-unverified-1@cognito.local"

    # Case 2: verified email returned from Cognito GetUser safely links existing unlinked row
    monkeypatch.setattr(
        "app.modules.auth.cognito.fetch_cognito_profile_attributes",
        lambda _token, _settings: ("asha@example.com", True, "Asha Cognito"),
    )
    verified_token = _make_token(
        private_key,
        "kid-primary",
        sub="sub-asha-verified",
    )
    res_verified = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {verified_token}"}
    )
    assert res_verified.status_code == 200
    assert res_verified.json()["user"]["user_id"] == unlinked_id
    assert res_verified.json()["user"]["name"] == "Asha Mehta"
