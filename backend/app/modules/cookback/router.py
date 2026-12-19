"""API endpoints for Recipe Debugger, Cookback Attempts, and Context Adaptations."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import DomainError
from app.core.http_errors import to_http_exception
from app.core.rate_limit import enforce_rate_limit
from app.models.domain import User
from app.modules.auth.dependencies import get_current_user
from app.modules.cookback.service import CookbackService
from app.repositories.sqlalchemy_repos import (
    SQLAlchemyFamilyRepository,
    SQLAlchemyRecipeRepository,
)
from app.schemas.cookback import (
    AdaptationCreateRequest,
    AdaptationResponse,
    CookbackAttemptCreateRequest,
    CookbackAttemptResponse,
    CookbackReviewRequest,
)
from app.services.bedrock_service import (
    Boto3AdaptationGenerator,
    Boto3RecipeDebugger,
    RecipeDebuggerAI,
)

router = APIRouter(tags=["cookback"])


def _get_optional_debugger(
    settings: Settings = Depends(get_settings),
) -> RecipeDebuggerAI | None:
    if not settings.bedrock_is_configured:
        return None
    return Boto3RecipeDebugger(settings)


def _get_optional_adaptation_ai(
    settings: Settings = Depends(get_settings),
) -> Boto3AdaptationGenerator | None:
    if not settings.bedrock_is_configured:
        return None
    return Boto3AdaptationGenerator(settings)


def _get_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    debugger: RecipeDebuggerAI | None = Depends(_get_optional_debugger),
    adaptation_ai: Boto3AdaptationGenerator | None = Depends(_get_optional_adaptation_ai),
) -> CookbackService:
    return CookbackService(
        families=SQLAlchemyFamilyRepository(db),
        recipes=SQLAlchemyRecipeRepository(db),
        debugger=debugger,
        adaptation_ai=adaptation_ai,
        settings=settings,
        db=db,
    )


def _enforce_debug_rate_limit(
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> None:
    if settings.bedrock_is_configured:
        enforce_rate_limit(
            scope="bedrock_debug",
            subject_key=f"user:{current_user.user_id}",
            limit=settings.rate_limit_bedrock_per_minute,
            window_seconds=60,
            settings=settings,
            db=db,
        )


@router.post(
    "/recipes/{recipe_id}/cookback",
    response_model=CookbackAttemptResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_cookback_attempt(
    recipe_id: str,
    payload: CookbackAttemptCreateRequest,
    current_user: User = Depends(get_current_user),
    service: CookbackService = Depends(_get_service),
) -> CookbackAttemptResponse:
    try:
        return service.create_attempt(recipe_id, current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/recipes/{recipe_id}/cookback",
    response_model=list[CookbackAttemptResponse],
)
def list_cookback_attempts(
    recipe_id: str,
    current_user: User = Depends(get_current_user),
    service: CookbackService = Depends(_get_service),
) -> list[CookbackAttemptResponse]:
    try:
        return service.list_attempts(recipe_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/cookback/{attempt_id}/debug",
    response_model=CookbackAttemptResponse,
)
def debug_cookback_attempt(
    attempt_id: str,
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(_enforce_debug_rate_limit),
    service: CookbackService = Depends(_get_service),
) -> CookbackAttemptResponse:
    try:
        return service.debug_attempt(attempt_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/cookback/{attempt_id}/review",
    response_model=CookbackAttemptResponse,
)
def review_cookback_attempt(
    attempt_id: str,
    payload: CookbackReviewRequest,
    current_user: User = Depends(get_current_user),
    service: CookbackService = Depends(_get_service),
) -> CookbackAttemptResponse:
    try:
        return service.review_attempt(attempt_id, current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/recipes/{recipe_id}/adaptations",
    response_model=AdaptationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_recipe_adaptation(
    recipe_id: str,
    payload: AdaptationCreateRequest,
    current_user: User = Depends(get_current_user),
    service: CookbackService = Depends(_get_service),
) -> AdaptationResponse:
    try:
        return service.create_adaptation(recipe_id, current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/recipes/{recipe_id}/adaptations",
    response_model=list[AdaptationResponse],
)
def list_recipe_adaptations(
    recipe_id: str,
    current_user: User = Depends(get_current_user),
    service: CookbackService = Depends(_get_service),
) -> list[AdaptationResponse]:
    try:
        return service.list_adaptations(recipe_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc
