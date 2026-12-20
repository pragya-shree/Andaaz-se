"""Domain business logic for grounded Ask Dadi conversations (Strands + legacy Bedrock)."""

from app.models.domain import Recipe, User
from app.modules.assistant.retrieval import (
    build_grounded_response,
    format_recipe_context,
    rank_relevant_recipes,
)
from app.modules.assistant.tools import RecipeAccessContext, build_family_recipe_tools
from app.repositories.interfaces import FamilyRepository, RecipeRepository
from app.schemas.assistant import (
    AskDadiHistoryMessage,
    AskDadiRequest,
    AskDadiResponse,
)
from app.services.bedrock_service import AssistantResponder
from app.services.strands_service import STRANDS_PROVIDER_ID, StrandsAskDadiRunner

_EMPTY_COOKBOOK_MESSAGE = (
    "Your family's cookbook does not have any approved or published recipes yet. "
    "Once a recipe draft is reviewed and approved or published in your Family Circle, "
    "I can answer questions strictly from those preserved recipes."
)


class AssistantService:
    """Existing direct-prompt Ask Dadi service (used when STRANDS_ENABLED=false)."""

    def __init__(
        self,
        recipes: RecipeRepository,
        responder: AssistantResponder,
        max_retrieved_recipes: int = 4,
    ) -> None:
        self._recipes = recipes
        self._responder = responder
        self._max_retrieved = max_retrieved_recipes

    def ask_dadi(self, user: User, payload: AskDadiRequest) -> AskDadiResponse:
        # Retrieve only APPROVED or PUBLISHED recipes across families where user is a member.
        accessible_recipes = self._recipes.list_approved_or_published_for_user(
            user.user_id, limit=100
        )

        if not accessible_recipes:
            return AskDadiResponse(
                answer=_EMPTY_COOKBOOK_MESSAGE,
                grounded=False,
                fallback_used=True,
                referenced_recipes=[],
                source_excerpts=[],
                model_id=None,
                provider=None,
            )

        retrieved = self._retrieve_relevant_recipes(
            recipes=accessible_recipes,
            question=payload.question,
            history=payload.conversation_history,
        )

        if not retrieved:
            return AskDadiResponse(
                answer=(
                    f'I searched your family\'s approved and published cookbook recipes, and I couldn\'t find '
                    f'anything matching "{payload.question}". I only answer from preserved recipes in your family '
                    f"cookbook and won't guess or invent missing details."
                ),
                grounded=False,
                fallback_used=True,
                referenced_recipes=[],
                source_excerpts=[],
                model_id=None,
                provider=None,
            )

        recipe_context = format_recipe_context(retrieved)
        result = self._responder.answer_question(
            question=payload.question,
            recipe_context=recipe_context,
            conversation_history=payload.conversation_history,
        )

        retrieved_by_id = {recipe.recipe_id: recipe for recipe in retrieved}
        return build_grounded_response(
            model_payload=result.payload,
            retrieved_by_id=retrieved_by_id,
            model_id=result.model_id,
            provider="bedrock",
        )

    def _retrieve_relevant_recipes(
        self,
        *,
        recipes: list[Recipe],
        question: str,
        history: list[AskDadiHistoryMessage],
    ) -> list[Recipe]:
        return rank_relevant_recipes(
            recipes=recipes,
            query=question,
            history=history,
            max_results=self._max_retrieved,
        )


class StrandsAssistantService:
    """Ask Dadi service orchestrated via AWS Strands Agents with secure read-only tools."""

    def __init__(
        self,
        families: FamilyRepository,
        recipes: RecipeRepository,
        runner: StrandsAskDadiRunner,
    ) -> None:
        self._families = families
        self._recipes = recipes
        self._runner = runner

    def ask_dadi(self, user: User, payload: AskDadiRequest) -> AskDadiResponse:
        # Short-circuit without spending Gemini quota if the user has no approved/published recipes yet.
        accessible_recipes = self._recipes.list_approved_or_published_for_user(
            user.user_id, limit=1
        )
        if not accessible_recipes:
            return AskDadiResponse(
                answer=_EMPTY_COOKBOOK_MESSAGE,
                grounded=False,
                fallback_used=True,
                referenced_recipes=[],
                source_excerpts=[],
                model_id=None,
                provider=None,
            )

        # Build per-request read-only tools bound strictly to the authenticated user's families.
        access_context = RecipeAccessContext()
        tools = build_family_recipe_tools(
            user=user,
            families=self._families,
            recipes=self._recipes,
            access_context=access_context,
        )

        result = self._runner.answer_question(
            question=payload.question,
            tools=tools,
            conversation_history=payload.conversation_history,
        )

        # Enforce server-side citation verification strictly against recipes actually retrieved by tools.
        return build_grounded_response(
            model_payload=result.payload,
            retrieved_by_id=access_context.retrieved_recipes,
            model_id=result.model_id,
            provider=result.provider or STRANDS_PROVIDER_ID,
        )
