"""User profile API endpoints under /api/v1/users."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.domain import User
from app.modules.auth.dependencies import get_current_user
from app.modules.users.service import UserService
from app.repositories.sqlalchemy_repos import SQLAlchemyUserRepository
from app.schemas.user import UserResponse, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


def _get_user_service(db: Session = Depends(get_db)) -> UserService:
    return UserService(SQLAlchemyUserRepository(db), db)


@router.patch(
    "/me",
    response_model=UserResponse,
    summary="Update authenticated user's profile",
    description=(
        "Updates the authenticated user's editable profile fields (name and preferred_language). "
        "Protected fields such as email, cognito_sub, roles, and memberships cannot be modified."
    ),
)
def update_my_profile(
    payload: UserUpdate,
    current_user: User = Depends(get_current_user),
    service: UserService = Depends(_get_user_service),
) -> UserResponse:
    updated = service.update_profile(current_user, payload)
    return UserResponse.model_validate(updated)
