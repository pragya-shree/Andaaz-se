"""Comprehensive tests for AWS Strands Agents integration in Ask Dadi (zero live API quota)."""

from collections.abc import AsyncGenerator, Generator
import json
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from google.genai import errors as genai_errors
from google.genai import types as genai_types
import httpx
import pytest
from sqlalchemy.orm import Session, sessionmaker
from strands.models.gemini import GeminiModel
from strands.models.model import Model
from strands.types.exceptions import (
    ContextWindowOverflowException,
    ModelNetworkException,
    ModelThrottledException,
)

from app.core.config import Settings, get_settings, validate_production_settings
from app.core.database import create_engine_from_url, get_db, init_db
from app.core.exceptions import (
    GatewayTimeoutError,
    InvalidOperationError,
    QuotaExceededError,
    ServiceUnavailableError,
)
from app.core.rate_limit import clear_rate_limits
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
from app.modules.assistant.router import get_assistant_responder, get_strands_runner
from app.modules.assistant.tools import RecipeAccessContext, build_family_recipe_tools
from app.repositories.sqlalchemy_repos import (
    SQLAlchemyFamilyRepository,
    SQLAlchemyRecipeRepository,
)
from app.schemas.assistant import AskDadiHistoryMessage, AskDadiModelPayload
from app.services.bedrock_service import BedrockAssistantResult
from app.services.strands_service import (
    STRANDS_PROVIDER_ID,
    AskDadiStrandsService,
    StrandsAssistantResult,
    _map_strands_error,
    build_gemini_model,
)


class ScriptedStrandsModel(Model):
    """Deterministic Strands Model double that drives the real Agent event loop & tool execution."""

    def __init__(self, turns: list[list[dict[str, Any]]]) -> None:
        self._turns = list(turns)
        self.received_messages: list[Any] = []
        self.received_tool_specs: list[dict[str, Any]] = []
        self.received_system_prompt: str | None = None
        self._config: dict[str, Any] = {"model_id": "gemini-3.8-flash"}

    def update_config(self, **model_config: Any) -> None:
        self._config.update(model_config)

    def get_config(self) -> dict[str, Any]:
        return dict(self._config)

    async def stream(
        self,
        messages: Any,
        tool_specs: list[dict[str, Any]] | None = None,
        system_prompt: str | None = None,
        *,
        tool_choice: Any = None,
        **kwargs: Any,
    ) -> AsyncGenerator[dict[str, Any], None]:
        self.received_messages.append(list(messages))
        if tool_specs is not None:
            self.received_tool_specs = list(tool_specs)
        self.received_system_prompt = system_prompt

        if not self._turns:
            raise AssertionError("No scripted Strands model turns remaining.")
        events = self._turns.pop(0)
        for event in events:
            yield event

    async def structured_output(
        self,
        output_model: Any,
        prompt: Any,
        system_prompt: str | None = None,
        **kwargs: Any,
    ) -> AsyncGenerator[dict[str, Any], None]:
        raise AssertionError("Unexpected fallback structured_output call.")


def _tool_use_turn(tool_use_id: str, name: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockStart": {"start": {"toolUse": {"toolUseId": tool_use_id, "name": name}}}},
        {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(payload)}}}},
        {"contentBlockStop": {}},
        {"messageStop": {"stopReason": "tool_use"}},
        {"metadata": {"usage": {"inputTokens": 25, "outputTokens": 12, "totalTokens": 37}, "metrics": {"latencyMs": 10}}},
    ]


def _text_turn(text: str) -> list[dict[str, Any]]:
    return [
        {"messageStart": {"role": "assistant"}},
        {"contentBlockStart": {"start": {}}},
        {"contentBlockDelta": {"delta": {"text": text}}},
        {"contentBlockStop": {}},
        {"messageStop": {"stopReason": "end_turn"}},
        {"metadata": {"usage": {"inputTokens": 30, "outputTokens": 20, "totalTokens": 50}, "metrics": {"latencyMs": 12}}},
    ]


