"""Domain business logic and keyword retrieval for grounded Ask Dadi conversations."""

import re

from app.models.domain import Recipe, User
from app.repositories.interfaces import RecipeRepository
from app.schemas.assistant import (
    AskDadiHistoryMessage,
    AskDadiRecipeRef,
    AskDadiRequest,
    AskDadiResponse,
    AskDadiSourceExcerpt,
)
from app.services.bedrock_service import AssistantResponder

_STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "behind",
        "by",
        "can",
        "cook",
        "dadi",
        "did",
        "do",
        "does",
        "for",
        "from",
        "have",
        "her",
        "his",
        "how",
        "i",
        "in",
        "is",
        "it",
        "its",
        "make",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "please",
        "recipe",
        "recipes",
        "she",
        "show",
        "some",
        "tell",
        "that",
        "the",
        "this",
        "to",
        "use",
        "using",
        "was",
        "what",
        "which",
        "who",
        "with",
        "you",
        "your",
    }
)
_STORY_KEYWORDS = ("story", "memory", "memories", "history", "origin", "kahaani", "kahani")
_SPECIAL_PHRASES = (
    "andaaz se",
    "andaz se",
    "thoda sa",
    "ek mutthi",
    "dheemi aanch",
    "swaad anusaar",
    "as needed",
    "to taste",
)
_NON_WORD_RE = re.compile(r"[^\w\s]", re.UNICODE)


def _tokenize(text: str) -> list[str]:
    cleaned = _NON_WORD_RE.sub(" ", text.lower())
    return [
        token
        for token in cleaned.split()
        if len(token) > 1 and token not in _STOP_WORDS
    ]


def _score_recipe(
    recipe: Recipe,
    primary_tokens: list[str],
    context_tokens: list[str],
    raw_lower: str,
) -> float:
    score = 0.0

    title_lower = recipe.title.lower()
    desc_lower = (recipe.description or "").lower()
    category_lower = (recipe.category or "").lower()
    story_lower = (recipe.family_story or "").lower()
    transcript_lower = (recipe.original_transcript or "").lower()
    contributor_lower = (
        recipe.contributor.name.lower() if recipe.contributor else ""
    )
    ingredient_text = " ".join(
        f"{ing.name} {ing.quantity} {ing.original_phrase}".lower()
        for ing in recipe.ingredients
    )
    instructions_text = " ".join(
        step.instruction.lower() for step in recipe.instructions
    )

    for phrase in _SPECIAL_PHRASES:
        if phrase in raw_lower and (
            phrase in ingredient_text
            or phrase in instructions_text
            or phrase in transcript_lower
        ):
            score += 6.0

    for token in primary_tokens:
        if token in title_lower:
            score += 6.0
        if token in ingredient_text:
            score += 5.0
        if token in instructions_text:
            score += 3.0
        if token in category_lower:
            score += 3.0
        if token in desc_lower or token in story_lower:
            score += 2.0
        if token in transcript_lower or token in contributor_lower:
            score += 1.5

    # Give lighter weight to recent conversation tokens when answering follow-ups
    # like "What about the salt?" or "Tell me the story behind it".
    if score == 0.0 or len(primary_tokens) <= 2:
        for token in context_tokens:
            if token in title_lower:
                score += 2.5
            if token in ingredient_text:
                score += 1.5
            if token in story_lower or token in instructions_text:
                score += 1.0

    if any(kw in raw_lower for kw in _STORY_KEYWORDS) and story_lower.strip():
        # Boost recipes with family stories when no specific dish conflicted or when matching
        if score > 0 or len(primary_tokens) == 0:
            score += 2.0

    return score


def _format_recipe_context(recipes: list[Recipe]) -> str:
    sections: list[str] = []
    for recipe in recipes:
        contributor = recipe.contributor.name if recipe.contributor else "Family Member"
        ing_lines = [
            f"  - {ing.name}: quantity='{ing.quantity}', original_phrase='{ing.original_phrase}', certainty={ing.certainty.value}"
            for ing in sorted(recipe.ingredients, key=lambda item: item.display_order)
        ]
        step_lines = [
            f"  {step.step_number}. {step.instruction}"
            for step in sorted(recipe.instructions, key=lambda item: item.step_number)
        ]
        sections.append(
            "\n".join(
                [
                    f"Recipe ID: {recipe.recipe_id}",
                    f"Title: {recipe.title}",
                    f"Status: {recipe.status.value}",
                    f"Category: {recipe.category or 'Uncategorized'}",
                    f"Contributor: {contributor}",
                    f"Original Language: {recipe.original_language}",
                    f"Preparation Time: {recipe.preparation_time or 'Not specified'}",
                    f"Servings: {recipe.servings if recipe.servings is not None else 'Not specified'}",
                    f"Description: {recipe.description or 'None'}",
                    f"Family Story: {recipe.family_story or 'None'}",
                    f"Original Transcript: {recipe.original_transcript or 'None'}",
                    "Ingredients:",
                    *(ing_lines or ["  (none listed)"]),
                    "Instructions:",
                    *(step_lines or ["  (none listed)"]),
                ]
            )
        )
    return "\n\n---\n\n".join(sections)


