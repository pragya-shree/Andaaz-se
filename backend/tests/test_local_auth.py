from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
import jwt
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings, validate_production_settings
from app.core.database import create_engine_from_url, get_db, init_db
from app.core.rate_limit import _memory_limiter
from app.main import create_app
from app.models import User

_TEST_JWT_SECRET = "test-only-local-jwt-signing-secret-with-more-than-32-bytes"


def _make_local_env(
    tmp_path: Path,
    *,
    app_env: str = "production",
    jwt_secret_key: str | None = _TEST_JWT_SECRET,
    rate_limit_auth_per_minute: int = 30,
) -> tuple[TestClient, sessionmaker[Session]]:
    _memory_limiter.clear()
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "local_auth.db"
    test_engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(test_engine)
    session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    test_settings = Settings(
        app_env=app_env,
        debug=False,
        enable_dev_auth=False,
        database_url=f"sqlite:///{db_file}",
        jwt_secret_key=jwt_secret_key,
        jwt_access_token_expire_minutes=60,
        cors_origins=["https://app.andaazse.com"],
        rate_limit_backend="memory",
        rate_limit_auth_per_minute=rate_limit_auth_per_minute,
    )

    # Bypass validate_production_settings on create_app only because tests use temp SQLite;
    # validate_production_settings itself is tested explicitly below with PostgreSQL URLs.
    app = create_app(
        Settings(
            app_env="development",
            debug=False,
            enable_dev_auth=False,
            jwt_secret_key=jwt_secret_key,
            rate_limit_backend="memory",
            rate_limit_auth_per_minute=rate_limit_auth_per_minute,
        )
    )

    def override_get_db() -> Generator[Session, None, None]:
        db = session_local()
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    client = TestClient(app)
    client._test_engine = test_engine  # type: ignore[attr-defined]
    client._test_app = app  # type: ignore[attr-defined]
    return client, session_local


@pytest.fixture()
def local_auth_env(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    client, session_local = _make_local_env(tmp_path)
    with client:
        yield client, session_local
    client._test_app.dependency_overrides.clear()  # type: ignore[attr-defined]
    client._test_engine.dispose()  # type: ignore[attr-defined]
    _memory_limiter.clear()


def test_register_hashes_password_with_argon2id_and_allows_downstream_flows(
    local_auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = local_auth_env

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "  Priya Mehta  ",
            "email": "  Priya.Mehta@Example.COM ",
            "password": "StrongPassword!123",
            "preferred_language": "Hinglish",
        },
    )
    assert reg.status_code == 201
    body = reg.json()
    assert body["token_type"] == "bearer"
    assert body["auth_mode"] == "local"
    assert body["expires_in"] == 3600
    assert body["user"]["email"] == "priya.mehta@example.com"
    assert body["user"]["name"] == "Priya Mehta"
    assert "password_hash" not in body["user"]
    assert "token_version" not in body["user"]

    user_id = body["user"]["user_id"]
    token = body["access_token"]

    with session_factory() as db:
        stored = db.get(User, user_id)
        assert stored is not None
        assert stored.password_hash is not None
        assert stored.password_hash.startswith("$argon2id$")
        assert stored.password_hash != "StrongPassword!123"
        assert stored.token_version == 1

    # Duplicate email (case-insensitive) is rejected
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Other User",
            "email": "priya.mehta@example.com",
            "password": "AnotherPassword!123",
        },
    )
    assert dup.status_code == 409

    # Token works for /auth/me, /users/me, families, and recipes
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["auth_mode"] == "local"
    assert me.json()["user"]["user_id"] == user_id

    patch_me = client.patch(
        "/api/v1/users/me",
        json={"name": "Priya Didi"},
        headers=headers,
    )
    assert patch_me.status_code == 200
    assert patch_me.json()["name"] == "Priya Didi"

    # Protected credential columns cannot be modified via PATCH /users/me
    bad_patch = client.patch(
        "/api/v1/users/me",
        json={"password_hash": "hacked"},
        headers=headers,
    )
    assert bad_patch.status_code == 422

    fam = client.post(
        "/api/v1/families",
        json={"family_name": "Mehta Kitchen"},
        headers=headers,
    )
    assert fam.status_code == 201
    family_id = fam.json()["family_id"]

    rec = client.post(
        "/api/v1/recipes",
        json={
            "family_id": family_id,
            "title": "Dadi's Chai",
            "original_language": "Hinglish",
            "ingredients": [
                {
                    "name": "Adrak",
                    "quantity": "thoda sa",
                    "original_phrase": "thoda sa adrak",
                    "certainty": "INFERRED",
                    "display_order": 0,
                }
            ],
            "instructions": [
                {"step_number": 1, "instruction": "Boil water with crushed ginger."}
            ],
        },
        headers=headers,
    )
    assert rec.status_code == 201