@pytest.fixture()
def strands_env(
    tmp_path: Path,
) -> Generator[
    tuple[
        TestClient,
        Settings,
        sessionmaker[Session],
        dict[str, User],
        dict[str, Family],
        dict[str, Recipe],
    ],
    None,
    None,
]:
    clear_rate_limits()
    db_file = tmp_path / "strands_test.db"
    engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(engine)
    session_local = sessionmaker(
        bind=engine,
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
                FamilyMembership(family_id=mehta.family_id, user_id=owner.user_id, role=FamilyRole.OWNER),
                FamilyMembership(family_id=mehta.family_id, user_id=member.user_id, role=FamilyRole.MEMBER),
                FamilyMembership(family_id=rao.family_id, user_id=outsider.user_id, role=FamilyRole.OWNER),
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
            family_story="Sunday dinner in Jaipur.",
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
            description="Unpublished summer achaar draft.",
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
                    instruction="Keep mango jar in sunlight.",
                )
            ],
        )

        outsider_sambar = Recipe(
            family_id=rao.family_id,
            contributor_id=outsider.user_id,
            title="Rao Secret Sambar",
            description="Private recipe belonging to Rao family.",
            category="Curries & Dal",
            original_language="English",
            status=RecipeStatus.PUBLISHED,
            ingredients=[
                Ingredient(
                    name="Toor Dal",
                    quantity="1 cup",
                    original_phrase="1 cup toor dal",
                    certainty=IngredientCertainty.EXPLICIT,
                    display_order=0,
                )
            ],
            instructions=[
                RecipeInstruction(step_number=1, instruction="Boil toor dal with tamarind.")
            ],
        )

        db.add_all([published_dal, approved_ladoo, secret_draft, outsider_sambar])
        db.commit()

    settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        database_url=f"sqlite:///{db_file}",
        gemini_enabled=True,
        gemini_api_key="test-gemini-api-key-12345",
        gemini_model_id="gemini-3.8-flash",
        strands_enabled=True,
        strands_timeout_seconds=25.0,
        rate_limit_gemini_per_minute=2,
        rate_limit_backend="memory",
    )
    app = create_app(settings)

    def override_get_db() -> Generator[Session, None, None]:
        with session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: settings

    with TestClient(app) as client:
        yield (
            client,
            settings,
            session_local,
            {"owner": owner, "member": member, "outsider": outsider, "empty_user": empty_user},
            {"mehta": mehta, "rao": rao},
            {"dal": published_dal, "ladoo": approved_ladoo, "draft": secret_draft, "outsider": outsider_sambar},
        )


def test_strands_defaults_and_production_validation() -> None:
    defaults = Settings()
    assert defaults.strands_enabled is False
    assert defaults.strands_is_configured is False

    # Requires GEMINI_ENABLED=true in addition to STRANDS_ENABLED=true
    partial = Settings(
        strands_enabled=True,
        gemini_enabled=False,
        gemini_api_key="real-key-123456",
        gemini_model_id="gemini-3.8-flash",
    )
    assert partial.strands_is_configured is False

    ready = Settings(
        strands_enabled=True,
        gemini_enabled=True,
        gemini_api_key="real-key-123456",
        gemini_model_id="gemini-3.8-flash",
    )
    assert ready.strands_is_configured is True

    with pytest.raises(RuntimeError, match="GEMINI_ENABLED"):
        validate_production_settings(
            Settings(
                app_env="production",
                debug=False,
                enable_dev_auth=False,
                database_url="postgresql+psycopg://user:pass@localhost/db",
                jwt_secret_key="a" * 40,
                cors_origins=["https://app.andaazse.com"],
                strands_enabled=True,
                gemini_enabled=False,
            )
        )


def test_build_gemini_model_reuses_existing_config_and_rejects_bad_settings() -> None:
    # Disabled Strands
    with pytest.raises(ServiceUnavailableError):
        build_gemini_model(Settings(strands_enabled=False, gemini_enabled=True, gemini_api_key="abc", gemini_model_id="gemini-3.8-flash"))

    # Gemini disabled
    with pytest.raises(ServiceUnavailableError):
        build_gemini_model(Settings(strands_enabled=True, gemini_enabled=False, gemini_api_key="abc", gemini_model_id="gemini-3.8-flash"))

    # Weak placeholder key
    with pytest.raises(ServiceUnavailableError):
        build_gemini_model(Settings(strands_enabled=True, gemini_enabled=True, gemini_api_key="your-gemini-api-key", gemini_model_id="gemini-3.8-flash"))

    # Deprecated model
    with pytest.raises(ServiceUnavailableError, match="deprecated"):
        build_gemini_model(Settings(strands_enabled=True, gemini_enabled=True, gemini_api_key="valid-key-12345", gemini_model_id="gemini-2.5-flash"))

    # Valid config strips "models/" prefix and constructs real Strands GeminiModel
    valid = Settings(
        strands_enabled=True,
        gemini_enabled=True,
        gemini_api_key="valid-key-12345",
        gemini_model_id="models/gemini-3.8-flash",
        strands_max_output_tokens=1200,
    )
    model, model_id = build_gemini_model(valid, genai_client=MagicMock())
    assert isinstance(model, GeminiModel)
    assert model_id == "gemini-3.8-flash"
    assert model.config["model_id"] == "gemini-3.8-flash"
    assert model.config["params"]["max_output_tokens"] == 1200


def test_secure_tools_schema_hides_family_id_and_enforces_isolation_and_status(strands_env) -> None:
    _, _, session_local, users, _, recipes = strands_env

    with session_local() as db:
        families_repo = SQLAlchemyFamilyRepository(db)
        recipes_repo = SQLAlchemyRecipeRepository(db)
        context = RecipeAccessContext()
        tools = build_family_recipe_tools(
            user=users["member"],
            families=families_repo,
            recipes=recipes_repo,
            access_context=context,
        )

        tools_by_name = {t.tool_name: t for t in tools}
        assert set(tools_by_name.keys()) == {"search_family_recipes", "get_recipe_details"}

        # Neither tool schema may accept family_id or user_id from the model
        for t in tools:
            props = t.tool_spec["inputSchema"]["json"]["properties"]
            assert "family_id" not in props
            assert "user_id" not in props

        search_tool = tools_by_name["search_family_recipes"]
        details_tool = tools_by_name["get_recipe_details"]

        # Search finds PUBLISHED Kali Dal via traditional phrase
        dal_search = search_tool(query="andaaz se dal")
        assert dal_search["total_found"] == 1
        assert dal_search["matches"][0]["recipe_id"] == recipes["dal"].recipe_id
        assert recipes["dal"].recipe_id in context.retrieved_recipes

        # Search finds APPROVED Besan Ladoo
        ladoo_search = search_tool(query="besan")
        assert ladoo_search["total_found"] == 1
        assert ladoo_search["matches"][0]["recipe_id"] == recipes["ladoo"].recipe_id

        # Search NEVER returns DRAFT recipes or other families' recipes
        assert search_tool(query="Mango Pickle Draft")["total_found"] == 0
        assert search_tool(query="Rao Secret Sambar")["total_found"] == 0

        # Details succeeds for PUBLISHED family recipe with full quantities & story
        dal_details = details_tool(recipe_id=recipes["dal"].recipe_id)
        assert dal_details["found"] is True
        assert dal_details["recipe"]["family_story"] == "Sunday dinner in Jaipur."
        assert dal_details["recipe"]["ingredients"][1]["quantity"] == "andaaz se"
        assert dal_details["recipe"]["instructions"][0]["step_number"] == 1

        # Details blocks DRAFT, outsider family, and missing IDs with identical non-leaking error
        draft_details = details_tool(recipe_id=recipes["draft"].recipe_id)
        outsider_details = details_tool(recipe_id=recipes["outsider"].recipe_id)
        missing_details = details_tool(recipe_id="does-not-exist")
        assert draft_details == outsider_details == missing_details
        assert draft_details["found"] is False
        assert recipes["draft"].recipe_id not in context.retrieved_recipes
        assert recipes["outsider"].recipe_id not in context.retrieved_recipes


