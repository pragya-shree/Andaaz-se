from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import create_engine_from_url, get_db, init_db
from app.main import create_app
from app.models import (
    Family,
    FamilyMembership,
    FamilyRole,
    IngredientCertainty,
    RecipeStatus,
    User,
)
from app.modules.recipes.service import RecipeService
from app.repositories.sqlalchemy_repos import (
    SQLAlchemyFamilyRepository,
    SQLAlchemyRecipeRepository,
)
from app.schemas.recipe import RecipeUpdateRequest


@pytest.fixture()
def recipe_test_env(
    tmp_path: Path,
) -> Generator[
    tuple[TestClient, sessionmaker[Session], dict[str, User], dict[str, Family]],
    None,
    None,
]:
    db_file = tmp_path / "recipes_test.db"
    test_engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(test_engine)
    testing_session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    with testing_session_local() as db:
        owner = User(name="Kamla Mehta", email="kamla@example.com", preferred_language="Hindi")
        member_a = User(name="Ananya Mehta", email="ananya@example.com", preferred_language="Hinglish")
        member_b = User(name="Kabir Mehta", email="kabir@example.com", preferred_language="English")
        outsider = User(name="Vikram Rao", email="vikram@example.com", preferred_language="English")
        db.add_all([owner, member_a, member_b, outsider])
        db.flush()

        mehta_family = Family(family_name="Mehta Parivaar Kitchen", owner_id=owner.user_id)
        rao_family = Family(family_name="Rao Kitchen", owner_id=outsider.user_id)
        db.add_all([mehta_family, rao_family])
        db.flush()

        db.add_all(
            [
                FamilyMembership(
                    family_id=mehta_family.family_id,
                    user_id=owner.user_id,
                    role=FamilyRole.OWNER,
                ),
                FamilyMembership(
                    family_id=mehta_family.family_id,
                    user_id=member_a.user_id,
                    role=FamilyRole.MEMBER,
                ),
                FamilyMembership(
                    family_id=mehta_family.family_id,
                    user_id=member_b.user_id,
                    role=FamilyRole.MEMBER,
                ),
                FamilyMembership(
                    family_id=rao_family.family_id,
                    user_id=outsider.user_id,
                    role=FamilyRole.OWNER,
                ),
            ]
        )
        db.commit()
        for obj in (owner, member_a, member_b, outsider, mehta_family, rao_family):
            db.refresh(obj)

        users = {
            "owner": owner,
            "member_a": member_a,
            "member_b": member_b,
            "outsider": outsider,
        }
        families = {"mehta": mehta_family, "rao": rao_family}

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
        yield client, testing_session_local, users, families

    test_app.dependency_overrides.clear()
    test_engine.dispose()


def _headers(user: User) -> dict[str, str]:
    return {"X-Dev-User-Id": user.user_id}


def _sample_recipe_payload(family_id: str, title: str = "Dadi's Kali Dal") -> dict[str, object]:
    return {
        "family_id": family_id,
        "title": title,
        "description": "Slow-simmered whole black urad dal.",
        "category": "Curries & Dal",
        "preparation_time": "1 hr 15 mins",
        "servings": 6,
        "original_language": "Hindi",
        "original_transcript": "Thoda sa namak aur andaaz se makkhan daalna.",
        "family_story": "Made every winter Sunday in Jaipur.",
        "ingredients": [
            {
                "name": "Salt",
                "quantity": "thoda sa",
                "original_phrase": "thoda sa namak",
                "certainty": IngredientCertainty.EXPLICIT.value,
                "display_order": 0,
            },
            {
                "name": "White Butter",
                "quantity": "andaaz se",
                "original_phrase": "andaaz se makkhan",
                "certainty": IngredientCertainty.INFERRED.value,
                "display_order": 1,
            },
        ],
        "instructions": [
            {"step_number": 1, "instruction": "Soak dal overnight."},
            {"step_number": 2, "instruction": "Simmer slowly with ginger and butter."},
        ],
    }


