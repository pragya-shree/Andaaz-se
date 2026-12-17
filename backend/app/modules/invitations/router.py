"""Invitation API endpoints under /api/v1/families/{family_id}/invitations."""

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import DomainError
from app.core.http_errors import to_http_exception
from app.core.rate_limit import enforce_rate_limit, extract_client_ip
from app.models.domain import User
from app.modules.auth.dependencies import get_current_user
from app.modules.invitations.service import InvitationService
from app.repositories.sqlalchemy_repos import (
    SQLAlchemyFamilyRepository,
    SQLAlchemyInvitationRepository,
)
from app.schemas.family import (
    FamilyMembershipResponse,
    InvitationAcceptRequest,
    InvitationCreatedResponse,
    InvitationCreateRequest,
    InvitationResponse,
    InvitationValidateRequest,
    InvitationValidateResponse,
)

router = APIRouter(
    prefix="/families/{family_id}/invitations",
    tags=["invitations"],
)
global_invitations_router = APIRouter(
    prefix="/invitations",
    tags=["invitations"],
)


def _get_invitation_service(db: Session = Depends(get_db)) -> InvitationService:
    return InvitationService(
        families=SQLAlchemyFamilyRepository(db),
        invitations=SQLAlchemyInvitationRepository(db),
        db=db,
    )


@router.post(
    "",
    response_model=InvitationCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a family invitation (Owner only)",
    description=(
        "Generates a cryptographically random invitation code and URL-safe token, "
        "stores only their SHA-256 hashes, and returns the raw secrets once upon creation. "
        "Lifecycle: PENDING -> APPROVED (when owner approval is required) -> ACCEPTED. "
        "Requires OWNER role."
    ),
)
def create_invitation(
    family_id: str,
    payload: InvitationCreateRequest,
    current_user: User = Depends(get_current_user),
    service: InvitationService = Depends(_get_invitation_service),
) -> InvitationCreatedResponse:
    try:
        invitation, raw_code, raw_token = service.create_invitation(
            family_id, current_user, payload
        )
        return InvitationCreatedResponse(
            invitation_id=invitation.invitation_id,
            family_id=invitation.family_id,
            expires_at=invitation.expires_at,
            max_uses=invitation.max_uses,
            uses_count=invitation.uses_count,
            status=invitation.status,
            created_by=invitation.created_by,
            created_at=invitation.created_at,
            invitation_code=raw_code,
            invitation_token=raw_token,
        )
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "",
    response_model=list[InvitationResponse],
    summary="List family invitations (Owner only)",
    description="Returns invitation metadata for the family without exposing secret hashes.",
)
def list_invitations(
    family_id: str,
    current_user: User = Depends(get_current_user),
    service: InvitationService = Depends(_get_invitation_service),
) -> list[InvitationResponse]:
    try:
        invitations = service.list_invitations(family_id, current_user)
        return [InvitationResponse.model_validate(item) for item in invitations]
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/validate",
    response_model=InvitationValidateResponse,
    summary="Validate an invitation code or token",
    description=(
        "Verifies an invitation code or token against SHA-256 hashes for the target family, "
        "checking expiry, revocation, usage limits, and whether owner approval is still required. "
        "Validation never grants membership."
    ),
)
def validate_invitation(
    family_id: str,
    payload: InvitationValidateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    service: InvitationService = Depends(_get_invitation_service),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> InvitationValidateResponse:
    enforce_rate_limit(
        scope="invitation_validate",
        subject_key=f"user:{current_user.user_id}:ip:{extract_client_ip(request)}",
        limit=settings.rate_limit_invitation_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    try:
        return service.validate_invitation(
            family_id, current_user, payload.code, payload.token
        )
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/{invitation_id}/approve",
    response_model=InvitationResponse,
    summary="Approve a pending invitation (Owner only)",
    description=(
        "Transitions a PENDING invitation to APPROVED so an authenticated user holding the "
        "secret can accept it when owner approval is enabled."
    ),
)
def approve_invitation(
    family_id: str,
    invitation_id: str,
    current_user: User = Depends(get_current_user),
    service: InvitationService = Depends(_get_invitation_service),
) -> InvitationResponse:
    try:
        invitation = service.approve_invitation(family_id, invitation_id, current_user)
        return InvitationResponse.model_validate(invitation)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/accept",
    response_model=FamilyMembershipResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Accept a family invitation",
    description=(
        "Authenticates the joining user and validates the invitation secret, expiry, usage limit, "
        "status, and family owner-approval policy before creating a MEMBER membership."
    ),
)
def accept_invitation(
    family_id: str,
    payload: InvitationAcceptRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    service: InvitationService = Depends(_get_invitation_service),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> FamilyMembershipResponse:
    enforce_rate_limit(
        scope="invitation_accept",
        subject_key=f"user:{current_user.user_id}:ip:{extract_client_ip(request)}",
        limit=settings.rate_limit_invitation_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    try:
        membership = service.accept_invitation(family_id, current_user, payload)
        return FamilyMembershipResponse.model_validate(membership)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@global_invitations_router.post(
    "/validate",
    response_model=InvitationValidateResponse,
    summary="Validate an invitation code or token without requiring family ID upfront",
)
def validate_invitation_by_secret(
    payload: InvitationValidateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    service: InvitationService = Depends(_get_invitation_service),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> InvitationValidateResponse:
    enforce_rate_limit(
        scope="invitation_validate",
        subject_key=f"user:{current_user.user_id}:ip:{extract_client_ip(request)}",
        limit=settings.rate_limit_invitation_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    try:
        return service.validate_invitation(
            None, current_user, payload.code, payload.token
        )
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@global_invitations_router.post(
    "/accept",
    response_model=FamilyMembershipResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Accept a family invitation by code or token without requiring family ID upfront",
)
def accept_invitation_by_secret(
    payload: InvitationAcceptRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    service: InvitationService = Depends(_get_invitation_service),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> FamilyMembershipResponse:
    enforce_rate_limit(
        scope="invitation_accept",
        subject_key=f"user:{current_user.user_id}:ip:{extract_client_ip(request)}",
        limit=settings.rate_limit_invitation_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    try:
        membership = service.accept_invitation(None, current_user, payload)
        return FamilyMembershipResponse.model_validate(membership)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/{invitation_id}/revoke",
    response_model=InvitationResponse,
    summary="Revoke an invitation (Owner only)",
    description="Marks an unaccepted invitation as REVOKED so it can no longer be used.",
)
def revoke_invitation(
    family_id: str,
    invitation_id: str,
    current_user: User = Depends(get_current_user),
    service: InvitationService = Depends(_get_invitation_service),
) -> InvitationResponse:
    try:
        invitation = service.revoke_invitation(family_id, invitation_id, current_user)
        return InvitationResponse.model_validate(invitation)
    except DomainError as exc:
        raise to_http_exception(exc) from exc
