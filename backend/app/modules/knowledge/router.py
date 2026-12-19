"""API endpoints for Missing Memory Detector analysis and follow-up Q&A."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import DomainError
from app.core.http_errors import to_http_exception
from app.core.rate_limit import enforce_rate_limit
from app.models.domain import User
from app.modules.auth.dependencies import get_current_user
from app.modules.knowledge.service import KnowledgeService
from app.repositories.sqlalchemy_repos import (
    SQLAlchemyFamilyRepository,
    SQLAlchemyRecipeRepository,
)
from app.schemas.knowledge import (
    KnowledgeAnalysisResponse,
    KnowledgeQuestionAnswerRequest,
    KnowledgeQuestionDeclineRequest,
    KnowledgeQuestionResponse,
)
from app.services.bedrock_service import Boto3MissingMemoryAnalyzer, MissingMemoryAnalyzer

router = APIRouter(tags=["knowledge"])


def _get_optional_analyzer(
    settings: Settings = Depends(get_settings),
) -> MissingMemoryAnalyzer | None:
    if not settings.bedrock_is_configured:
        return None
    return Boto3MissingMemoryAnalyzer(settings)


def _get_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    analyzer: MissingMemoryAnalyzer | None = Depends(_get_optional_analyzer),
) -> KnowledgeService:
    return KnowledgeService(
        families=SQLAlchemyFamilyRepository(db),
        recipes=SQLAlchemyRecipeRepository(db),
        analyzer=analyzer,
        settings=settings,
        db=db,
    )


def _enforce_analysis_rate_limit(
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> None:
    if settings.bedrock_is_configured:
        enforce_rate_limit(
            scope="bedrock_knowledge",
            subject_key=f"user:{current_user.user_id}",
            limit=settings.rate_limit_bedrock_per_minute,
            window_seconds=60,
            settings=settings,
            db=db,
        )


@router.post(
    "/recipes/{recipe_id}/knowledge-analysis",
    response_model=KnowledgeAnalysisResponse,
)
def analyze_recipe_knowledge(
    recipe_id: str,
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(_enforce_analysis_rate_limit),
    service: KnowledgeService = Depends(_get_service),
) -> KnowledgeAnalysisResponse:
    try:
        return service.analyze_recipe(recipe_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/recipes/{recipe_id}/knowledge-questions",
    response_model=list[KnowledgeQuestionResponse],
)
def list_knowledge_questions(
    recipe_id: str,
    current_user: User = Depends(get_current_user),
    service: KnowledgeService = Depends(_get_service),
) -> list[KnowledgeQuestionResponse]:
    try:
        return service.list_questions(recipe_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/knowledge-questions/{question_id}/answer",
    response_model=KnowledgeQuestionResponse,
)
def answer_knowledge_question(
    question_id: str,
    payload: KnowledgeQuestionAnswerRequest,
    current_user: User = Depends(get_current_user),
    service: KnowledgeService = Depends(_get_service),
) -> KnowledgeQuestionResponse:
    try:
        return service.answer_question(question_id, current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/knowledge-questions/{question_id}/decline",
    response_model=KnowledgeQuestionResponse,
)
def decline_knowledge_question(
    question_id: str,
    payload: KnowledgeQuestionDeclineRequest,
    current_user: User = Depends(get_current_user),
    service: KnowledgeService = Depends(_get_service),
) -> KnowledgeQuestionResponse:
    try:
        return service.decline_question(question_id, current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc
