from collections.abc import Generator
import json
from pathlib import Path
from unittest.mock import MagicMock

from botocore.exceptions import BotoCoreError, ClientError
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import create_engine_from_url, get_db, init_db
from app.core.exceptions import InvalidOperationError, ServiceUnavailableError
from app.main import create_app
from app.models import (
    Family,
    FamilyMembership,
    FamilyRole,
    Ingredient,
    IngredientCertainty,
    Recipe,
    RecipeInstruction,
    RecipeStatus,
    User,
)
from app.modules.assistant.router import get_assistant_responder
from app.schemas.assistant import AskDadiHistoryMessage, AskDadiModelPayload
from app.services.bedrock_service import BedrockAssistantResult, Boto3AskDadiResponder


class FakeAssistantResponder:
    """In-memory test double for AssistantResponder."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.outcomes: list[BedrockAssistantResult | Exception] = []

    def answer_question(
        self,
        *,
        question: str,
        recipe_context: str,
        conversation_history: list[AskDadiHistoryMessage],
    ) -> BedrockAssistantResult:
        self.calls.append(
            {
                "question": question,
                "recipe_context": recipe_context,
                "conversation_history": conversation_history,
            }
        )
        if not self.outcomes:
            raise AssertionError("No fake assistant outcome queued")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture()
def assistant_env(
    tmp_path: Path,
) -> Generator[
    tuple[
        TestClient,
        FakeAssistantResponder,
        dict[str, User],
        dict[str, Family],
        dict[str, Recipe],
    ],
    None,
    None,
]:
    db_file = tmp_path / "assistant_test.db"
    test_engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(test_engine)
    session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    with session_local() as db:
        owner = User(name="Kamla Mehta", email="kamla@example.com")
        member = User(name="Ananya Mehta", email="ananya@example.com")
        outsider = User(name="Vikram Rao", email="vikram@example.com")
        empty_user = User(name="Neha Joshi", email="neha@example.com")
        db.add_all([owner, member, outsider, empty_user])
        db.flush()

        mehta = Family(family_name="Mehta Parivaar Kitchen", owner_id=owner.user_id)
        rao = Family(family_name="Rao Kitchen", owner_id=outsider.user_id)
        db.add_all([mehta, rao])
        db.flush()

        db.add_all(
            [
                FamilyMembership(
                    family_id=mehta.family_id,
                    user_id=owner.user_id,
                    role=FamilyRole.OWNER,
                ),
                FamilyMembership(
                    family_id=mehta.family_id,
                    user_id=member.user_id,
                    role=FamilyRole.MEMBER,
                ),
                FamilyMembership(
                    family_id=rao.family_id,
                    user_id=outsider.user_id,
                    role=FamilyRole.OWNER,
                ),
            ]
        )

        published_dal = Recipe(
            family_id=mehta.family_id,
            contributor_id=owner.user_id,
            title="Dadi's Kali Dal",
            description="Slow-simmered black urad dal.",
            category="Curries & Dal",
            preparation_time="1 hr 15 mins",
            servings=6,
            original_language="Hindi",
            family_story="Sunday family supper in Jaipur.",
            original_transcript="Dheemi aanch par urad dal mein andaaz se namak aur thoda sa makkhan.",
            status=RecipeStatus.PUBLISHED,
            ingredients=[
                Ingredient(
                    name="Black Urad Dal",
                    quantity="1 cup",
                    original_phrase="ek katori urad dal",
                    certainty=IngredientCertainty.EXPLICIT,
                    display_order=0,
                ),
                Ingredient(
                    name="Salt",
                    quantity="andaaz se",
                    original_phrase="andaaz se namak",
                    certainty=IngredientCertainty.INFERRED,
                    display_order=1,
                ),
            ],
            instructions=[
                RecipeInstruction(
                    step_number=1,
                    instruction="Simmer urad dal on low flame with salt andaaz se.",
                )
            ],
        )

        approved_ladoo = Recipe(
            family_id=mehta.family_id,
            contributor_id=member.user_id,
            title="Festival Besan Ladoo",
            description="Fragrant roasted gram flour ladoos.",
            category="Sweets & Desserts",
            preparation_time="40 mins",
            servings=12,
            original_language="Hinglish",
            status=RecipeStatus.APPROVED,
            ingredients=[
                Ingredient(
                    name="Besan",
                    quantity="2 cups",
                    original_phrase="do cup besan",
                    certainty=IngredientCertainty.EXPLICIT,
                    display_order=0,
                )
            ],
            instructions=[
                RecipeInstruction(
                    step_number=1,
                    instruction="Roast besan in ghee slowly until aromatic.",
                )
            ],
        )

        secret_draft = Recipe(
            family_id=mehta.family_id,
            contributor_id=owner.user_id,
            title="Secret Mango Pickle Draft",
            description="Unpublished summer achaar experiment.",
            category="Pickles & Chutneys",
            original_language="Hindi",
            status=RecipeStatus.DRAFT,
            ingredients=[
                Ingredient(
                    name="Raw Mango",
                    quantity="thoda sa",
                    original_phrase="kacha aam",
                    certainty=IngredientCertainty.EXPLICIT,
                    display_order=0,
                )
            ],
            instructions=[
                RecipeInstruction(
                    step_number=1,
                    instruction="Keep mango jar in sunlight for four days.",
                )
            ],
        )

        outsider_recipe = Recipe(
            family_id=rao.family_id,
            contributor_id=outsider.user_id,
            title="Rao Secret Sambar",
            description="From another private family space.",
            category="Curries & Dal",
            original_language="English",
            status=RecipeStatus.PUBLISHED,
            ingredients=[
                Ingredient(
                    name="Toor Dal",
                    quantity="1 cup",
                    original_phrase="1 cup dal",
                    certainty=IngredientCertainty.EXPLICIT,
                    display_order=0,
                )
            ],
            instructions=[
                RecipeInstruction(
                    step_number=1,
                    instruction="Boil toor dal with tamarind.",
                )
            ],
        )

        db.add_all([published_dal, approved_ladoo, secret_draft, outsider_recipe])
        db.commit()

    fake_responder = FakeAssistantResponder()
    app = create_app()
    test_settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        aws_region="us-east-1",
        bedrock_enabled=True,
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
    )

    def override_get_db() -> Generator[Session, None, None]:
        with session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_assistant_responder] = lambda: fake_responder

    with TestClient(app) as client:
        yield (
            client,
            fake_responder,
            {
                "owner": owner,
                "member": member,
                "outsider": outsider,
                "empty_user": empty_user,
            },
            {"mehta": mehta, "rao": rao},
            {
                "dal": published_dal,
                "ladoo": approved_ladoo,
                "draft": secret_draft,
                "outsider": outsider_recipe,
            },
        )


def test_ask_dadi_requires_authentication(assistant_env) -> None:
    client, _, _, _, _ = assistant_env
    resp = client.post("/api/v1/assistant/ask", json={"question": "How do we make Kali Dal?"})
    assert resp.status_code == 401


def test_ask_dadi_missing_bedrock_config_returns_503(tmp_path: Path) -> None:
    db_file = tmp_path / "unconfigured_assistant.db"
    engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(engine)
    session_local = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)

    with session_local() as db:
        user = User(name="Owner", email="owner@example.com")
        db.add(user)
        db.commit()

    app = create_app()
    unconfigured = Settings(
        app_env="development",
        enable_dev_auth=True,
        bedrock_enabled=True,
        bedrock_model_id=None,
    )
    app.dependency_overrides[get_db] = lambda: session_local()
    app.dependency_overrides[get_settings] = lambda: unconfigured

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/assistant/ask",
            headers={"X-Dev-User-Id": user.user_id},
            json={"question": "How does Dadi make Dal?"},
        )
        assert resp.status_code == 503


def test_ask_dadi_retrieves_only_approved_and_published_family_recipes_never_drafts_or_other_families(
    assistant_env,
) -> None:
    client, fake_responder, users, _, recipes = assistant_env
    member_headers = {"X-Dev-User-Id": users["member"].user_id}

    # Member asks about Kali Dal -> matches PUBLISHED recipe, never sees Rao family or DRAFT pickle
    fake_responder.outcomes.append(
        BedrockAssistantResult(
            model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
            payload=AskDadiModelPayload.model_validate(
                {
                    "answer": "For Dadi's Kali Dal, simmer black urad dal slowly and season salt andaaz se.",
                    "grounded": True,
                    "referenced_recipe_ids": [
                        recipes["dal"].recipe_id,
                        # Ensure any hallucinated/outsider ID returned by a model is stripped server-side
                        recipes["outsider"].recipe_id,
                        recipes["draft"].recipe_id,
                    ],
                    "source_excerpts": [
                        {
                            "recipe_id": recipes["dal"].recipe_id,
                            "recipe_title": "Ignored Client Title",
                            "excerpt": "Simmer urad dal on low flame with salt andaaz se.",
                        }
                    ],
                }
            ),
        )
    )

    resp = client.post(
        "/api/v1/assistant/ask",
        headers=member_headers,
        json={"question": "How does Dadi make Kali Dal?"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["grounded"] is True
    assert body["fallback_used"] is False
    assert "andaaz se" in body["answer"]
    assert [r["recipe_id"] for r in body["referenced_recipes"]] == [recipes["dal"].recipe_id]
    assert body["source_excerpts"][0]["recipe_title"] == "Dadi's Kali Dal"

    # Prompt context sent to Bedrock must never include DRAFT or Rao family content
    sent_context = str(fake_responder.calls[0]["recipe_context"])
    assert "Secret Mango Pickle Draft" not in sent_context
    assert "Rao Secret Sambar" not in sent_context

    # Question specifically targeting DRAFT pickle recipe gets no-match fallback without invoking Bedrock
    draft_query = client.post(
        "/api/v1/assistant/ask",
        headers={"X-Dev-User-Id": users["owner"].user_id},
        json={"question": "How long do I leave the Mango Pickle Draft in sunlight?"},
    )
    assert draft_query.status_code == 200
    draft_body = draft_query.json()
    assert draft_body["grounded"] is False
    assert draft_body["fallback_used"] is True
    assert draft_body["referenced_recipes"] == []
    assert len(fake_responder.calls) == 1

    # Question targeting another family's recipe also triggers honest fallback without calling Bedrock
    cross_family = client.post(
        "/api/v1/assistant/ask",
        headers=member_headers,
        json={"question": "How is Rao Secret Sambar made?"},
    )
    assert cross_family.status_code == 200
    assert cross_family.json()["grounded"] is False
    assert cross_family.json()["fallback_used"] is True
    assert len(fake_responder.calls) == 1


def test_ask_dadi_supports_approved_recipes_and_follow_up_history(assistant_env) -> None:
    client, fake_responder, users, _, recipes = assistant_env
    member_headers = {"X-Dev-User-Id": users["member"].user_id}

    fake_responder.outcomes.append(
        BedrockAssistantResult(
            model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
            payload=AskDadiModelPayload.model_validate(
                {
                    "answer": "You can roast besan slowly in ghee for Festival Besan Ladoo.",
                    "grounded": True,
                    "referenced_recipe_ids": [recipes["ladoo"].recipe_id],
                    "source_excerpts": [],
                }
            ),
        )
    )

    resp = client.post(
        "/api/v1/assistant/ask",
        headers=member_headers,
        json={
            "question": "How should I roast it?",
            "conversation_history": [
                {"role": "user", "content": "What can I cook with besan?"},
                {"role": "assistant", "content": "Festival Besan Ladoo is in your family cookbook."},
            ],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["grounded"] is True
    assert body["referenced_recipes"][0]["recipe_id"] == recipes["ladoo"].recipe_id
    assert body["referenced_recipes"][0]["status"] == "APPROVED"


def test_ask_dadi_empty_cookbook_and_no_match_fallback(assistant_env) -> None:
    client, fake_responder, users, _, _ = assistant_env

    # Empty user with no approved/published recipes receives honest empty fallback
    empty_resp = client.post(
        "/api/v1/assistant/ask",
        headers={"X-Dev-User-Id": users["empty_user"].user_id},
        json={"question": "How do I make Dal?"},
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json()["grounded"] is False
    assert empty_resp.json()["fallback_used"] is True
    assert empty_resp.json()["referenced_recipes"] == []

    # Unrelated topic (croissants) falls back cleanly without hitting Bedrock
    unrelated = client.post(
        "/api/v1/assistant/ask",
        headers={"X-Dev-User-Id": users["owner"].user_id},
        json={"question": "What temperature should I bake croissants at?"},
    )
    assert unrelated.status_code == 200
    assert unrelated.json()["grounded"] is False
    assert unrelated.json()["fallback_used"] is True
    assert len(fake_responder.calls) == 0


def test_ask_dadi_validates_request_and_history_bounds(assistant_env) -> None:
    client, _, users, _, _ = assistant_env
    headers = {"X-Dev-User-Id": users["owner"].user_id}

    blank_question = client.post(
        "/api/v1/assistant/ask",
        headers=headers,
        json={"question": "   "},
    )
    assert blank_question.status_code == 422

    too_much_history = client.post(
        "/api/v1/assistant/ask",
        headers=headers,
        json={
            "question": "What about Kali Dal?",
            "conversation_history": [
                {"role": "user", "content": f"Turn {i}"} for i in range(11)
            ],
        },
    )
    assert too_much_history.status_code == 422

    forbidden_family_override = client.post(
        "/api/v1/assistant/ask",
        headers=headers,
        json={
            "question": "Kali Dal?",
            "family_id": "fam-hijack",
        },
    )
    assert forbidden_family_override.status_code == 422


def test_boto3_ask_dadi_responder_unit() -> None:
    settings = Settings(
        aws_region="us-east-1",
        bedrock_enabled=True,
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
    )
    mock_client = MagicMock()
    responder = Boto3AskDadiResponder(settings, bedrock_client=mock_client)

    mock_client.converse.return_value = {
        "output": {
            "message": {
                "content": [
                    {
                        "text": json.dumps(
                            {
                                "answer": "Cook dal gently with andaaz se salt.",
                                "grounded": True,
                                "referenced_recipe_ids": ["rec-1"],
                                "source_excerpts": [
                                    {
                                        "recipe_id": "rec-1",
                                        "recipe_title": "Kali Dal",
                                        "excerpt": "andaaz se namak",
                                    }
                                ],
                            }
                        )
                    }
                ]
            }
        }
    }

    res = responder.answer_question(
        question="How much salt?",
        recipe_context="Recipe ID: rec-1\nTitle: Kali Dal",
        conversation_history=[
            AskDadiHistoryMessage(role="user", content="Tell me about Kali Dal")
        ],
    )
    assert res.payload.grounded is True
    assert "andaaz se" in res.payload.answer

    # Malformed response raises InvalidOperationError instead of returning fake text
    mock_client.converse.return_value = {
        "output": {"message": {"content": [{"text": "Not JSON text"}]}}
    }
    with pytest.raises(InvalidOperationError):
        responder.answer_question(
            question="Salt?", recipe_context="ctx", conversation_history=[]
        )

    # ThrottlingException maps cleanly to ServiceUnavailableError (503)
    mock_client.converse.side_effect = ClientError(
        {"Error": {"Code": "ThrottlingException", "Message": "Slow down"}},
        "Converse",
    )
    with pytest.raises(ServiceUnavailableError):
        responder.answer_question(
            question="Salt?", recipe_context="ctx", conversation_history=[]
        )

    # BotoCoreError timeout maps to ServiceUnavailableError (503)
    mock_client.converse.side_effect = BotoCoreError()
    with pytest.raises(ServiceUnavailableError):
        responder.answer_question(
            question="Salt?", recipe_context="ctx", conversation_history=[]
        )
