"""Conversational Ask Dadi endpoints under /api/v1/assistant."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import DomainError
from app.core.http_errors import to_http_exception
from app.core.rate_limit import enforce_rate_limit
from app.models.domain import User
from app.modules.assistant.service import AssistantService, StrandsAssistantService
from app.modules.auth.dependencies import get_current_user
from app.repositories.sqlalchemy_repos import (
    SQLAlchemyFamilyRepository,
    SQLAlchemyRecipeRepository,
)
from app.schemas.assistant import AskDadiRequest, AskDadiResponse
from app.services.bedrock_service import AssistantResponder, Boto3AskDadiResponder
from app.services.strands_service import AskDadiStrandsService, StrandsAskDadiRunner

router = APIRouter(prefix="/assistant", tags=["assistant"])


def get_assistant_responder(
    settings: Settings = Depends(get_settings),
) -> AssistantResponder:
    """Return the legacy Bedrock responder when STRANDS_ENABLED=false."""
    try:
        return Boto3AskDadiResponder(settings)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


def get_strands_runner(
    settings: Settings = Depends(get_settings),
) -> StrandsAskDadiRunner:
    """Return the Strands + Gemini Ask Dadi runner when STRANDS_ENABLED=true."""
    try:
        return AskDadiStrandsService(settings)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


def _resolve_override_or_build(
    request: Request,
    dep_fn,
    settings: Settings,
):
    override = request.app.dependency_overrides.get(dep_fn)
    if override is not None:
        return override()
    return dep_fn(settings=settings)


def _enforce_assistant_rate_limit(
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> None:
    if settings.strands_enabled:
        enforce_rate_limit(
            scope="gemini_assistant",
            subject_key=f"user:{current_user.user_id}",
            limit=settings.rate_limit_gemini_per_minute,
            window_seconds=60,
            settings=settings,
            db=db,
        )
        enforce_rate_limit(
            scope="gemini_daily",
            subject_key=f"user:{current_user.user_id}",
            limit=settings.gemini_daily_quota_per_user,
            window_seconds=86400,
            settings=settings,
            db=db,
        )
        return

    enforce_rate_limit(
        scope="bedrock_assistant",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.rate_limit_bedrock_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    enforce_rate_limit(
        scope="bedrock_daily",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.bedrock_daily_quota_per_user,
        window_seconds=86400,
        settings=settings,
        db=db,
    )


@router.post(
    "/ask",
    response_model=AskDadiResponse,
    summary="Ask Dadi a question grounded strictly in approved/published family recipes",
    description=(
        "Retrieves matching APPROVED/PUBLISHED recipes belonging to the authenticated user's families "
        "and generates a warm, grounded answer without fabricating measurements or memories. "
        "Uses open-source AWS Strands Agents with Google Gemini when STRANDS_ENABLED=true, "
        "or the existing Bedrock responder when STRANDS_ENABLED=false."
    ),
)
def ask_dadi(
    request: Request,
    payload: AskDadiRequest,
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(_enforce_assistant_rate_limit),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> AskDadiResponse:
    try:
        if settings.strands_enabled:
            runner: StrandsAskDadiRunner = _resolve_override_or_build(
                request, get_strands_runner, settings
            )
            strands_service = StrandsAssistantService(
                families=SQLAlchemyFamilyRepository(db),
                recipes=SQLAlchemyRecipeRepository(db),
                runner=runner,
            )
            return strands_service.ask_dadi(current_user, payload)

        responder: AssistantResponder = _resolve_override_or_build(
            request, get_assistant_responder, settings
        )
        service = AssistantService(
            recipes=SQLAlchemyRecipeRepository(db),
            responder=responder,
        )
        return service.ask_dadi(current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc
