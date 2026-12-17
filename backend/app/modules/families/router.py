"""Family API endpoints under /api/v1/families."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import DomainError
from app.core.http_errors import to_http_exception
from app.models.domain import User
from app.modules.auth.dependencies import get_current_user
from app.modules.families.service import FamilyService
from app.repositories.sqlalchemy_repos import SQLAlchemyFamilyRepository
from app.schemas.family import (
    FamilyCreateRequest,
    FamilyMemberDetailResponse,
    FamilyMembershipResponse,
    FamilyResponse,
    FamilyUpdate,
)

router = APIRouter(prefix="/families", tags=["families"])


def _get_family_service(db: Session = Depends(get_db)) -> FamilyService:
    return FamilyService(SQLAlchemyFamilyRepository(db), db)


@router.post(
    "",
    response_model=FamilyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new family space",
    description=(
        "Creates a private family cookbook space and automatically registers "
        "the authenticated user as its OWNER. Requires development authentication."
    ),
)
def create_family(
    payload: FamilyCreateRequest,
    current_user: User = Depends(get_current_user),
    service: FamilyService = Depends(_get_family_service),
) -> FamilyResponse:
    family = service.create_family(current_user, payload)
    return FamilyResponse.model_validate(family)


@router.get(
    "",
    response_model=list[FamilyResponse],
    summary="List families for the authenticated user",
    description="Returns all families where the authenticated user holds a membership.",
)
def list_my_families(
    current_user: User = Depends(get_current_user),
    service: FamilyService = Depends(_get_family_service),
) -> list[FamilyResponse]:
    families = service.list_user_families(current_user)
    return [FamilyResponse.model_validate(item) for item in families]


@router.get(
    "/{family_id}",
    response_model=FamilyResponse,
    summary="Get family details",
    description="Requires the authenticated user to be a member (OWNER or MEMBER) of the family.",
)
def get_family(
    family_id: str,
    current_user: User = Depends(get_current_user),
    service: FamilyService = Depends(_get_family_service),
) -> FamilyResponse:
    try:
        family = service.get_family(family_id, current_user)
        return FamilyResponse.model_validate(family)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.patch(
    "/{family_id}",
    response_model=FamilyResponse,
    summary="Update family details (Owner only)",
    description="Allows the family OWNER to rename the family or toggle owner approval requirements.",
)
def update_family(
    family_id: str,
    payload: FamilyUpdate,
    current_user: User = Depends(get_current_user),
    service: FamilyService = Depends(_get_family_service),
) -> FamilyResponse:
    try:
        family = service.update_family(family_id, current_user, payload)
        return FamilyResponse.model_validate(family)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/{family_id}/members",
    response_model=list[FamilyMemberDetailResponse],
    summary="List family members",
    description="Returns all members and roles for a family. Requires active family membership.",
)
def list_family_members(
    family_id: str,
    current_user: User = Depends(get_current_user),
    service: FamilyService = Depends(_get_family_service),
) -> list[FamilyMemberDetailResponse]:
    try:
        memberships = service.list_members(family_id, current_user)
        return [
            FamilyMemberDetailResponse(
                membership_id=m.membership_id,
                family_id=m.family_id,
                user_id=m.user_id,
                role=m.role,
                relation=m.relation,
                joined_at=m.joined_at,
                user_name=m.user.name,
                user_email=m.user.email,
            )
            for m in memberships
        ]
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/{family_id}/membership",
    response_model=FamilyMembershipResponse,
    summary="Get authenticated user's family membership",
    description="Returns the current user's role and membership record for the specified family.",
)
def get_my_membership(
    family_id: str,
    current_user: User = Depends(get_current_user),
    service: FamilyService = Depends(_get_family_service),
) -> FamilyMembershipResponse:
    try:
        membership = service.get_my_membership(family_id, current_user)
        return FamilyMembershipResponse.model_validate(membership)
    except DomainError as exc:
        raise to_http_exception(exc) from exc
