from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import create_engine_from_url, get_db, init_db
from app.main import create_app
from app.models import IngredientCertainty, RecipeStatus, User


@pytest.fixture()
def e2e_client(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker[Session]], None, None]:
    db_file = tmp_path / "e2e_workflow.db"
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


def test_end_to_end_family_and_recipe_workflow(
    e2e_client: tuple[TestClient, sessionmaker[Session]],
) -> None:
    client, session_factory = e2e_client

    # 1. Login / development bootstrap
    boot_res = client.post("/api/v1/auth/dev-bootstrap")
    assert boot_res.status_code == 200
    boot = boot_res.json()
    owner_id = boot["user"]["user_id"]
    family_id = boot["families"][0]["family_id"]
    owner_headers = {"X-Dev-User-Id": owner_id}

    # 2. Load authenticated user's families
    families_res = client.get("/api/v1/families", headers=owner_headers)
    assert families_res.status_code == 200
    assert families_res.json()[0]["family_id"] == family_id

    # 3. Open Family Circle and view members
    members_res = client.get(f"/api/v1/families/{family_id}/members", headers=owner_headers)
    assert members_res.status_code == 200
    assert len(members_res.json()) == 1
    assert members_res.json()[0]["role"] == "OWNER"

    # Join a second member via invitation to verify Cookbook visibility rules
    with session_factory() as db:
        relative = User(name="Ananya Mehta", email="ananya@example.com", preferred_language="Hinglish")
        db.add(relative)
        db.commit()
        db.refresh(relative)
        relative_headers = {"X-Dev-User-Id": relative.user_id}

    inv = client.post(
        f"/api/v1/families/{family_id}/invitations",
        json={"max_uses": 1},
        headers=owner_headers,
    ).json()
    assert (
        client.post(
            f"/api/v1/families/{family_id}/invitations/{inv['invitation_id']}/approve",
            headers=owner_headers,
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/families/{family_id}/invitations/accept",
            json={"code": inv["invitation_code"], "relation": "Granddaughter"},
            headers=relative_headers,
        ).status_code
        == 201
    )

    # 4. Create a recipe draft
    create_res = client.post(
        "/api/v1/recipes",
        json={
            "family_id": family_id,
            "title": "Dadi's Kali Dal",
            "description": "Slow-simmered urad dal.",
            "category": "Curries & Dal",
            "preparation_time": "1 hr 15 mins",
            "servings": 6,
            "original_language": "Hindi",
            "original_transcript": "Thoda sa namak aur andaaz se makkhan.",
            "ingredients": [
                {
                    "name": "White Butter",
                    "quantity": "andaaz se",
                    "original_phrase": "andaaz se makkhan",
                    "certainty": IngredientCertainty.EXPLICIT.value,
                    "display_order": 0,
                }
            ],
            "instructions": [
                {"step_number": 1, "instruction": "Soak dal overnight."}
            ],
        },
        headers=owner_headers,
    )
    assert create_res.status_code == 201
    recipe_id = create_res.json()["recipe_id"]

    # 5. Cookbook visibility: owner sees DRAFT, other regular member does NOT see owner's DRAFT
    owner_cookbook = client.get(f"/api/v1/recipes?family_id={family_id}", headers=owner_headers).json()
    assert owner_cookbook["total"] == 1
    member_cookbook = client.get(f"/api/v1/recipes?family_id={family_id}", headers=relative_headers).json()
    assert member_cookbook["total"] == 0

    # 6. Open Recipe Details
    detail_res = client.get(f"/api/v1/recipes/{recipe_id}", headers=owner_headers)
    assert detail_res.status_code == 200
    assert detail_res.json()["ingredients"][0]["quantity"] == "andaaz se"

    # 7. Edit and save the draft
    edit_res = client.patch(
        f"/api/v1/recipes/{recipe_id}",
        json={"title": "Dadi's Slow-Simmered Kali Dal", "servings": 8},
        headers=owner_headers,
    )
    assert edit_res.status_code == 200
    assert edit_res.json()["title"] == "Dadi's Slow-Simmered Kali Dal"

    # 8. Approve and publish according to backend permissions (member blocked, owner allowed)
    assert (
        client.post(
            f"/api/v1/recipes/{recipe_id}/transition",
            json={"target_status": RecipeStatus.APPROVED.value},
            headers=relative_headers,
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/recipes/{recipe_id}/transition",
            json={"target_status": RecipeStatus.APPROVED.value},
            headers=owner_headers,
        ).json()["status"]
        == RecipeStatus.APPROVED.value
    )
    assert (
        client.post(
            f"/api/v1/recipes/{recipe_id}/transition",
            json={"target_status": RecipeStatus.PUBLISHED.value},
            headers=owner_headers,
        ).json()["status"]
        == RecipeStatus.PUBLISHED.value
    )

    # 9. Confirm published recipe is visible in the family Cookbook for members too
    published_cookbook = client.get(
        f"/api/v1/recipes?family_id={family_id}",
        headers=relative_headers,
    ).json()
    assert published_cookbook["total"] == 1
    assert published_cookbook["items"][0]["title"] == "Dadi's Slow-Simmered Kali Dal"

    # 10. Sign out (no auth header) -> protected access is no longer available
    assert client.get("/api/v1/families").status_code == 401
    assert client.get("/api/v1/recipes").status_code == 401
    assert client.get(f"/api/v1/recipes/{recipe_id}").status_code == 401
