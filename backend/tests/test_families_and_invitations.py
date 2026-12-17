from collections.abc import Generator
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import create_engine_from_url, get_db, init_db, utc_now
from app.main import create_app
from app.models import FamilyRole, Invitation, InvitationStatus, User
from app.modules.invitations.service import hash_secret, normalize_invitation_code


@pytest.fixture()
def isolated_env(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker[Session], dict[str, User]], None, None]:
    db_file = tmp_path / "api_test.db"
    test_engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(test_engine)
    testing_session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    with testing_session_local() as seed_db:
        owner = User(name="Kamla Mehta", email="kamla@example.com", preferred_language="Hindi")
        relative = User(name="Ananya Mehta", email="ananya@example.com", preferred_language="Hinglish")
        cousin = User(name="Kabir Mehta", email="kabir@example.com", preferred_language="English")
        outsider = User(name="Vikram Rao", email="vikram@example.com", preferred_language="English")
        seed_db.add_all([owner, relative, cousin, outsider])
        seed_db.commit()
        for user in (owner, relative, cousin, outsider):
            seed_db.refresh(user)
        users = {
            "owner": owner,
            "relative": relative,
            "cousin": cousin,
            "outsider": outsider,
        }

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
        yield client, testing_session_local, users

    test_app.dependency_overrides.clear()
    test_engine.dispose()


def _auth_headers(user: User) -> dict[str, str]:
    return {"X-Dev-User-Id": user.user_id}


def test_family_creation_sets_owner_membership_and_lists_families(
    isolated_env: tuple[TestClient, sessionmaker[Session], dict[str, User]],
) -> None:
    client, _, users = isolated_env
    owner = users["owner"]
    outsider = users["outsider"]

    res = client.post(
        "/api/v1/families",
        json={"family_name": "Mehta Parivaar Kitchen", "require_owner_approval": True},
        headers=_auth_headers(owner),
    )
    assert res.status_code == 201
    family = res.json()
    assert family["family_name"] == "Mehta Parivaar Kitchen"
    assert family["owner_id"] == owner.user_id
    assert family["require_owner_approval"] is True

    membership_res = client.get(
        f"/api/v1/families/{family['family_id']}/membership",
        headers=_auth_headers(owner),
    )
    assert membership_res.status_code == 200
    assert membership_res.json()["role"] == FamilyRole.OWNER.value

    owner_families = client.get("/api/v1/families", headers=_auth_headers(owner))
    assert owner_families.status_code == 200
    assert len(owner_families.json()) == 1

    outsider_families = client.get("/api/v1/families", headers=_auth_headers(outsider))
    assert outsider_families.status_code == 200
    assert outsider_families.json() == []


