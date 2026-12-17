"""Authentication endpoints: current user identity and gated dev bootstrap."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.rate_limit import enforce_rate_limit, extract_client_ip
from app.models.domain import Family, FamilyMembership, User
from app.models.enums import FamilyRole
from app.modules.auth.dependencies import get_current_user
from app.repositories.sqlalchemy_repos import (
    SQLAlchemyFamilyRepository,
    SQLAlchemyUserRepository,
)
from app.schemas.family import FamilyResponse
from app.schemas.user import UserResponse

router = APIRouter(prefix="/auth", tags=["auth"])

_DEV_DEMO_EMAIL = "kamla.mehta@example.com"
_DEV_DEMO_NAME = "Kamla Mehta (Dadi)"
_DEV_DEMO_LANGUAGE = "Hindi"
_DEV_DEMO_FAMILY_NAME = "Mehta Parivaar Kitchen"
_DEV_DEMO_RELATION = "Grandmother"


class DevBootstrapResponse(BaseModel):
    user: UserResponse
    families: list[FamilyResponse]
    auth_mode: str = "development-header"
    dev_auth_header: str = "X-Dev-User-Id"


class AuthMeResponse(BaseModel):
    user: UserResponse
    auth_mode: str


@router.get(
    "/me",
    response_model=AuthMeResponse,
    summary="Get authenticated user profile",
    description="Returns the persisted application user resolved from Cognito JWT or dev auth.",
)
def read_current_user(
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    enforce_rate_limit(
        scope="auth_me",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.rate_limit_auth_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    mode = "cognito" if current_user.cognito_sub else (
        "development" if settings.dev_auth_allowed else "cognito"
    )
    return AuthMeResponse(
        user=UserResponse.model_validate(current_user),
        auth_mode=mode,
    )


@router.post(
    "/dev-bootstrap",
    response_model=DevBootstrapResponse,
    summary="Bootstrap fixed local development user (development only)",
    description=(
        "Finds or creates a single fixed local demo user and initial family space when "
        "APP_ENV=development and enable_dev_auth=True. Disabled outside development."
    ),
)
def bootstrap_dev_user(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DevBootstrapResponse:
    if not settings.dev_auth_allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Development bootstrap is disabled outside development environments.",
        )

    enforce_rate_limit(
        scope="auth_dev_bootstrap",
        subject_key=f"ip:{extract_client_ip(request)}",
        limit=settings.rate_limit_auth_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )

    user_repo = SQLAlchemyUserRepository(db)
    family_repo = SQLAlchemyFamilyRepository(db)

    user = user_repo.get_by_email(_DEV_DEMO_EMAIL)
    created_new_user = False
    if user is None:
        user = User(
            name=_DEV_DEMO_NAME,
            email=_DEV_DEMO_EMAIL,
            preferred_language=_DEV_DEMO_LANGUAGE,
        )
        user_repo.add(user)
        created_new_user = True

    families = family_repo.list_for_user(user.user_id)
    if not families:
        family = Family(
            family_name=_DEV_DEMO_FAMILY_NAME,
            owner_id=user.user_id,
            require_owner_approval=True,
        )
        family_repo.add(family)
        membership = FamilyMembership(
            family_id=family.family_id,
            user_id=user.user_id,
            role=FamilyRole.OWNER,
            relation=_DEV_DEMO_RELATION,
        )
        family_repo.add_membership(membership)
        db.commit()
        db.refresh(user)
        db.refresh(family)
        families = [family]
    elif created_new_user:
        db.commit()
        db.refresh(user)

    return DevBootstrapResponse(
        user=UserResponse.model_validate(user),
        families=[FamilyResponse.model_validate(item) for item in families],
    )
