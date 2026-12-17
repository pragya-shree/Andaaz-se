"""Conversational Ask Dadi endpoints under /api/v1/assistant."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import DomainError
from app.core.http_errors import to_http_exception
from app.core.rate_limit import enforce_rate_limit
from app.models.domain import User
from app.modules.assistant.service import AssistantService
from app.modules.auth.dependencies import get_current_user
from app.repositories.sqlalchemy_repos import SQLAlchemyRecipeRepository
from app.schemas.assistant import AskDadiRequest, AskDadiResponse
from app.services.bedrock_service import AssistantResponder, Boto3AskDadiResponder
from sqlalchemy.orm import Session

router = APIRouter(prefix="/assistant", tags=["assistant"])


def get_assistant_responder(
    settings: Settings = Depends(get_settings),
) -> AssistantResponder:
    try:
        return Boto3AskDadiResponder(settings)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


def _get_assistant_service(
    db: Session = Depends(get_db),
    responder: AssistantResponder = Depends(get_assistant_responder),
) -> AssistantService:
    return AssistantService(
        recipes=SQLAlchemyRecipeRepository(db),
        responder=responder,
    )


def _enforce_assistant_rate_limit(
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> None:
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
        "and generates a warm, grounded answer via Amazon Bedrock without fabricating measurements or memories."
    ),
)
def ask_dadi(
    payload: AskDadiRequest,
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(_enforce_assistant_rate_limit),
    service: AssistantService = Depends(_get_assistant_service),
) -> AskDadiResponse:
    try:
        return service.ask_dadi(current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc
