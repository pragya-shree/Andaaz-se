"""Recipe CRUD and workflow API endpoints under /api/v1/recipes."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import DomainError
from app.core.http_errors import to_http_exception
from app.models.domain import CookbackAttempt, Recipe, User
from app.models.enums import RecipeStatus, RecipeTransferStatus, ReviewStatus
from app.modules.auth.dependencies import get_current_user
from app.modules.recipes.service import RecipeService
from app.repositories.sqlalchemy_repos import (
    SQLAlchemyAudioRepository,
    SQLAlchemyFamilyRepository,
    SQLAlchemyRecipeRepository,
)
from app.services.s3_storage import Boto3S3AudioStorage, S3AudioStorage
from app.schemas.recipe import (
    IngredientResponse,
    RecipeCreateRequest,
    RecipeInstructionResponse,
    RecipeListResponse,
    RecipeResponse,
    RecipeTransitionRequest,
    RecipeUpdateRequest,
)

router = APIRouter(prefix="/recipes", tags=["recipes"])


def get_optional_s3_storage(
    settings: Settings = Depends(get_settings),
) -> S3AudioStorage | None:
    if not settings.s3_audio_enabled:
        return None
    return Boto3S3AudioStorage(settings)


def _get_recipe_service(
    db: Session = Depends(get_db),
    storage: S3AudioStorage | None = Depends(get_optional_s3_storage),
) -> RecipeService:
    return RecipeService(
        families=SQLAlchemyFamilyRepository(db),
        recipes=SQLAlchemyRecipeRepository(db),
        db=db,
        audio_repo=SQLAlchemyAudioRepository(db),
        storage=storage,
    )


def _derive_transfer_status(db: Session, recipe_id: str) -> RecipeTransferStatus:
    attempts = (
        db.query(CookbackAttempt.review_status)
        .filter(CookbackAttempt.recipe_id == recipe_id)
        .all()
    )
    if not attempts:
        return RecipeTransferStatus.PRESERVED
    if any(row[0] == ReviewStatus.APPROVED for row in attempts):
        return RecipeTransferStatus.FAMILY_VERIFIED
    return RecipeTransferStatus.RECREATED


def _to_recipe_response(recipe: Recipe, db: Session | None = None) -> RecipeResponse:
    transfer_status = (
        _derive_transfer_status(db, recipe.recipe_id)
        if db is not None
        else RecipeTransferStatus.PRESERVED
    )
    return RecipeResponse(
        recipe_id=recipe.recipe_id,
        family_id=recipe.family_id,
        contributor_id=recipe.contributor_id,
        contributor_name=recipe.contributor.name if recipe.contributor else None,
        title=recipe.title,
        description=recipe.description,
        category=recipe.category,
        preparation_time=recipe.preparation_time,
        servings=recipe.servings,
        original_language=recipe.original_language,
        original_transcript=recipe.original_transcript,
        audio_reference=recipe.audio_reference,
        family_story=recipe.family_story,
        status=recipe.status,
        transfer_status=transfer_status,
        created_at=recipe.created_at,
        updated_at=recipe.updated_at,
        ingredients=[
            IngredientResponse.model_validate(item) for item in recipe.ingredients
        ],
        instructions=[
            RecipeInstructionResponse.model_validate(step) for step in recipe.instructions
        ],
    )


@router.post(
    "",
    response_model=RecipeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a recipe draft",
    description=(
        "Creates a new recipe in DRAFT status within a family the authenticated user belongs to. "
        "Preserves spoken ingredient phrases and approximate quantities (e.g., 'thoda sa', 'andaaz se'). "
        "Requires development authentication and active family membership."
    ),
)
def create_recipe(
    payload: RecipeCreateRequest,
    current_user: User = Depends(get_current_user),
    service: RecipeService = Depends(_get_recipe_service),
) -> RecipeResponse:
    try:
        recipe = service.create_recipe(current_user, payload)
        return _to_recipe_response(recipe)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "",
    response_model=RecipeListResponse,
    summary="List accessible family recipes",
    description=(
        "Lists recipes across the authenticated user's families (or a specific family_id), "
        "with category, status, title search, and pagination filters. "
        "Unpublished drafts are visible only to their contributor or the family OWNER."
    ),
)
def list_recipes(
    family_id: str | None = Query(default=None, min_length=1),
    category: str | None = Query(default=None, max_length=80),
    status_filter: RecipeStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    service: RecipeService = Depends(_get_recipe_service),
) -> RecipeListResponse:
    try:
        items, total = service.list_recipes(
            user=current_user,
            family_id=family_id,
            category=category,
            status=status_filter,
            search=search,
            limit=limit,
            offset=offset,
        )
        return RecipeListResponse(
            items=[_to_recipe_response(item, db=service._db) for item in items],
            total=total,
            limit=limit,
            offset=offset,
        )
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/{recipe_id}",
    response_model=RecipeResponse,
    summary="Get full recipe details",
    description=(
        "Retrieves a recipe with contributor metadata, ingredients, and ordered instructions. "
        "Non-members receive 404 to prevent leaking cross-family recipe existence; unpublished "
        "drafts return 403 to non-owner family members who did not contribute them."
    ),
)
def get_recipe(
    recipe_id: str,
    current_user: User = Depends(get_current_user),
    service: RecipeService = Depends(_get_recipe_service),
) -> RecipeResponse:
    try:
        recipe = service.get_recipe(recipe_id, current_user)
        return _to_recipe_response(recipe, db=service._db)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.patch(
    "/{recipe_id}",
    response_model=RecipeResponse,
    summary="Update recipe details and nested items",
    description=(
        "Updates recipe fields and atomically replaces nested ingredients or instructions when provided. "
        "Contributors can edit their own DRAFT/FAILED recipes; family OWNERs can manage any recipe in the family. "
        "Cannot modify family_id, contributor_id, or workflow status directly."
    ),
)
def update_recipe(
    recipe_id: str,
    payload: RecipeUpdateRequest,
    current_user: User = Depends(get_current_user),
    service: RecipeService = Depends(_get_recipe_service),
) -> RecipeResponse:
    try:
        recipe = service.update_recipe(recipe_id, current_user, payload)
        return _to_recipe_response(recipe, db=service._db)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/{recipe_id}/transition",
    response_model=RecipeResponse,
    summary="Transition recipe workflow status",
    description=(
        "Transitions a recipe's status according to ALLOWED_RECIPE_STATUS_TRANSITIONS "
        "(e.g., DRAFT -> APPROVED -> PUBLISHED). Returns 409 Conflict for invalid transitions. "
        "Only the family OWNER can approve, publish, or unpublish recipes."
    ),
)
def transition_recipe_status(
    recipe_id: str,
    payload: RecipeTransitionRequest,
    current_user: User = Depends(get_current_user),
    service: RecipeService = Depends(_get_recipe_service),
) -> RecipeResponse:
    try:
        recipe = service.transition_recipe(recipe_id, current_user, payload)
        return _to_recipe_response(recipe, db=service._db)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.delete(
    "/{recipe_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a recipe",
    description=(
        "Deletes a recipe and its nested ingredients/instructions. "
        "Family OWNERs may delete any family recipe; contributors may delete only their own DRAFT/FAILED recipes."
    ),
)
def delete_recipe(
    recipe_id: str,
    current_user: User = Depends(get_current_user),
    service: RecipeService = Depends(_get_recipe_service),
) -> Response:
    try:
        service.delete_recipe(recipe_id, current_user)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except DomainError as exc:
        raise to_http_exception(exc) from exc