def test_unauthorized_access_and_owner_only_updates(
    isolated_env: tuple[TestClient, sessionmaker[Session], dict[str, User]],
) -> None:
    client, _, users = isolated_env
    owner = users["owner"]
    relative = users["relative"]
    outsider = users["outsider"]

    family = client.post(
        "/api/v1/families",
        json={"family_name": "Mehta Kitchen", "require_owner_approval": False},
        headers=_auth_headers(owner),
    ).json()
    family_id = family["family_id"]

    # Outsider cannot read family details, members, membership, or invitations
    assert client.get(f"/api/v1/families/{family_id}", headers=_auth_headers(outsider)).status_code == 403
    assert client.get(f"/api/v1/families/{family_id}/members", headers=_auth_headers(outsider)).status_code == 403
    assert client.get(f"/api/v1/families/{family_id}/membership", headers=_auth_headers(outsider)).status_code == 403
    assert client.get(f"/api/v1/families/{family_id}/invitations", headers=_auth_headers(outsider)).status_code == 403

    # Nonexistent family returns 404
    assert client.get("/api/v1/families/missing-family", headers=_auth_headers(owner)).status_code == 404

    # Invite and let relative join (approval disabled)
    invite = client.post(
        f"/api/v1/families/{family_id}/invitations",
        json={},
        headers=_auth_headers(owner),
    ).json()
    accept_res = client.post(
        f"/api/v1/families/{family_id}/invitations/accept",
        json={"code": invite["invitation_code"], "relation": "Granddaughter"},
        headers=_auth_headers(relative),
    )
    assert accept_res.status_code == 201
    assert accept_res.json()["role"] == FamilyRole.MEMBER.value

    # Regular MEMBER can read family and list members, but cannot update family or list invitations
    assert client.get(f"/api/v1/families/{family_id}", headers=_auth_headers(relative)).status_code == 200
    members_res = client.get(f"/api/v1/families/{family_id}/members", headers=_auth_headers(relative))
    assert members_res.status_code == 200
    assert len(members_res.json()) == 2

    assert (
        client.patch(
            f"/api/v1/families/{family_id}",
            json={"family_name": "Hijacked"},
            headers=_auth_headers(relative),
        ).status_code
        == 403
    )
    assert client.get(f"/api/v1/families/{family_id}/invitations", headers=_auth_headers(relative)).status_code == 403

    # Owner can update family
    patch_res = client.patch(
        f"/api/v1/families/{family_id}",
        json={"family_name": "Mehta Parivaar Kitchen", "require_owner_approval": True},
        headers=_auth_headers(owner),
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["family_name"] == "Mehta Parivaar Kitchen"
    assert patch_res.json()["require_owner_approval"] is True


def test_invitation_hash_only_storage_and_secret_omission(
    isolated_env: tuple[TestClient, sessionmaker[Session], dict[str, User]],
) -> None:
    client, session_factory, users = isolated_env
    owner = users["owner"]

    family = client.post(
        "/api/v1/families",
        json={"family_name": "Hash Check Family"},
        headers=_auth_headers(owner),
    ).json()
    family_id = family["family_id"]

    create_res = client.post(
        f"/api/v1/families/{family_id}/invitations",
        json={"expires_in_days": 7, "max_uses": 1},
        headers=_auth_headers(owner),
    )
    assert create_res.status_code == 201
    created = create_res.json()
    raw_code = created["invitation_code"]
    raw_token = created["invitation_token"]
    assert raw_code
    assert raw_token
    assert "code_hash" not in created
    assert "token_hash" not in created

    with session_factory() as db:
        stored = db.get(Invitation, created["invitation_id"])
        assert stored is not None
        assert stored.code_hash == hash_secret(normalize_invitation_code(raw_code))
        assert stored.token_hash == hash_secret(raw_token)
        assert stored.code_hash != raw_code
        assert stored.token_hash != raw_token

    list_res = client.get(
        f"/api/v1/families/{family_id}/invitations",
        headers=_auth_headers(owner),
    )
    assert list_res.status_code == 200
    listed_item = list_res.json()[0]
    assert "invitation_code" not in listed_item
    assert "invitation_token" not in listed_item
    assert "code_hash" not in listed_item
    assert "token_hash" not in listed_item


def test_owner_approval_required_flow_and_duplicate_membership_prevention(
    isolated_env: tuple[TestClient, sessionmaker[Session], dict[str, User]],
) -> None:
    client, _, users = isolated_env
    owner = users["owner"]
    relative = users["relative"]

    family = client.post(
        "/api/v1/families",
        json={"family_name": "Approval Family", "require_owner_approval": True},
        headers=_auth_headers(owner),
    ).json()
    family_id = family["family_id"]

    invite = client.post(
        f"/api/v1/families/{family_id}/invitations",
        json={"max_uses": 2},
        headers=_auth_headers(owner),
    ).json()

    # Validate before approval: valid=True, can_accept=False
    val_before = client.post(
        f"/api/v1/families/{family_id}/invitations/validate",
        json={"code": invite["invitation_code"].lower()},
        headers=_auth_headers(relative),
    )
    assert val_before.status_code == 200
    assert val_before.json()["valid"] is True
    assert val_before.json()["can_accept"] is False
    assert val_before.json()["status"] == InvitationStatus.PENDING.value

    # Accept before approval must be blocked (403)
    blocked_accept = client.post(
        f"/api/v1/families/{family_id}/invitations/accept",
        json={"token": invite["invitation_token"]},
        headers=_auth_headers(relative),
    )
    assert blocked_accept.status_code == 403

    # Non-owner cannot approve
    assert (
        client.post(
            f"/api/v1/families/{family_id}/invitations/{invite['invitation_id']}/approve",
            headers=_auth_headers(relative),
        ).status_code
        == 403
    )

    # Owner approves
    approve_res = client.post(
        f"/api/v1/families/{family_id}/invitations/{invite['invitation_id']}/approve",
        headers=_auth_headers(owner),
    )
    assert approve_res.status_code == 200
    assert approve_res.json()["status"] == InvitationStatus.APPROVED.value

    # Validate after approval: can_accept=True
    val_after = client.post(
        f"/api/v1/families/{family_id}/invitations/validate",
        json={"token": invite["invitation_token"]},
        headers=_auth_headers(relative),
    )
    assert val_after.status_code == 200
    assert val_after.json()["can_accept"] is True

    # Relative accepts successfully
    accept_res = client.post(
        f"/api/v1/families/{family_id}/invitations/accept",
        json={"token": invite["invitation_token"], "relation": "Granddaughter"},
        headers=_auth_headers(relative),
    )
    assert accept_res.status_code == 201

    # Same user cannot join twice even though max_uses=2 has 1 use remaining
    dup_res = client.post(
        f"/api/v1/families/{family_id}/invitations/accept",
        json={"token": invite["invitation_token"]},
        headers=_auth_headers(relative),
    )
    assert dup_res.status_code == 409


def test_invitation_usage_limits_and_replay_prevention(
    isolated_env: tuple[TestClient, sessionmaker[Session], dict[str, User]],
) -> None:
    client, _, users = isolated_env
    owner = users["owner"]
    relative = users["relative"]
    cousin = users["cousin"]

    family = client.post(
        "/api/v1/families",
        json={"family_name": "Usage Limit Family", "require_owner_approval": False},
        headers=_auth_headers(owner),
    ).json()
    family_id = family["family_id"]

    invite = client.post(
        f"/api/v1/families/{family_id}/invitations",
        json={"max_uses": 1},
        headers=_auth_headers(owner),
    ).json()

    first_accept = client.post(
        f"/api/v1/families/{family_id}/invitations/accept",
        json={"code": invite["invitation_code"]},
        headers=_auth_headers(relative),
    )
    assert first_accept.status_code == 201

    # Replay by another user after max_uses=1 exhausted must fail with 409
    replay = client.post(
        f"/api/v1/families/{family_id}/invitations/accept",
        json={"code": invite["invitation_code"]},
        headers=_auth_headers(cousin),
    )
    assert replay.status_code == 409

    val_exhausted = client.post(
        f"/api/v1/families/{family_id}/invitations/validate",
        json={"code": invite["invitation_code"]},
        headers=_auth_headers(cousin),
    )
    assert val_exhausted.status_code == 200
    assert val_exhausted.json()["valid"] is False
    assert val_exhausted.json()["remaining_uses"] == 0


def test_invitation_expiry_and_revocation(
    isolated_env: tuple[TestClient, sessionmaker[Session], dict[str, User]],
) -> None:
    client, session_factory, users = isolated_env
    owner = users["owner"]
    relative = users["relative"]
    cousin = users["cousin"]

    family = client.post(
        "/api/v1/families",
        json={"family_name": "Expiry Family", "require_owner_approval": False},
        headers=_auth_headers(owner),
    ).json()
    family_id = family["family_id"]

    # 1) Revocation flow
    rev_invite = client.post(
        f"/api/v1/families/{family_id}/invitations",
        json={},
        headers=_auth_headers(owner),
    ).json()

    revoke_res = client.post(
        f"/api/v1/families/{family_id}/invitations/{rev_invite['invitation_id']}/revoke",
        headers=_auth_headers(owner),
    )
    assert revoke_res.status_code == 200
    assert revoke_res.json()["status"] == InvitationStatus.REVOKED.value

    val_revoked = client.post(
        f"/api/v1/families/{family_id}/invitations/validate",
        json={"code": rev_invite["invitation_code"]},
        headers=_auth_headers(relative),
    )
    assert val_revoked.status_code == 200
    assert val_revoked.json()["valid"] is False
    assert val_revoked.json()["status"] == InvitationStatus.REVOKED.value

    accept_revoked = client.post(
        f"/api/v1/families/{family_id}/invitations/accept",
        json={"code": rev_invite["invitation_code"]},
        headers=_auth_headers(relative),
    )
    assert accept_revoked.status_code == 400

    # 2) Expiry flow
    exp_invite = client.post(
        f"/api/v1/families/{family_id}/invitations",
        json={},
        headers=_auth_headers(owner),
    ).json()

    with session_factory() as db:
        row = db.get(Invitation, exp_invite["invitation_id"])
        assert row is not None
        row.expires_at = utc_now() - timedelta(minutes=5)
        db.commit()

    val_expired = client.post(
        f"/api/v1/families/{family_id}/invitations/validate",
        json={"token": exp_invite["invitation_token"]},
        headers=_auth_headers(cousin),
    )
    assert val_expired.status_code == 200
    assert val_expired.json()["valid"] is False
    assert val_expired.json()["status"] == InvitationStatus.EXPIRED.value

    accept_expired = client.post(
        f"/api/v1/families/{family_id}/invitations/accept",
        json={"token": exp_invite["invitation_token"]},
        headers=_auth_headers(cousin),
    )
    assert accept_expired.status_code == 400


def test_dev_authentication_disabled_outside_development(
    isolated_env: tuple[TestClient, sessionmaker[Session], dict[str, User]],
) -> None:
    client, _, users = isolated_env
    owner = users["owner"]

    # Missing header returns 401
    assert client.get("/api/v1/families").status_code == 401
    # Unknown user returns 401
    assert client.get("/api/v1/families", headers={"X-Dev-User-Id": "ghost-user"}).status_code == 401

    # Bearer dev:<user_id> works in development
    assert (
        client.get(
            "/api/v1/families",
            headers={"Authorization": f"Bearer dev:{owner.user_id}"},
        ).status_code
        == 200
    )

    # Disabled in production environment
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        app_env="production",
        enable_dev_auth=True,
    )
    prod_res = client.get("/api/v1/families", headers=_auth_headers(owner))
    assert prod_res.status_code == 401

    # Disabled when enable_dev_auth=False even in development
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        app_env="development",
        enable_dev_auth=False,
    )
    disabled_res = client.get("/api/v1/families", headers=_auth_headers(owner))
    assert disabled_res.status_code == 401