def test_real_strands_agent_executes_tool_loop_and_verifies_citations(strands_env) -> None:
    client, settings, _, users, _, recipes = strands_env
    dal_id = recipes["dal"].recipe_id
    draft_id = recipes["draft"].recipe_id
    outsider_id = recipes["outsider"].recipe_id

    scripted_model = ScriptedStrandsModel(
        turns=[
            # Turn 1: agent calls search_family_recipes
            _tool_use_turn("t1", "search_family_recipes", {"query": "Kali Dal"}),
            # Turn 2: agent calls get_recipe_details for the discovered ID
            _tool_use_turn("t2", "get_recipe_details", {"recipe_id": dal_id}),
            # Turn 3: agent returns structured AskDadiModelPayload (including spoofed draft/outsider IDs to test server filter)
            _tool_use_turn(
                "t3",
                "AskDadiModelPayload",
                {
                    "answer": "Beta, for Dadi's Kali Dal, simmer black urad dal slowly and add salt andaaz se.",
                    "grounded": True,
                    "referenced_recipe_ids": [dal_id, draft_id, outsider_id],
                    "source_excerpts": [
                        {
                            "recipe_id": dal_id,
                            "recipe_title": "Fake Title",
                            "excerpt": "Simmer urad dal on low flame with salt andaaz se.",
                        },
                        {
                            "recipe_id": outsider_id,
                            "recipe_title": "Rao Secret Sambar",
                            "excerpt": "Boil toor dal with tamarind.",
                        },
                    ],
                },
            ),
            # Turn 4: final end turn after structured output tool succeeded
            _text_turn("Done."),
        ]
    )

    real_service = AskDadiStrandsService(settings, model=scripted_model, model_id_override="gemini-3.8-flash")
    client.app.dependency_overrides[get_strands_runner] = lambda: real_service

    resp = client.post(
        "/api/v1/assistant/ask",
        headers={"X-Dev-User-Id": users["member"].user_id},
        json={
            "question": "How do we make Dadi's Kali Dal?",
            "conversation_history": [
                {"role": "user", "content": "Namaste Dadi"},
                {"role": "assistant", "content": "Namaste beta!"},
            ],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["grounded"] is True
    assert body["fallback_used"] is False
    assert body["provider"] == STRANDS_PROVIDER_ID
    assert body["model_id"] == "gemini-3.8-flash"
    assert "andaaz se" in body["answer"]
    # Server stripped draft & outsider IDs and restored authoritative recipe title
    assert [r["recipe_id"] for r in body["referenced_recipes"]] == [dal_id]
    assert len(body["source_excerpts"]) == 1
    assert body["source_excerpts"][0]["recipe_title"] == "Dadi's Kali Dal"

    # Confirm the real Strands Agent exposed only read-only recipe tools (+ structured output tool)
    exposed_names = {spec["name"] for spec in scripted_model.received_tool_specs}
    assert "search_family_recipes" in exposed_names
    assert "get_recipe_details" in exposed_names
    # Ensure no family_id leaked into tool specs
    for spec in scripted_model.received_tool_specs:
        if spec["name"] in {"search_family_recipes", "get_recipe_details"}:
            assert "family_id" not in spec["inputSchema"]["json"]["properties"]


def test_strands_real_agent_handles_missing_recipe_and_uncited_response(strands_env) -> None:
    client, settings, _, users, _, recipes = strands_env

    # Case 1: Model honestly says cookbook does not have croissants
    missing_model = ScriptedStrandsModel(
        turns=[
            _tool_use_turn("t1", "search_family_recipes", {"query": "croissants"}),
            _tool_use_turn(
                "t2",
                "AskDadiModelPayload",
                {
                    "answer": "Beta, our recorded family cookbook doesn't have a croissant recipe yet.",
                    "grounded": False,
                    "referenced_recipe_ids": [],
                    "source_excerpts": [],
                },
            ),
            _text_turn("Done."),
        ]
    )
    client.app.dependency_overrides[get_strands_runner] = lambda: AskDadiStrandsService(
        settings, model=missing_model, model_id_override="gemini-3.8-flash"
    )
    resp = client.post(
        "/api/v1/assistant/ask",
        headers={"X-Dev-User-Id": users["member"].user_id},
        json={"question": "How do we bake croissants?"},
    )
    assert resp.status_code == 200
    assert resp.json()["grounded"] is False
    assert resp.json()["fallback_used"] is True
    assert resp.json()["provider"] == STRANDS_PROVIDER_ID

    # Case 2: Model claims grounded=True without citing any retrieved recipe -> downgraded server-side
    uncited_model = ScriptedStrandsModel(
        turns=[
            _tool_use_turn(
                "t1",
                "AskDadiModelPayload",
                {
                    "answer": "Add 2 tsp paprika.",
                    "grounded": True,
                    "referenced_recipe_ids": [recipes["dal"].recipe_id],  # never retrieved via tool!
                    "source_excerpts": [],
                },
            ),
            _text_turn("Done."),
        ]
    )
    client.app.dependency_overrides[get_strands_runner] = lambda: AskDadiStrandsService(
        settings, model=uncited_model, model_id_override="gemini-3.8-flash"
    )
    resp2 = client.post(
        "/api/v1/assistant/ask",
        headers={"X-Dev-User-Id": users["owner"].user_id},
        json={"question": "Should I add paprika?"},
    )
    assert resp2.status_code == 200
    assert resp2.json()["grounded"] is False
    assert resp2.json()["fallback_used"] is True
    assert resp2.json()["referenced_recipes"] == []


def test_strands_gemini_model_executes_with_mocked_genai_client(strands_env) -> None:
    _, settings, session_local, users, _, recipes = strands_env
    dal_id = recipes["dal"].recipe_id

    def _response(parts: list[genai_types.Part]) -> genai_types.GenerateContentResponse:
        return genai_types.GenerateContentResponse(
            candidates=[
                genai_types.Candidate(
                    content=genai_types.Content(role="model", parts=parts),
                    finish_reason=genai_types.FinishReason.STOP,
                )
            ],
            usage_metadata=genai_types.GenerateContentResponseUsageMetadata(
                prompt_token_count=10,
                candidates_token_count=5,
                total_token_count=15,
            ),
        )

    async def _async_iter(items: list[Any]) -> AsyncGenerator[Any, None]:
        for item in items:
            yield item

    fake_client = MagicMock()
    call_count = {"n": 0}

    async def _fake_generate_content_stream(**kwargs: Any) -> AsyncGenerator[Any, None]:
        call_count["n"] += 1
        if call_count["n"] == 1:
            part = genai_types.Part(
                function_call=genai_types.FunctionCall(
                    id="c1",
                    name="search_family_recipes",
                    args={"query": "Kali Dal"},
                )
            )
            return _async_iter([_response([part])])
        if call_count["n"] == 2:
            part = genai_types.Part(
                function_call=genai_types.FunctionCall(
                    id="c2",
                    name="AskDadiModelPayload",
                    args={
                        "answer": "Dadi's Kali Dal uses salt andaaz se.",
                        "grounded": True,
                        "referenced_recipe_ids": [dal_id],
                        "source_excerpts": [],
                    },
                )
            )
            return _async_iter([_response([part])])
        return _async_iter([_response([genai_types.Part(text="Done.")])])

    fake_client.aio.models.generate_content_stream = _fake_generate_content_stream

    service = AskDadiStrandsService(settings, genai_client=fake_client)
    with session_local() as db:
        ctx = RecipeAccessContext()
        tools = build_family_recipe_tools(
            user=users["member"],
            families=SQLAlchemyFamilyRepository(db),
            recipes=SQLAlchemyRecipeRepository(db),
            access_context=ctx,
        )
        result = service.answer_question(
            question="How much salt in Kali Dal?",
            tools=tools,
            conversation_history=[],
        )

    assert call_count["n"] >= 2
    assert result.provider == STRANDS_PROVIDER_ID
    assert result.payload.grounded is True
    assert dal_id in ctx.retrieved_recipes


def test_strands_auth_empty_cookbook_errors_and_rate_limit(strands_env) -> None:
    client, settings, _, users, _, _ = strands_env

    # Unauthorized request
    assert client.post("/api/v1/assistant/ask", json={"question": "Dal?"}).status_code == 401

    # Empty cookbook short-circuits without invoking Strands runner
    unused_runner = MagicMock()
    client.app.dependency_overrides[get_strands_runner] = lambda: unused_runner
    empty_resp = client.post(
        "/api/v1/assistant/ask",
        headers={"X-Dev-User-Id": users["empty_user"].user_id},
        json={"question": "How do we make Dal?"},
    )
    assert empty_resp.status_code == 200
    assert empty_resp.json()["grounded"] is False
    assert empty_resp.json()["fallback_used"] is True
    assert empty_resp.json()["provider"] is None
    unused_runner.answer_question.assert_not_called()

    # QuotaExceededError maps to 429
    quota_runner = MagicMock()
    quota_runner.answer_question.side_effect = QuotaExceededError("Quota limit reached.")
    client.app.dependency_overrides[get_strands_runner] = lambda: quota_runner
    quota_resp = client.post(
        "/api/v1/assistant/ask",
        headers={"X-Dev-User-Id": users["member"].user_id},
        json={"question": "How do we make Dal?"},
    )
    assert quota_resp.status_code == 429

    # GatewayTimeoutError maps to 504 (uses owner to stay within member's 2/min limit)
    timeout_runner = MagicMock()
    timeout_runner.answer_question.side_effect = GatewayTimeoutError("Timed out.")
    client.app.dependency_overrides[get_strands_runner] = lambda: timeout_runner
    timeout_resp = client.post(
        "/api/v1/assistant/ask",
        headers={"X-Dev-User-Id": users["owner"].user_id},
        json={"question": "How do we make Dal?"},
    )
    assert timeout_resp.status_code == 504

    # Health reports active strands-gemini provider
    health = client.get("/api/v1/health").json()
    assert health["strands_enabled"] is True
    assert health["assistant_provider"] == "strands-gemini"

    # Rate limit triggers on 3rd request within 1 minute for member (limit=2)
    ok_runner = MagicMock()
    ok_runner.answer_question.return_value = StrandsAssistantResult(
        model_id="gemini-3.8-flash",
        provider=STRANDS_PROVIDER_ID,
        payload=AskDadiModelPayload(answer="No match.", grounded=False),
    )
    client.app.dependency_overrides[get_strands_runner] = lambda: ok_runner
    assert client.post("/api/v1/assistant/ask", headers={"X-Dev-User-Id": users["member"].user_id}, json={"question": "Dal?"}).status_code == 200
    assert client.post("/api/v1/assistant/ask", headers={"X-Dev-User-Id": users["member"].user_id}, json={"question": "Dal?"}).status_code == 429


def test_map_strands_error_covers_api_timeouts_network_and_redacts_secrets() -> None:
    throttled_429 = ModelThrottledException("429 RESOURCE_EXHAUSTED key=AIzaSecretValue1234567")
    mapped_429 = _map_strands_error(throttled_429, "gemini-3.8-flash", 0.5)
    assert isinstance(mapped_429, QuotaExceededError)
    assert "AIzaSecret" not in str(mapped_429)

    throttled_503 = ModelThrottledException("503 UNAVAILABLE")
    assert isinstance(_map_strands_error(throttled_503, "gemini-3.8-flash", 0.5), ServiceUnavailableError)

    assert isinstance(_map_strands_error(TimeoutError("boom"), "gemini-3.8-flash", 30.0), GatewayTimeoutError)
    assert isinstance(_map_strands_error(httpx.ReadTimeout("read timeout"), "gemini-3.8-flash", 30.0), GatewayTimeoutError)

    api_504 = genai_errors.APIError(504, {"error": {"status": "DEADLINE_EXCEEDED", "message": "expired"}})
    assert isinstance(_map_strands_error(api_504, "gemini-3.8-flash", 30.0), GatewayTimeoutError)

    api_401 = genai_errors.APIError(401, {"error": {"status": "UNAUTHENTICATED", "message": "bad key"}})
    assert isinstance(_map_strands_error(api_401, "gemini-3.8-flash", 0.2), ServiceUnavailableError)

    api_404 = genai_errors.APIError(404, {"error": {"status": "NOT_FOUND", "message": "missing"}})
    assert isinstance(_map_strands_error(api_404, "gemini-3.8-flash", 0.2), ServiceUnavailableError)

    assert isinstance(_map_strands_error(ModelNetworkException("conn reset"), "gemini-3.8-flash", 0.4), ServiceUnavailableError)
    assert isinstance(_map_strands_error(ContextWindowOverflowException("too long"), "gemini-3.8-flash", 0.4), InvalidOperationError)


def test_disabled_strands_mode_uses_legacy_assistant_path(tmp_path: Path) -> None:
    clear_rate_limits()
    db_file = tmp_path / "legacy_mode.db"
    engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(engine)
    session_local = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)

    with session_local() as db:
        owner = User(name="Kamla", email="kamla@example.com")
        db.add(owner)
        db.flush()
        fam = Family(family_name="Mehta", owner_id=owner.user_id)
        db.add(fam)
        db.flush()
        db.add(FamilyMembership(family_id=fam.family_id, user_id=owner.user_id, role=FamilyRole.OWNER))
        rec = Recipe(
            family_id=fam.family_id,
            contributor_id=owner.user_id,
            title="Dal Tadka",
            original_language="Hindi",
            status=RecipeStatus.PUBLISHED,
        )
        db.add(rec)
        db.commit()

    legacy_responder = MagicMock()
    legacy_responder.answer_question.return_value = BedrockAssistantResult(
        model_id="bedrock-model",
        payload=AskDadiModelPayload(
            answer="Legacy Dal Tadka answer.",
            grounded=True,
            referenced_recipe_ids=[rec.recipe_id],
            source_excerpts=[],
        ),
    )

    settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        strands_enabled=False,
        bedrock_enabled=True,
        bedrock_model_id="bedrock-model",
    )
    app = create_app(settings)
    app.dependency_overrides[get_db] = lambda: session_local()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_assistant_responder] = lambda: legacy_responder

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/assistant/ask",
            headers={"X-Dev-User-Id": owner.user_id},
            json={"question": "How do I make Dal Tadka?"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["provider"] == "bedrock"
        assert body["grounded"] is True
        legacy_responder.answer_question.assert_called_once()