def test_create_get_and_preserve_vague_quantities(
    recipe_test_env: tuple[TestClient, sessionmaker[Session], dict[str, User], dict[str, Family]],
) -> None:
    client, _, users, families = recipe_test_env
    member_a = users["member_a"]
    mehta = families["mehta"]

    res = client.post(
        "/api/v1/recipes",
        json=_sample_recipe_payload(mehta.family_id),
        headers=_headers(member_a),
    )
    assert res.status_code == 201
    created = res.json()
    assert created["family_id"] == mehta.family_id
    assert created["contributor_id"] == member_a.user_id
    assert created["contributor_name"] == member_a.name
    assert created["status"] == RecipeStatus.DRAFT.value
    assert created["ingredients"][0]["quantity"] == "thoda sa"
    assert created["ingredients"][1]["quantity"] == "andaaz se"
    assert [step["step_number"] for step in created["instructions"]] == [1, 2]

    detail = client.get(f"/api/v1/recipes/{created['recipe_id']}", headers=_headers(member_a))
    assert detail.status_code == 200
    assert detail.json()["title"] == "Dadi's Kali Dal"


def test_unauthorized_family_access_and_anti_enumeration(
    recipe_test_env: tuple[TestClient, sessionmaker[Session], dict[str, User], dict[str, Family]],
) -> None:
    client, _, users, families = recipe_test_env
    member_a = users["member_a"]
    outsider = users["outsider"]
    mehta = families["mehta"]

    created = client.post(
        "/api/v1/recipes",
        json=_sample_recipe_payload(mehta.family_id),
        headers=_headers(member_a),
    ).json()
    recipe_id = created["recipe_id"]

    # Non-member cannot create in Mehta family or filter by Mehta family_id
    assert (
        client.post(
            "/api/v1/recipes",
            json=_sample_recipe_payload(mehta.family_id),
            headers=_headers(outsider),
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/recipes?family_id={mehta.family_id}",
            headers=_headers(outsider),
        ).status_code
        == 403
    )

    # Single-recipe endpoints return 404 to non-members to avoid leaking existence
    assert client.get(f"/api/v1/recipes/{recipe_id}", headers=_headers(outsider)).status_code == 404
    assert (
        client.patch(
            f"/api/v1/recipes/{recipe_id}",
            json={"title": "Hijacked"},
            headers=_headers(outsider),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/recipes/{recipe_id}/transition",
            json={"target_status": RecipeStatus.PUBLISHED.value},
            headers=_headers(outsider),
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/recipes/{recipe_id}", headers=_headers(outsider)).status_code == 404


def test_contributor_and_owner_permissions_on_drafts_and_updates(
    recipe_test_env: tuple[TestClient, sessionmaker[Session], dict[str, User], dict[str, Family]],
) -> None:
    client, _, users, families = recipe_test_env
    owner = users["owner"]
    member_a = users["member_a"]
    member_b = users["member_b"]
    mehta = families["mehta"]

    draft = client.post(
        "/api/v1/recipes",
        json=_sample_recipe_payload(mehta.family_id),
        headers=_headers(member_a),
    ).json()
    recipe_id = draft["recipe_id"]

    # Another regular member cannot read or edit member_a's unpublished DRAFT
    assert client.get(f"/api/v1/recipes/{recipe_id}", headers=_headers(member_b)).status_code == 403
    assert (
        client.patch(
            f"/api/v1/recipes/{recipe_id}",
            json={"title": "Changed by Kabir"},
            headers=_headers(member_b),
        ).status_code
        == 403
    )

    # Contributor can edit their own DRAFT and replace nested ingredients & instructions
    patch_res = client.patch(
        f"/api/v1/recipes/{recipe_id}",
        json={
            "title": "Dadi's Slow-Simmered Kali Dal",
            "servings": 8,
            "ingredients": [
                {
                    "name": "Whole Urad Dal",
                    "quantity": "1 katori",
                    "original_phrase": "ek katori kaali dal",
                    "certainty": IngredientCertainty.EXPLICIT.value,
                    "display_order": 0,
                }
            ],
            "instructions": [
                {"step_number": 1, "instruction": "Wash and soak overnight."},
                {"step_number": 2, "instruction": "Simmer slowly."},
                {"step_number": 3, "instruction": "Finish with makkhan andaaz se."},
            ],
        },
        headers=_headers(member_a),
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["title"] == "Dadi's Slow-Simmered Kali Dal"
    assert updated["servings"] == 8
    assert len(updated["ingredients"]) == 1
    assert [s["step_number"] for s in updated["instructions"]] == [1, 2, 3]

    # Owner can view and edit member's draft within their family
    assert client.get(f"/api/v1/recipes/{recipe_id}", headers=_headers(owner)).status_code == 200
    owner_patch = client.patch(
        f"/api/v1/recipes/{recipe_id}",
        json={"description": "Edited by Dadi."},
        headers=_headers(owner),
    )
    assert owner_patch.status_code == 200
    assert owner_patch.json()["description"] == "Edited by Dadi."


def test_immutable_family_contributor_and_status_on_patch(
    recipe_test_env: tuple[TestClient, sessionmaker[Session], dict[str, User], dict[str, Family]],
) -> None:
    client, _, users, families = recipe_test_env
    member_a = users["member_a"]
    mehta = families["mehta"]
    rao = families["rao"]

    recipe = client.post(
        "/api/v1/recipes",
        json=_sample_recipe_payload(mehta.family_id),
        headers=_headers(member_a),
    ).json()
    recipe_id = recipe["recipe_id"]

    # Attempting to alter family_id, contributor_id, or status via PATCH is rejected
    for forbidden_patch in (
        {"family_id": rao.family_id},
        {"contributor_id": users["owner"].user_id},
        {"status": RecipeStatus.PUBLISHED.value},
    ):
        res = client.patch(
            f"/api/v1/recipes/{recipe_id}",
            json=forbidden_patch,
            headers=_headers(member_a),
        )
        assert res.status_code == 422

    # Duplicate ingredient order or non-sequential steps rejected
    assert (
        client.patch(
            f"/api/v1/recipes/{recipe_id}",
            json={
                "ingredients": [
                    {
                        "name": "A",
                        "quantity": "1",
                        "original_phrase": "1",
                        "display_order": 0,
                    },
                    {
                        "name": "B",
                        "quantity": "2",
                        "original_phrase": "2",
                        "display_order": 0,
                    },
                ]
            },
            headers=_headers(member_a),
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/recipes/{recipe_id}",
            json={
                "instructions": [
                    {"step_number": 1, "instruction": "First"},
                    {"step_number": 3, "instruction": "Skipped step 2"},
                ]
            },
            headers=_headers(member_a),
        ).status_code
        == 422
    )


def test_workflow_transitions_and_approval_permissions(
    recipe_test_env: tuple[TestClient, sessionmaker[Session], dict[str, User], dict[str, Family]],
) -> None:
    client, _, users, families = recipe_test_env
    owner = users["owner"]
    member_a = users["member_a"]
    member_b = users["member_b"]
    mehta = families["mehta"]

    recipe = client.post(
        "/api/v1/recipes",
        json=_sample_recipe_payload(mehta.family_id),
        headers=_headers(member_a),
    ).json()
    recipe_id = recipe["recipe_id"]

    # Non-owner contributor cannot approve or publish
    assert (
        client.post(
            f"/api/v1/recipes/{recipe_id}/transition",
            json={"target_status": RecipeStatus.APPROVED.value},
            headers=_headers(member_a),
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/recipes/{recipe_id}/transition",
            json={"target_status": RecipeStatus.PUBLISHED.value},
            headers=_headers(member_a),
        ).status_code
        == 403
    )

    # Invalid transition: DRAFT -> FAILED is not permitted in ALLOWED_RECIPE_STATUS_TRANSITIONS
    invalid_res = client.post(
        f"/api/v1/recipes/{recipe_id}/transition",
        json={"target_status": RecipeStatus.FAILED.value},
        headers=_headers(owner),
    )
    assert invalid_res.status_code == 409

    # Valid workflow: DRAFT -> APPROVED -> PUBLISHED by owner
    approved = client.post(
        f"/api/v1/recipes/{recipe_id}/transition",
        json={"target_status": RecipeStatus.APPROVED.value},
        headers=_headers(owner),
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == RecipeStatus.APPROVED.value

    # Invalid transition: APPROVED -> PROCESSING is not permitted
    assert (
        client.post(
            f"/api/v1/recipes/{recipe_id}/transition",
            json={"target_status": RecipeStatus.PROCESSING.value},
            headers=_headers(owner),
        ).status_code
        == 409
    )

    published = client.post(
        f"/api/v1/recipes/{recipe_id}/transition",
        json={"target_status": RecipeStatus.PUBLISHED.value},
        headers=_headers(owner),
    )
    assert published.status_code == 200
    assert published.json()["status"] == RecipeStatus.PUBLISHED.value

    # Now other family member (member_b) can view the published recipe
    assert client.get(f"/api/v1/recipes/{recipe_id}", headers=_headers(member_b)).status_code == 200

    # Contributor (non-owner) cannot edit a PUBLISHED recipe
    assert (
        client.patch(
            f"/api/v1/recipes/{recipe_id}",
            json={"title": "Post-publish edit"},
            headers=_headers(member_a),
        ).status_code
        == 403
    )


def test_listing_filtering_search_pagination_and_draft_privacy(
    recipe_test_env: tuple[TestClient, sessionmaker[Session], dict[str, User], dict[str, Family]],
) -> None:
    client, _, users, families = recipe_test_env
    owner = users["owner"]
    member_a = users["member_a"]
    member_b = users["member_b"]
    mehta = families["mehta"]

    r1 = client.post(
        "/api/v1/recipes",
        json={**_sample_recipe_payload(mehta.family_id, "Kali Dal"), "category": "Curries & Dal"},
        headers=_headers(member_a),
    ).json()
    r2 = client.post(
        "/api/v1/recipes",
        json={**_sample_recipe_payload(mehta.family_id, "Masala Chai"), "category": "Beverages"},
        headers=_headers(member_a),
    ).json()
    r3 = client.post(
        "/api/v1/recipes",
        json={**_sample_recipe_payload(mehta.family_id, "Aloo Paratha"), "category": "Breads & Rice"},
        headers=_headers(member_b),
    ).json()

    # Publish r1 and r3; keep r2 as member_a's private DRAFT
    for rid in (r1["recipe_id"], r3["recipe_id"]):
        assert (
            client.post(
                f"/api/v1/recipes/{rid}/transition",
                json={"target_status": RecipeStatus.PUBLISHED.value},
                headers=_headers(owner),
            ).status_code
            == 200
        )

    # member_b sees r1 (published), r3 (published, own), NOT r2 (member_a's draft)
    member_b_list = client.get("/api/v1/recipes", headers=_headers(member_b)).json()
    assert member_b_list["total"] == 2
    assert {item["title"] for item in member_b_list["items"]} == {"Kali Dal", "Aloo Paratha"}

    # member_b filtering status=DRAFT returns 0 (does not leak member_a's draft)
    member_b_drafts = client.get(
        f"/api/v1/recipes?status={RecipeStatus.DRAFT.value}",
        headers=_headers(member_b),
    ).json()
    assert member_b_drafts["total"] == 0

    # owner sees all 3 recipes
    owner_list = client.get(
        f"/api/v1/recipes?family_id={mehta.family_id}",
        headers=_headers(owner),
    ).json()
    assert owner_list["total"] == 3

    # Category filter
    bev_list = client.get(
        "/api/v1/recipes?category=Beverages",
        headers=_headers(owner),
    ).json()
    assert bev_list["total"] == 1
    assert bev_list["items"][0]["title"] == "Masala Chai"

    # Search by title
    search_list = client.get("/api/v1/recipes?search=paratha", headers=_headers(owner)).json()
    assert search_list["total"] == 1
    assert search_list["items"][0]["title"] == "Aloo Paratha"

    # Pagination
    page_1 = client.get("/api/v1/recipes?limit=2&offset=0", headers=_headers(owner)).json()
    page_2 = client.get("/api/v1/recipes?limit=2&offset=2", headers=_headers(owner)).json()
    assert page_1["total"] == 3
    assert len(page_1["items"]) == 2
    assert len(page_2["items"]) == 1
    seen_ids = {item["recipe_id"] for item in page_1["items"]} | {
        item["recipe_id"] for item in page_2["items"]
    }
    assert len(seen_ids) == 3


def test_deletion_permissions(
    recipe_test_env: tuple[TestClient, sessionmaker[Session], dict[str, User], dict[str, Family]],
) -> None:
    client, _, users, families = recipe_test_env
    owner = users["owner"]
    member_a = users["member_a"]
    member_b = users["member_b"]
    mehta = families["mehta"]

    own_draft = client.post(
        "/api/v1/recipes",
        json=_sample_recipe_payload(mehta.family_id, "Draft To Delete"),
        headers=_headers(member_a),
    ).json()

    # Other member cannot delete member_a's draft
    assert (
        client.delete(
            f"/api/v1/recipes/{own_draft['recipe_id']}",
            headers=_headers(member_b),
        ).status_code
        == 403
    )

    # Contributor can delete their own draft
    assert (
        client.delete(
            f"/api/v1/recipes/{own_draft['recipe_id']}",
            headers=_headers(member_a),
        ).status_code
        == 204
    )
    assert (
        client.get(
            f"/api/v1/recipes/{own_draft['recipe_id']}",
            headers=_headers(owner),
        ).status_code
        == 404
    )

    # Published recipe cannot be deleted by contributor, only by owner
    published = client.post(
        "/api/v1/recipes",
        json=_sample_recipe_payload(mehta.family_id, "Published Dish"),
        headers=_headers(member_a),
    ).json()
    client.post(
        f"/api/v1/recipes/{published['recipe_id']}/transition",
        json={"target_status": RecipeStatus.PUBLISHED.value},
        headers=_headers(owner),
    )

    assert (
        client.delete(
            f"/api/v1/recipes/{published['recipe_id']}",
            headers=_headers(member_a),
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/v1/recipes/{published['recipe_id']}",
            headers=_headers(owner),
        ).status_code
        == 204
    )


def test_database_rollback_on_failed_nested_update(
    recipe_test_env: tuple[TestClient, sessionmaker[Session], dict[str, User], dict[str, Family]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, session_factory, users, families = recipe_test_env
    member_a = users["member_a"]
    mehta = families["mehta"]

    created = client.post(
        "/api/v1/recipes",
        json=_sample_recipe_payload(mehta.family_id, "Rollback Dish"),
        headers=_headers(member_a),
    ).json()
    recipe_id = created["recipe_id"]

    with session_factory() as db:
        service = RecipeService(
            families=SQLAlchemyFamilyRepository(db),
            recipes=SQLAlchemyRecipeRepository(db),
            db=db,
        )

        def fail_commit() -> None:
            raise RuntimeError("simulated DB commit failure")

        monkeypatch.setattr(db, "commit", fail_commit)

        with pytest.raises(RuntimeError, match="simulated DB commit failure"):
            service.update_recipe(
                recipe_id,
                member_a,
                RecipeUpdateRequest(
                    title="Should Not Persist",
                    ingredients=[
                        {
                            "name": "Replaced Ingredient",
                            "quantity": "99",
                            "original_phrase": "99",
                            "certainty": IngredientCertainty.EXPLICIT,
                            "display_order": 0,
                        }
                    ],
                ),
            )

    # Verify original recipe and nested ingredients were completely preserved
    after = client.get(f"/api/v1/recipes/{recipe_id}", headers=_headers(member_a)).json()
    assert after["title"] == "Rollback Dish"
    assert [ing["name"] for ing in after["ingredients"]] == ["Salt", "White Butter"]
    assert [step["step_number"] for step in after["instructions"]] == [1, 2]


def test_draft_and_recorded_recipe_persist_without_aws_and_appear_in_cookbook(
    recipe_test_env: tuple[TestClient, sessionmaker[Session], dict[str, User], dict[str, Family]],
) -> None:
    client, _, users, families = recipe_test_env
    owner = users["owner"]
    member_a = users["member_a"]
    member_b = users["member_b"]
    mehta = families["mehta"]

    # Confirm S3/Transcribe/Bedrock are not required to create or update recipe drafts
    health = client.get("/api/v1/health").json()
    assert health["aws_mode"] == "local-foundation"

    create_res = client.post(
        "/api/v1/recipes",
        json={
            "family_id": mehta.family_id,
            "title": "Dadi's Besan Ladoo",
            "description": "Recorded locally without AWS S3/Bedrock.",
            "category": "   ",
            "original_language": "Hinglish",
            "original_transcript": "Ek katori besan aur andaaz se ghee bhunno.",
            "ingredients": [
                {
                    "name": "Besan",
                    "quantity": "1 katori",
                    "original_phrase": "ek katori besan",
                    "certainty": "EXPLICIT",
                    "display_order": 0,
                },
                {
                    "name": "Ghee",
                    "quantity": "andaaz se",
                    "original_phrase": "andaaz se ghee",
                    "certainty": "INFERRED",
                    "display_order": 1,
                },
                {
                    "name": "Cardamom",
                    "quantity": "thoda sa",
                    "original_phrase": "thoda sa",
                    "certainty": "UNKNOWN",
                    "display_order": 2,
                },
            ],
            "instructions": [
                {"step_number": 1, "instruction": "Roast besan slowly in ghee."},
            ],
        },
        headers=_headers(member_a),
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["status"] == "DRAFT"
    assert created["family_id"] == mehta.family_id
    assert created["contributor_id"] == member_a.user_id
    assert created["category"] is None
    assert [i["certainty"] for i in created["ingredients"]] == [
        "EXPLICIT",
        "INFERRED",
        "UNKNOWN",
    ]

    # Updating the draft preserves DRAFT status, family ownership, and contributor attribution
    patch_res = client.patch(
        f"/api/v1/recipes/{created['recipe_id']}",
        json={
            "title": "Dadi's Festive Besan Ladoo",
            "category": "Sweets & Desserts",
        },
        headers=_headers(member_a),
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["status"] == "DRAFT"
    assert updated["title"] == "Dadi's Festive Besan Ladoo"
    assert updated["category"] == "Sweets & Desserts"
    assert updated["contributor_id"] == member_a.user_id

    # Saved DRAFT appears in contributor's and family owner's cookbook, hidden from other members
    member_a_list = client.get(
        f"/api/v1/recipes?family_id={mehta.family_id}",
        headers=_headers(member_a),
    ).json()
    assert [item["recipe_id"] for item in member_a_list["items"]] == [created["recipe_id"]]

    owner_list = client.get(
        f"/api/v1/recipes?family_id={mehta.family_id}",
        headers=_headers(owner),
    ).json()
    assert [item["recipe_id"] for item in owner_list["items"]] == [created["recipe_id"]]

    member_b_list = client.get(
        f"/api/v1/recipes?family_id={mehta.family_id}",
        headers=_headers(member_b),
    ).json()
    assert member_b_list["items"] == []
