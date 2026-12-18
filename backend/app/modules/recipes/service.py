"""Domain business logic for family-scoped recipes and lifecycle transitions."""

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, PermissionDeniedError
from app.models.domain import (
    FamilyMembership,
    Ingredient,
    Recipe,
    RecipeInstruction,
    User,
)
from app.models.enums import (
    FamilyRole,
    RecipeStatus,
    can_transition_recipe_status,
)
from app.repositories.interfaces import (
    AudioRepository,
    FamilyRepository,
    RecipeRepository,
)
from app.schemas.recipe import (
    RecipeCreateRequest,
    RecipeTransitionRequest,
    RecipeUpdateRequest,
)
from app.services.s3_storage import S3AudioStorage

_OWNER_WORKFLOW_STATUSES = frozenset({RecipeStatus.APPROVED, RecipeStatus.PUBLISHED})
_CONTRIBUTOR_EDITABLE_STATUSES = frozenset({RecipeStatus.DRAFT, RecipeStatus.FAILED})
_MEMBER_VISIBLE_STATUSES = frozenset({RecipeStatus.APPROVED, RecipeStatus.PUBLISHED})


class RecipeService:
    def __init__(
        self,
        families: FamilyRepository,
        recipes: RecipeRepository,
        db: Session,
        audio_repo: AudioRepository | None = None,
        storage: S3AudioStorage | None = None,
    ) -> None:
        self._families = families
        self._recipes = recipes
        self._db = db
        self._audio = audio_repo
        self._storage = storage

    def _require_family_membership(self, family_id: str, user: User) -> FamilyMembership:
        family = self._families.get_by_id(family_id)
        if family is None:
            raise NotFoundError("Family not found.")
        membership = self._families.get_membership(family_id, user.user_id)
        if membership is None:
            raise PermissionDeniedError("You are not a member of this family.")
        return membership

    def _get_accessible_recipe(
        self, recipe_id: str, user: User
    ) -> tuple[Recipe, FamilyMembership]:
        recipe = self._recipes.get_by_id(recipe_id)
        if recipe is None:
            raise NotFoundError("Recipe not found.")
        membership = self._families.get_membership(recipe.family_id, user.user_id)
        if membership is None:
            # Return 404 to avoid leaking existence of recipes in other families.
            raise NotFoundError("Recipe not found.")
        return recipe, membership

    def create_recipe(self, user: User, payload: RecipeCreateRequest) -> Recipe:
        self._require_family_membership(payload.family_id, user)

        recipe = Recipe(
            family_id=payload.family_id,
            contributor_id=user.user_id,
            title=payload.title.strip(),
            description=payload.description,
            category=(payload.category.strip() or None) if payload.category else None,
            preparation_time=payload.preparation_time,
            servings=payload.servings,
            original_language=payload.original_language.strip(),
            original_transcript=payload.original_transcript,
            audio_reference=None,
            family_story=payload.family_story,
            status=RecipeStatus.DRAFT,
            ingredients=[
                Ingredient(
                    name=item.name.strip(),
                    quantity=item.quantity,
                    original_phrase=item.original_phrase,
                    certainty=item.certainty,
                    display_order=item.display_order,
                )
                for item in payload.ingredients
            ],
            instructions=[
                RecipeInstruction(
                    step_number=step.step_number,
                    instruction=step.instruction.strip(),
                )
                for step in payload.instructions
            ],
        )

        try:
            self._recipes.add(recipe)
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise

        created = self._recipes.get_by_id(recipe.recipe_id)
        if created is None:
            raise NotFoundError("Recipe not found after creation.")
        return created

    def list_recipes(
        self,
        user: User,
        family_id: str | None = None,
        category: str | None = None,
        status: RecipeStatus | None = None,
        search: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Recipe], int]:
        if family_id is not None:
            self._require_family_membership(family_id, user)

        return self._recipes.list_accessible(
            user_id=user.user_id,
            family_id=family_id,
            category=category,
            status=status,
            search=search,
            limit=limit,
            offset=offset,
        )

    def get_recipe(self, recipe_id: str, user: User) -> Recipe:
        recipe, membership = self._get_accessible_recipe(recipe_id, user)
        if (
            recipe.status not in _MEMBER_VISIBLE_STATUSES
            and membership.role != FamilyRole.OWNER
            and recipe.contributor_id != user.user_id
        ):
            raise PermissionDeniedError(
                "You do not have permission to view this unpublished recipe."
            )
        return recipe

    def update_recipe(
        self, recipe_id: str, user: User, payload: RecipeUpdateRequest
    ) -> Recipe:
        recipe, membership = self._get_accessible_recipe(recipe_id, user)

        if membership.role != FamilyRole.OWNER:
            if recipe.contributor_id != user.user_id:
                raise PermissionDeniedError("You can only edit your own draft recipes.")
            if recipe.status not in _CONTRIBUTOR_EDITABLE_STATUSES:
                raise PermissionDeniedError(
                    "Contributors can only edit recipes in DRAFT or FAILED status."
                )

        try:
            fields_set = payload.model_fields_set
            if "title" in fields_set and payload.title is not None:
                recipe.title = payload.title.strip()
            if "description" in fields_set:
                recipe.description = payload.description
            if "category" in fields_set:
                recipe.category = (payload.category.strip() or None) if payload.category else None
            if "preparation_time" in fields_set:
                recipe.preparation_time = payload.preparation_time
            if "servings" in fields_set:
                recipe.servings = payload.servings
            if "original_language" in fields_set and payload.original_language is not None:
                recipe.original_language = payload.original_language.strip()
            if "family_story" in fields_set:
                recipe.family_story = payload.family_story

            if payload.ingredients is not None:
                recipe.ingredients.clear()
                self._db.flush()
                for item in payload.ingredients:
                    recipe.ingredients.append(
                        Ingredient(
                            name=item.name.strip(),
                            quantity=item.quantity,
                            original_phrase=item.original_phrase,
                            certainty=item.certainty,
                            display_order=item.display_order,
                        )
                    )

            if payload.instructions is not None:
                recipe.instructions.clear()
                self._db.flush()
                for step in payload.instructions:
                    recipe.instructions.append(
                        RecipeInstruction(
                            step_number=step.step_number,
                            instruction=step.instruction.strip(),
                        )
                    )

            self._recipes.update(recipe)
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise

        updated = self._recipes.get_by_id(recipe.recipe_id)
        if updated is None:
            raise NotFoundError("Recipe not found after update.")
        return updated

    def transition_recipe(
        self, recipe_id: str, user: User, payload: RecipeTransitionRequest
    ) -> Recipe:
        recipe, membership = self._get_accessible_recipe(recipe_id, user)
        target = payload.target_status

        if target == recipe.status:
            raise ConflictError(f"Recipe is already in {recipe.status.value} status.")

        if not can_transition_recipe_status(recipe.status, target):
            raise ConflictError(
                f"Invalid recipe status transition from {recipe.status.value} to {target.value}."
            )

        requires_owner = (
            target in _OWNER_WORKFLOW_STATUSES
            or recipe.status in _OWNER_WORKFLOW_STATUSES
        )
        if requires_owner:
            if membership.role != FamilyRole.OWNER:
                raise PermissionDeniedError(
                    "Only the family owner can approve, publish, or unpublish recipes."
                )
        elif membership.role != FamilyRole.OWNER and recipe.contributor_id != user.user_id:
            raise PermissionDeniedError(
                "Only the contributor or family owner can update this recipe's workflow status."
            )

        try:
            recipe.status = target
            self._recipes.update(recipe)
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise

        updated = self._recipes.get_by_id(recipe.recipe_id)
        if updated is None:
            raise NotFoundError("Recipe not found after transition.")
        return updated

    def delete_recipe(self, recipe_id: str, user: User) -> None:
        recipe, membership = self._get_accessible_recipe(recipe_id, user)

        if membership.role != FamilyRole.OWNER:
            if recipe.contributor_id != user.user_id:
                raise PermissionDeniedError("You can only delete your own draft recipes.")
            if recipe.status not in _CONTRIBUTOR_EDITABLE_STATUSES:
                raise PermissionDeniedError(
                    "Only the family owner can delete approved or published recipes."
                )

        attached_recordings = (
            self._audio.list_by_recipe_id(recipe.recipe_id)
            if self._audio is not None
            else []
        )

        try:
            deleted = self._recipes.delete(recipe.recipe_id)
            if not deleted:
                raise NotFoundError("Recipe not found.")
            self._db.commit()
        except Exception:
            self._db.rollback()
            raise

        # Clean up audio objects only when no other recipe or recording still references them.
        if self._audio is not None and attached_recordings:
            for recording in attached_recordings:
                audio_ref = f"audio://{recording.audio_id}"
                still_used_by_recipe = (
                    self._recipes.count_audio_reference_uses(audio_ref) > 0
                )
                other_recordings = self._audio.count_other_recordings_for_key(
                    recording.object_key, recording.audio_id
                )
                if still_used_by_recipe or other_recordings > 0:
                    continue
                if self._storage is not None:
                    try:
                        self._storage.delete_object(recording.object_key)
                    except Exception:
                        # Keep DB recording if S3 deletion failed transiently so it can be retried.
                        continue
                try:
                    self._audio.delete(recording.audio_id)
                    self._db.commit()
                except Exception:
                    self._db.rollback()