def test_login_validates_credentials_and_blocks_dev_auth_in_production(
    local_auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = local_auth_env

    # Seed a passwordless user (like a dev or Cognito-only row)
    with session_factory() as db:
        passwordless = User(
            name="Passwordless User",
            email="nopass@example.com",
            preferred_language="English",
            password_hash=None,
        )
        db.add(passwordless)
        db.commit()
        passwordless_id = passwordless.user_id

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Aarav Mehta",
            "email": "aarav@example.com",
            "password": "MySecretPassword9",
        },
    )
    assert reg.status_code == 201

    ok_login = client.post(
        "/api/v1/auth/login",
        json={"email": " AARAV@EXAMPLE.COM ", "password": "MySecretPassword9"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["user"]["email"] == "aarav@example.com"

    # Wrong password, missing user, and passwordless user all fail uniformly with 401
    for email, pwd in (
        ("aarav@example.com", "WrongPassword!"),
        ("missing@example.com", "MySecretPassword9"),
        ("nopass@example.com", "MySecretPassword9"),
    ):
        res = client.post("/api/v1/auth/login", json={"email": email, "password": pwd})
        assert res.status_code == 401
        assert res.json()["detail"] == "Invalid email or password."

    # Dev auth must remain blocked when app_env=production and enable_dev_auth=False
    assert client.post("/api/v1/auth/dev-bootstrap").status_code == 403
    assert (
        client.get("/api/v1/auth/me", headers={"X-Dev-User-Id": passwordless_id}).status_code
        == 401
    )
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer dev:{passwordless_id}"},
        ).status_code
        == 401
    )


def test_local_jwt_rejects_expired_tampered_and_invalid_tokens(
    local_auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = local_auth_env
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Meera",
            "email": "meera@example.com",
            "password": "SafePassword!42",
        },
    )
    assert reg.status_code == 201
    user_id = reg.json()["user"]["user_id"]
    now = datetime.now(timezone.utc)

    def sign(claims: dict[str, object], secret: str = _TEST_JWT_SECRET) -> str:
        return jwt.encode(claims, secret, algorithm="HS256")

    base_claims = {
        "sub": user_id,
        "token_use": "access",
        "ver": 1,
        "iss": "andaaz-se-api",
        "aud": "andaaz-se-client",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=15)).timestamp()),
    }

    expired = sign({**base_claims, "exp": int((now - timedelta(minutes=1)).timestamp())})
    wrong_secret = sign(base_claims, secret="completely-different-secret-key-with-32-plus-bytes")
    wrong_issuer = sign({**base_claims, "iss": "evil-issuer"})
    wrong_audience = sign({**base_claims, "aud": "evil-audience"})
    wrong_use = sign({**base_claims, "token_use": "refresh"})
    wrong_ver = sign({**base_claims, "ver": 99})
    unknown_sub = sign({**base_claims, "sub": "nonexistent-user-id"})
    unsigned_none = jwt.encode(base_claims, key=None, algorithm="none")

    valid_token = reg.json()["access_token"]
    header_part, payload_part, sig_part = valid_token.split(".")
    tampered = f"{header_part}.{payload_part}x.{sig_part}"

    for bad_token in (
        expired,
        wrong_secret,
        wrong_issuer,
        wrong_audience,
        wrong_use,
        wrong_ver,
        unknown_sub,
        unsigned_none,
        tampered,
        "not-even-a-jwt",
    ):
        res = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {bad_token}"},
        )
        assert res.status_code == 401