def _to_recipe_ref(recipe: Recipe) -> AskDadiRecipeRef:
    return AskDadiRecipeRef(
        recipe_id=recipe.recipe_id,
        family_id=recipe.family_id,
        title=recipe.title,
        category=recipe.category,
        preparation_time=recipe.preparation_time,
        contributor_name=recipe.contributor.name if recipe.contributor else None,
        original_language=recipe.original_language,
        status=recipe.status,
    )


class AssistantService:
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
                answer=(
                    "Your family's cookbook does not have any approved or published recipes yet. "
                    "Once a recipe draft is reviewed and approved or published in your Family Circle, "
                    "I can answer questions strictly from those preserved recipes."
                ),
                grounded=False,
                fallback_used=True,
                referenced_recipes=[],
                source_excerpts=[],
                model_id=None,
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
            )

        recipe_context = _format_recipe_context(retrieved)
        result = self._responder.answer_question(
            question=payload.question,
            recipe_context=recipe_context,
            conversation_history=payload.conversation_history,
        )

        retrieved_by_id = {recipe.recipe_id: recipe for recipe in retrieved}
        model_payload = result.payload

        if not model_payload.grounded:
            return AskDadiResponse(
                answer=model_payload.answer,
                grounded=False,
                fallback_used=True,
                referenced_recipes=[],
                source_excerpts=[],
                model_id=result.model_id,
            )

        valid_excerpts: list[AskDadiSourceExcerpt] = []
        valid_ids_in_order: list[str] = []
        seen_ids: set[str] = set()

        for rid in model_payload.referenced_recipe_ids:
            if rid in retrieved_by_id and rid not in seen_ids:
                seen_ids.add(rid)
                valid_ids_in_order.append(rid)

        for excerpt in model_payload.source_excerpts:
            recipe = retrieved_by_id.get(excerpt.recipe_id)
            if recipe is not None:
                valid_excerpts.append(
                    AskDadiSourceExcerpt(
                        recipe_id=recipe.recipe_id,
                        recipe_title=recipe.title,
                        excerpt=excerpt.excerpt,
                    )
                )
                if recipe.recipe_id not in seen_ids:
                    seen_ids.add(recipe.recipe_id)
                    valid_ids_in_order.append(recipe.recipe_id)

        referenced_recipes = [
            _to_recipe_ref(retrieved_by_id[rid]) for rid in valid_ids_in_order
        ]

        # If model claimed grounded=True without citing any retrieved family recipe ID,
        # treat it as ungrounded fallback rather than presenting uncited claims as grounded.
        if not referenced_recipes:
            return AskDadiResponse(
                answer=model_payload.answer,
                grounded=False,
                fallback_used=True,
                referenced_recipes=[],
                source_excerpts=[],
                model_id=result.model_id,
            )

        return AskDadiResponse(
            answer=model_payload.answer,
            grounded=True,
            fallback_used=False,
            referenced_recipes=referenced_recipes,
            source_excerpts=valid_excerpts,
            model_id=result.model_id,
        )

    def _retrieve_relevant_recipes(
        self,
        *,
        recipes: list[Recipe],
        question: str,
        history: list[AskDadiHistoryMessage],
    ) -> list[Recipe]:
        raw_lower = question.lower()
        primary_tokens = _tokenize(question)
        recent_user_turns = " ".join(
            msg.content for msg in history[-4:] if msg.role == "user"
        )
        context_tokens = _tokenize(recent_user_turns)

        scored: list[tuple[float, Recipe]] = []
        for recipe in recipes:
            score = _score_recipe(recipe, primary_tokens, context_tokens, raw_lower)
            if score > 0:
                scored.append((score, recipe))

        scored.sort(key=lambda pair: (-pair[0], pair[1].created_at.timestamp(), pair[1].recipe_id))
        return [recipe for _, recipe in scored[: self._max_retrieved]]