def test_dev_bootstrap_idempotent_and_gated(
    isolated_env: tuple[TestClient, sessionmaker[Session], dict[str, User]],
) -> None:
    client, _, _ = isolated_env

    first = client.post("/api/v1/auth/dev-bootstrap")
    assert first.status_code == 200
    first_payload = first.json()
    assert first_payload["user"]["email"] == "kamla.mehta@example.com"
    assert len(first_payload["families"]) == 1
    assert first_payload["families"][0]["family_name"] == "Mehta Parivaar Kitchen"

    # Repeated calls return the exact same user and family without duplicates
    second = client.post("/api/v1/auth/dev-bootstrap")
    assert second.status_code == 200
    second_payload = second.json()
    assert second_payload["user"]["user_id"] == first_payload["user"]["user_id"]
    assert second_payload["families"][0]["family_id"] == first_payload["families"][0]["family_id"]

    # Bootstrapped user works with X-Dev-User-Id on family endpoints
    families_res = client.get(
        "/api/v1/families",
        headers={"X-Dev-User-Id": first_payload["user"]["user_id"]},
    )
    assert families_res.status_code == 200
    assert len(families_res.json()) == 1

    # Disabled in production and when enable_dev_auth=False
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        app_env="production",
        enable_dev_auth=True,
    )
    assert client.post("/api/v1/auth/dev-bootstrap").status_code == 403

    client.app.dependency_overrides[get_settings] = lambda: Settings(
        app_env="development",
        enable_dev_auth=False,
    )
    assert client.post("/api/v1/auth/dev-bootstrap").status_code == 403