def test_change_password_rotates_token_version_and_revokes_prior_jwt(
    local_auth_env: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, _ = local_auth_env
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Kavita",
            "email": "kavita@example.com",
            "password": "OldPassword!123",
        },
    )
    assert reg.status_code == 201
    old_token = reg.json()["access_token"]

    # Wrong current password rejected
    wrong = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "WrongPassword!",
            "new_password": "NewPassword!456",
        },
        headers={"Authorization": f"Bearer {old_token}"},
    )
    assert wrong.status_code == 401

    # Same password rejected
    same = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "OldPassword!123",
            "new_password": "OldPassword!123",
        },
        headers={"Authorization": f"Bearer {old_token}"},
    )
    assert same.status_code == 400

    # Valid password change succeeds and issues fresh token
    changed = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "OldPassword!123",
            "new_password": "NewPassword!456",
        },
        headers={"Authorization": f"Bearer {old_token}"},
    )
    assert changed.status_code == 200
    new_token = changed.json()["access_token"]
    assert new_token != old_token

    # Old JWT is immediately revoked via token_version mismatch
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code
        == 401
    )
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_token}"}).status_code
        == 200
    )

    # Old password no longer works; new password works
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "kavita@example.com", "password": "OldPassword!123"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "kavita@example.com", "password": "NewPassword!456"},
        ).status_code
        == 200
    )


def test_auth_endpoints_enforce_rate_limits_and_missing_secret_returns_503(
    tmp_path: Path,
) -> None:
    unconfigured_client, _ = _make_local_env(tmp_path / "unconfigured", jwt_secret_key=None)
    with unconfigured_client:
        res = unconfigured_client.post(
            "/api/v1/auth/register",
            json={
                "name": "No Secret",
                "email": "nosecret@example.com",
                "password": "ValidPassword!123",
            },
        )
        assert res.status_code == 503
    unconfigured_client._test_app.dependency_overrides.clear()  # type: ignore[attr-defined]
    unconfigured_client._test_engine.dispose()  # type: ignore[attr-defined]

    limited_client, _ = _make_local_env(
        tmp_path / "limited",
        rate_limit_auth_per_minute=2,
    )
    with limited_client:
        for _ in range(2):
            r = limited_client.post(
                "/api/v1/auth/login",
                json={"email": "someone@example.com", "password": "BadPassword!"},
            )
            assert r.status_code == 401

        blocked = limited_client.post(
            "/api/v1/auth/login",
            json={"email": "someone@example.com", "password": "BadPassword!"},
        )
        assert blocked.status_code == 429
        assert "Retry-After" in blocked.headers
    limited_client._test_app.dependency_overrides.clear()  # type: ignore[attr-defined]
    limited_client._test_engine.dispose()  # type: ignore[attr-defined]
    _memory_limiter.clear()


def test_production_validation_accepts_local_jwt_without_cognito_and_rejects_weak_secrets() -> None:
    # Production with strong JWT_SECRET_KEY and no Cognito must pass validation
    local_prod = Settings(
        app_env="production",
        debug=False,
        enable_dev_auth=False,
        database_url="postgresql+psycopg://user:pass@localhost/andaaz_se",
        jwt_secret_key=_TEST_JWT_SECRET,
        cors_origins=["https://andaaz-se.pages.dev"],
    )
    validate_production_settings(local_prod)
    assert local_prod.aws_mode == "local-jwt-auth"
    assert local_prod.transcribe_enabled is False
    assert local_prod.bedrock_enabled is False
    assert local_prod.s3_audio_enabled is False

    # Missing both JWT_SECRET_KEY and Cognito in production must fail
    with pytest.raises(RuntimeError):
        validate_production_settings(
            Settings(
                app_env="production",
                debug=False,
                enable_dev_auth=False,
                database_url="postgresql+psycopg://user:pass@localhost/andaaz_se",
                cors_origins=["https://andaaz-se.pages.dev"],
            )
        )

    # Short or placeholder JWT_SECRET_KEY must fail
    for weak_secret in ("too-short", "replace-with-a-random-secret-key-at-least-32-chars"):
        with pytest.raises(RuntimeError):
            validate_production_settings(
                Settings(
                    app_env="production",
                    debug=False,
                    enable_dev_auth=False,
                    database_url="postgresql+psycopg://user:pass@localhost/andaaz_se",
                    jwt_secret_key=weak_secret,
                    cors_origins=["https://andaaz-se.pages.dev"],
                )
            )

    # Unsupported JWT_ALGORITHM must fail
    with pytest.raises(RuntimeError):
        validate_production_settings(
            Settings(
                app_env="production",
                debug=False,
                enable_dev_auth=False,
                database_url="postgresql+psycopg://user:pass@localhost/andaaz_se",
                jwt_secret_key=_TEST_JWT_SECRET,
                jwt_algorithm="none",
                cors_origins=["https://andaaz-se.pages.dev"],
            )
        )
