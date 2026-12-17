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


@pytest.fixture()
def user_test_env(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "users_test.db"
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

    test_app.dependency_overrides[get_db] = override_get_db

    with TestClient(test_app) as client:
        yield client, testing_session_local

    test_app.dependency_overrides.clear()
    test_engine.dispose()


def test_patch_profile_requires_authentication(
    user_test_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = user_test_env
    res = client.patch("/api/v1/users/me", json={"name": "New Name"})
    assert res.status_code == 401


def test_dev_auth_user_can_update_profile_and_persists(
    user_test_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = user_test_env

    boot = client.post("/api/v1/auth/dev-bootstrap").json()
    user_id = boot["user"]["user_id"]
    original_email = boot["user"]["email"]
    headers = {"X-Dev-User-Id": user_id}

    patch_res = client.patch(
        "/api/v1/users/me",
        json={"name": "  Kamla Devi Mehta  ", "preferred_language": "English"},
        headers=headers,
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["user_id"] == user_id
    assert updated["name"] == "Kamla Devi Mehta"
    assert updated["preferred_language"] == "English"
    assert updated["email"] == original_email

    # Persists across subsequent GET /api/v1/auth/me
    me_res = client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code == 200
    assert me_res.json()["user"]["name"] == "Kamla Devi Mehta"
    assert me_res.json()["user"]["preferred_language"] == "English"


def test_patch_profile_rejects_protected_fields_and_invalid_values(
    user_test_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = user_test_env
    boot = client.post("/api/v1/auth/dev-bootstrap").json()
    headers = {"X-Dev-User-Id": boot["user"]["user_id"]}

    for forbidden_payload in (
        {"email": "attacker@example.com"},
        {"cognito_sub": "spoofed-sub"},
        {"user_id": "other-user"},
        {"role": "OWNER"},
        {"family_id": "fam-99"},
    ):
        res = client.patch("/api/v1/users/me", json=forbidden_payload, headers=headers)
        assert res.status_code == 422

    for invalid_payload in (
        {"name": "   "},
        {"name": "A"},
        {"preferred_language": " "},
        {"preferred_language": "X"},
    ):
        res = client.patch("/api/v1/users/me", json=invalid_payload, headers=headers)
        assert res.status_code == 422


def test_cognito_authenticated_user_can_update_own_profile(
    user_test_env: tuple[TestClient, sessionmaker[Session]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session_factory = user_test_env
    clear_jwks_cache()

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = json.loads(RSAAlgorithm.to_jwk(private_key.public_key()))
    public_jwk["kid"] = "kid-profile-test"
    public_jwk["use"] = "sig"
    public_jwk["alg"] = "RS256"

    pool_id = "us-east-1_ProfilePool"
    client_id = "profile-client-1"
    issuer = f"https://cognito-idp.us-east-1.amazonaws.com/{pool_id}"

    def fake_httpx_get(url: str, timeout: float = 5.0) -> httpx.Response:
        return httpx.Response(
            200,
            json={"keys": [public_jwk]},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr("app.modules.auth.cognito.httpx.get", fake_httpx_get)
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        app_env="production",
        enable_dev_auth=False,
        aws_region="us-east-1",
        cognito_user_pool_id=pool_id,
        cognito_app_client_id=client_id,
    )

    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "sub-profile-user-1",
            "iss": issuer,
            "client_id": client_id,
            "token_use": "access",
            "email": "ananya@example.com",
            "email_verified": True,
            "name": "Ananya Mehta",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=30)).timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "kid-profile-test"},
    )
    headers = {"Authorization": f"Bearer {token}"}

    me_before = client.get("/api/v1/auth/me", headers=headers)
    assert me_before.status_code == 200
    user_id = me_before.json()["user"]["user_id"]

    patch_res = client.patch(
        "/api/v1/users/me",
        json={"name": "Ananya M.", "preferred_language": "Hindi"},
        headers=headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["name"] == "Ananya M."
    assert patch_res.json()["preferred_language"] == "Hindi"

    with session_factory() as db:
        stored = db.get(User, user_id)
        assert stored is not None
        assert stored.name == "Ananya M."
        assert stored.preferred_language == "Hindi"
        assert stored.cognito_sub == "sub-profile-user-1"

    clear_jwks_cache()
