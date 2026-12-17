from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.models import (
    FamilyRole,
    IngredientCertainty,
    InvitationStatus,
    RecipeStatus,
    validate_recipe_status_transition,
)
from app.schemas import (
    FamilyMembershipCreate,
    IngredientCreate,
    InvitationResponse,
    RecipeCreate,
    RecipeResponse,
    RecipeStatusTransition,
)


def test_invalid_enum_values_rejected() -> None:
    with pytest.raises(ValidationError):
        FamilyMembershipCreate(
            family_id="fam-1",
            user_id="user-1",
            role="ADMIN",  # type: ignore[arg-type]
        )

    with pytest.raises(ValidationError):
        IngredientCreate(
            name="Salt",
            quantity="thoda sa",
            original_phrase="thoda sa namak",
            certainty="GUESSED",  # type: ignore[arg-type]
        )

    with pytest.raises(ValidationError):
        RecipeCreate(
            family_id="fam-1",
            contributor_id="user-1",
            title="Test Recipe",
            status="ARCHIVED",  # type: ignore[arg-type]
        )


def test_recipe_create_and_nested_response_validation() -> None:
    payload = RecipeCreate(
        family_id="fam-1",
        contributor_id="user-1",
        title="Besan Ladoo",
        servings=12,
        original_language="Hinglish",
        ingredients=[
            {
                "name": "Coarse Besan",
                "quantity": "2 cups",
                "original_phrase": "mota besan do cup",
                "certainty": "EXPLICIT",
                "display_order": 0,
            },
            {
                "name": "Bura Sugar",
                "quantity": "andaaz se",
                "original_phrase": "bura cheeni andaaz se",
                "certainty": "UNKNOWN",
                "display_order": 1,
            },
        ],
        instructions=[
            {"step_number": 1, "instruction": "Roast besan slowly in ghee."},
            {"step_number": 2, "instruction": "Cool and mix bura sugar andaaz se."},
        ],
    )

    assert payload.ingredients[1].quantity == "andaaz se"
    assert payload.ingredients[1].certainty == IngredientCertainty.UNKNOWN
    assert len(payload.instructions) == 2

    now = datetime.now(timezone.utc)
    response = RecipeResponse(
        recipe_id="rec-1",
        family_id=payload.family_id,
        contributor_id=payload.contributor_id,
        title=payload.title,
        original_language=payload.original_language,
        status=payload.status,
        created_at=now,
        updated_at=now,
        ingredients=[
            {
                "ingredient_id": "ing-1",
                "recipe_id": "rec-1",
                **payload.ingredients[0].model_dump(),
            }
        ],
        instructions=[
            {
                "instruction_id": "step-1",
                "recipe_id": "rec-1",
                **payload.instructions[0].model_dump(),
            }
        ],
    )
    assert response.recipe_id == "rec-1"
    assert response.ingredients[0].certainty == IngredientCertainty.EXPLICIT


def test_duplicate_instruction_step_numbers_rejected_by_schema() -> None:
    with pytest.raises(ValidationError):
        RecipeCreate(
            family_id="fam-1",
            contributor_id="user-1",
            title="Poha",
            instructions=[
                {"step_number": 1, "instruction": "Rinse poha."},
                {"step_number": 1, "instruction": "Temper mustard seeds."},
            ],
        )


def test_recipe_status_transitions() -> None:
    valid = RecipeStatusTransition(
        current_status=RecipeStatus.UPLOADING,
        target_status=RecipeStatus.PROCESSING,
    )
    assert valid.target_status == RecipeStatus.PROCESSING

    validate_recipe_status_transition(RecipeStatus.DRAFT, RecipeStatus.APPROVED)
    validate_recipe_status_transition(RecipeStatus.APPROVED, RecipeStatus.PUBLISHED)

    with pytest.raises(ValidationError):
        RecipeStatusTransition(
            current_status=RecipeStatus.UPLOADING,
            target_status=RecipeStatus.PUBLISHED,
        )

    with pytest.raises(ValueError):
        validate_recipe_status_transition(RecipeStatus.PROCESSING, RecipeStatus.APPROVED)


def test_invitation_response_omits_secret_hashes() -> None:
    now = datetime.now(timezone.utc)
    inv = InvitationResponse.model_validate(
        {
            "invitation_id": "inv-1",
            "family_id": "fam-1",
            "expires_at": now + timedelta(days=7),
            "max_uses": 1,
            "uses_count": 0,
            "status": InvitationStatus.PENDING,
            "created_by": "user-1",
            "created_at": now,
            "code_hash": "should-not-appear",
            "token_hash": "should-not-appear",
        }
    )
    dumped = inv.model_dump()
    assert "code_hash" not in dumped
    assert "token_hash" not in dumped
    assert inv.status == InvitationStatus.PENDING
    assert FamilyRole.OWNER.value == "OWNER"
