"""Shared keyword retrieval, serialization, and citation verification helpers for Ask Dadi."""

import re
from typing import Any

from app.models.domain import Recipe
from app.models.enums import RecipeStatus
from app.schemas.assistant import (
    AskDadiHistoryMessage,
    AskDadiModelPayload,
    AskDadiRecipeRef,
    AskDadiResponse,
    AskDadiSourceExcerpt,
)

PUBLISHED_OR_APPROVED_STATUSES = frozenset(
    {RecipeStatus.APPROVED, RecipeStatus.PUBLISHED}
)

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
        "se",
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


def tokenize(text: str) -> list[str]:
    """Tokenize free-form text into lowercase content terms, excluding stop words."""
    cleaned = _NON_WORD_RE.sub(" ", text.lower())
    return [
        token
        for token in cleaned.split()
        if len(token) > 1 and token not in _STOP_WORDS
    ]


def score_recipe(
    recipe: Recipe,
    primary_tokens: list[str],
    context_tokens: list[str],
    raw_lower: str,
) -> float:
    """Compute keyword and traditional-phrase relevance score for a recipe."""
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
        if score > 0 or len(primary_tokens) == 0:
            score += 2.0

    return score


def rank_relevant_recipes(
    *,
    recipes: list[Recipe],
    query: str,
    history: list[AskDadiHistoryMessage] | None = None,
    max_results: int = 4,
) -> list[Recipe]:
    """Return the top matching recipes ordered by score, creation time, and ID."""
    raw_lower = query.lower()
    primary_tokens = tokenize(query)
    recent_user_turns = " ".join(
        msg.content for msg in (history or [])[-4:] if msg.role == "user"
    )
    context_tokens = tokenize(recent_user_turns)

    scored: list[tuple[float, Recipe]] = []
    for recipe in recipes:
        score = score_recipe(recipe, primary_tokens, context_tokens, raw_lower)
        if score > 0:
            scored.append((score, recipe))

    scored.sort(
        key=lambda pair: (-pair[0], pair[1].created_at.timestamp(), pair[1].recipe_id)
    )
    return [recipe for _, recipe in scored[:max_results]]


def format_recipe_context(recipes: list[Recipe]) -> str:
    """Format full recipe details as structured plain text for prompt context."""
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


def summarize_recipe_for_tool(recipe: Recipe) -> dict[str, Any]:
    """Return a concise, safe summary dict for the search_family_recipes tool."""
    sorted_ingredients = sorted(recipe.ingredients, key=lambda item: item.display_order)
    return {
        "recipe_id": recipe.recipe_id,
        "title": recipe.title,
        "category": recipe.category or "Uncategorized",
        "status": recipe.status.value,
        "original_language": recipe.original_language,
        "contributor_name": recipe.contributor.name if recipe.contributor else "Family Member",
        "preparation_time": recipe.preparation_time,
        "servings": recipe.servings,
        "description": recipe.description,
        "ingredient_names": [ing.name for ing in sorted_ingredients[:12]],
        "instruction_count": len(recipe.instructions),
        "has_family_story": bool(recipe.family_story and recipe.family_story.strip()),
    }


def serialize_recipe_details_for_tool(recipe: Recipe) -> dict[str, Any]:
    """Return full approved/published recipe details for the get_recipe_details tool."""
    sorted_ingredients = sorted(recipe.ingredients, key=lambda item: item.display_order)
    sorted_steps = sorted(recipe.instructions, key=lambda item: item.step_number)
    return {
        "recipe_id": recipe.recipe_id,
        "title": recipe.title,
        "status": recipe.status.value,
        "category": recipe.category or "Uncategorized",
        "contributor_name": recipe.contributor.name if recipe.contributor else "Family Member",
        "original_language": recipe.original_language,
        "preparation_time": recipe.preparation_time,
        "servings": recipe.servings,
        "description": recipe.description,
        "family_story": recipe.family_story,
        "original_transcript": recipe.original_transcript,
        "ingredients": [
            {
                "name": ing.name,
                "quantity": ing.quantity,
                "original_phrase": ing.original_phrase,
                "certainty": ing.certainty.value,
            }
            for ing in sorted_ingredients
        ],
        "instructions": [
            {
                "step_number": step.step_number,
                "instruction": step.instruction,
            }
            for step in sorted_steps
        ],
    }


def to_recipe_ref(recipe: Recipe) -> AskDadiRecipeRef:
    """Convert an ORM Recipe into an AskDadiRecipeRef response item."""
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


def build_grounded_response(
    *,
    model_payload: AskDadiModelPayload,
    retrieved_by_id: dict[str, Recipe],
    model_id: str | None,
    provider: str | None,
) -> AskDadiResponse:
    """Verify cited recipe IDs and excerpts server-side against retrieved family recipes."""
    if not model_payload.grounded:
        return AskDadiResponse(
            answer=model_payload.answer,
            grounded=False,
            fallback_used=True,
            referenced_recipes=[],
            source_excerpts=[],
            model_id=model_id,
            provider=provider,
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
        to_recipe_ref(retrieved_by_id[rid]) for rid in valid_ids_in_order
    ]

    # Never present uncited or cross-family/hallucinated claims as grounded.
    if not referenced_recipes:
        return AskDadiResponse(
            answer=model_payload.answer,
            grounded=False,
            fallback_used=True,
            referenced_recipes=[],
            source_excerpts=[],
            model_id=model_id,
            provider=provider,
        )

    return AskDadiResponse(
        answer=model_payload.answer,
        grounded=True,
        fallback_used=False,
        referenced_recipes=referenced_recipes,
        source_excerpts=valid_excerpts,
        model_id=model_id,
        provider=provider,
    )
