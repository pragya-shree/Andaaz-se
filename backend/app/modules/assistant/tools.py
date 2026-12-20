"""Secure, read-only Strands agent tools scoped strictly to the authenticated user's families.

Security invariants:
- No tool ever accepts a `family_id` or `user_id` parameter from the model.
- Authorized family IDs are derived exclusively from backend authentication and database membership.
- Every returned recipe is verified for both family membership and APPROVED/PUBLISHED status.
- Tools are strictly read-only and cannot create, modify, or delete any data.
"""

from dataclasses import dataclass, field
from typing import Any

from strands import tool

from app.models.domain import Recipe, User
from app.modules.assistant.retrieval import (
    PUBLISHED_OR_APPROVED_STATUSES,
    rank_relevant_recipes,
    serialize_recipe_details_for_tool,
    summarize_recipe_for_tool,
)
from app.repositories.interfaces import FamilyRepository, RecipeRepository


@dataclass
class RecipeAccessContext:
    """Per-request audit state recording only verified recipes actually read by tools."""

    retrieved_recipes: dict[str, Recipe] = field(default_factory=dict)
    tool_calls: list[str] = field(default_factory=list)


def build_family_recipe_tools(
    *,
    user: User,
    families: FamilyRepository,
    recipes: RecipeRepository,
    access_context: RecipeAccessContext,
) -> list[Any]:
    """Create read-only Strands tools bound exclusively to the authenticated user's families."""
    user_id = user.user_id
    authorized_family_ids = frozenset(
        family.family_id for family in families.list_for_user(user_id)
    )

    @tool
    def search_family_recipes(query: str, max_results: int = 5) -> dict[str, Any]:
        """Search approved and published recipes in the authenticated user's family cookbook.

        Use keywords such as dish names (e.g. 'dal', 'ladoo'), ingredients (e.g. 'besan', 'ghee'),
        categories (e.g. 'sweets'), traditional phrases (e.g. 'andaaz se', 'thoda sa'), or 'story'.
        Returns concise summaries and recipe_id references. Only published/approved recipes belonging
        to the user's own family are searchable; unpublished drafts are never exposed.

        Args:
            query: Search keywords describing the dish, ingredient, category, or family story.
            max_results: Maximum number of matching recipes to return (1 to 10).
        """
        access_context.tool_calls.append("search_family_recipes")
        cleaned_query = (query or "").strip()
        if not cleaned_query or not authorized_family_ids:
            return {
                "matches": [],
                "total_found": 0,
                "message": "No approved or published family recipes matched that search.",
            }

        bounded_limit = max(1, min(int(max_results), 10))
        accessible = [
            recipe
            for recipe in recipes.list_approved_or_published_for_user(user_id, limit=100)
            if recipe.family_id in authorized_family_ids
            and recipe.status in PUBLISHED_OR_APPROVED_STATUSES
        ]

        matches = rank_relevant_recipes(
            recipes=accessible,
            query=cleaned_query,
            max_results=bounded_limit,
        )
        for recipe in matches:
            access_context.retrieved_recipes[recipe.recipe_id] = recipe

        if not matches:
            return {
                "matches": [],
                "total_found": 0,
                "message": (
                    f"No approved or published recipes in the family cookbook matched '{cleaned_query}'."
                ),
            }

        return {
            "matches": [summarize_recipe_for_tool(recipe) for recipe in matches],
            "total_found": len(matches),
        }

    @tool
    def get_recipe_details(recipe_id: str) -> dict[str, Any]:
        """Retrieve full ingredients, quantities, cooking steps, and family notes for one recipe.

        Only approved or published recipes belonging to the authenticated user's family can be read.
        Unpublished drafts and recipes from other families are never accessible.

        Args:
            recipe_id: Exact recipe_id returned by search_family_recipes.
        """
        access_context.tool_calls.append("get_recipe_details")
        cleaned_id = (recipe_id or "").strip()
        if not cleaned_id or not authorized_family_ids:
            return {
                "found": False,
                "error": "No approved or published recipe with that ID exists in your family cookbook.",
            }

        recipe = recipes.get_by_id(cleaned_id)
        if recipe is None:
            return {
                "found": False,
                "error": "No approved or published recipe with that ID exists in your family cookbook.",
            }

        # Re-verify family ownership, active membership, and publication status on every call.
        if (
            recipe.family_id not in authorized_family_ids
            or families.get_membership(recipe.family_id, user_id) is None
            or recipe.status not in PUBLISHED_OR_APPROVED_STATUSES
        ):
            return {
                "found": False,
                "error": "No approved or published recipe with that ID exists in your family cookbook.",
            }

        access_context.retrieved_recipes[recipe.recipe_id] = recipe
        return {
            "found": True,
            "recipe": serialize_recipe_details_for_tool(recipe),
        }

    return [search_family_recipes, get_recipe_details]
