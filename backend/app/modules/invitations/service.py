"""Domain business logic and cryptographic helpers for family invitations."""

from datetime import timedelta
import hashlib
import hmac
import secrets

from sqlalchemy.orm import Session

from app.core.database import utc_now
from app.core.exceptions import (
    ConflictError,
    InvalidOperationError,
    NotFoundError,
    PermissionDeniedError,
)
from app.models.domain import Family, FamilyMembership, Invitation, User
from app.models.enums import FamilyRole, InvitationStatus
from app.repositories.interfaces import FamilyRepository, InvitationRepository
from app.schemas.family import (
    InvitationAcceptRequest,
    InvitationCreateRequest,
    InvitationValidateResponse,
)

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def hash_secret(raw_secret: str) -> str:
    """Compute a SHA-256 hex digest for an invitation code or token."""
    return hashlib.sha256(raw_secret.encode("utf-8")).hexdigest()


def normalize_invitation_code(raw_code: str) -> str:
    """Normalize user-entered invitation codes consistently before hashing."""
    return raw_code.strip().upper()


def generate_invitation_code() -> str:
    """Generate an 8-character cryptographically random human-readable code."""
    chars = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
    return f"{chars[:4]}-{chars[4:]}"


def generate_invitation_token() -> str:
    """Generate a high-entropy URL-safe invitation token."""
    return secrets.token_urlsafe(32)


class InvitationService:
    def __init__(
        self,
        families: FamilyRepository,
        invitations: InvitationRepository,
        db: Session,
    ) -> None:
        self._families = families
        self._invitations = invitations
        self._db = db

    def _require_family(self, family_id: str) -> Family:
        family = self._families.get_by_id(family_id)
        if family is None:
            raise NotFoundError("Family not found.")
        return family

    def _require_owner(self, family_id: str, user: User) -> Family:
        family = self._require_family(family_id)
        membership = self._families.get_membership(family_id, user.user_id)
        if membership is None or membership.role != FamilyRole.OWNER:
            raise PermissionDeniedError("Only the family owner can manage invitations.")
        return family

    def _require_family_invitation(self, family_id: str, invitation_id: str) -> Invitation:
        invitation = self._invitations.get_by_id(invitation_id)
        if invitation is None or invitation.family_id != family_id:
            raise NotFoundError("Invitation not found for this family.")
        return invitation

    def _resolve_by_secret(
        self, family_id: str | None, code: str | None, token: str | None
    ) -> Invitation:
        if token and token.strip():
            candidate_hash = hash_secret(token.strip())
            invitation = self._invitations.get_by_token_hash(candidate_hash)
            if (
                invitation is not None
                and (family_id is None or invitation.family_id == family_id)
                and hmac.compare_digest(candidate_hash, invitation.token_hash)
            ):
                return invitation

        if code and code.strip():
            candidate_hash = hash_secret(normalize_invitation_code(code))
            invitation = self._invitations.get_by_code_hash(candidate_hash)
            if (
                invitation is not None
                and (family_id is None or invitation.family_id == family_id)
                and hmac.compare_digest(candidate_hash, invitation.code_hash)
            ):
                return invitation

        raise NotFoundError("Invitation is invalid or does not belong to this family.")

    def _sync_expiry_if_needed(self, invitation: Invitation) -> None:
        if (
            invitation.status in {InvitationStatus.PENDING, InvitationStatus.APPROVED}
            and utc_now() >= invitation.expires_at
        ):
            invitation.status = InvitationStatus.EXPIRED
            self._invitations.save(invitation)
            self._db.commit()

    def create_invitation(
        self, family_id: str, user: User, payload: InvitationCreateRequest
    ) -> tuple[Invitation, str, str]:
        self._require_owner(family_id, user)

        raw_code = generate_invitation_code()
        raw_token = generate_invitation_token()
        expires_at = utc_now() + timedelta(days=payload.expires_in_days)

        invitation = Invitation(
            family_id=family_id,
            code_hash=hash_secret(normalize_invitation_code(raw_code)),
            token_hash=hash_secret(raw_token),
            expires_at=expires_at,
            max_uses=payload.max_uses,
            uses_count=0,
            status=InvitationStatus.PENDING,
            created_by=user.user_id,
        )
        self._invitations.add(invitation)
        self._db.commit()
        self._db.refresh(invitation)
        return invitation, raw_code, raw_token

    def list_invitations(self, family_id: str, user: User) -> list[Invitation]:
        self._require_owner(family_id, user)
        return self._invitations.list_for_family(family_id)

    def validate_invitation(
        self,
        family_id: str | None,
        _user: User,
        code: str | None,
        token: str | None,
    ) -> InvitationValidateResponse:
        if family_id is not None:
            self._require_family(family_id)
        invitation = self._resolve_by_secret(family_id, code, token)
        family = self._require_family(invitation.family_id)
        self._sync_expiry_if_needed(invitation)

        remaining_uses = max(0, invitation.max_uses - invitation.uses_count)

        if invitation.status == InvitationStatus.REVOKED:
            return InvitationValidateResponse(
                valid=False,
                can_accept=False,
                invitation_id=invitation.invitation_id,
                family_id=family.family_id,
                family_name=None,
                status=invitation.status,
                requires_owner_approval=family.require_owner_approval,
                expires_at=invitation.expires_at,
                remaining_uses=0,
                reason="Invitation has been revoked.",
            )

        if invitation.status == InvitationStatus.EXPIRED:
            return InvitationValidateResponse(
                valid=False,
                can_accept=False,
                invitation_id=invitation.invitation_id,
                family_id=family.family_id,
                family_name=None,
                status=invitation.status,
                requires_owner_approval=family.require_owner_approval,
                expires_at=invitation.expires_at,
                remaining_uses=0,
                reason="Invitation has expired.",
            )

        if invitation.status == InvitationStatus.ACCEPTED or remaining_uses <= 0:
            return InvitationValidateResponse(
                valid=False,
                can_accept=False,
                invitation_id=invitation.invitation_id,
                family_id=family.family_id,
                family_name=None,
                status=invitation.status,
                requires_owner_approval=family.require_owner_approval,
                expires_at=invitation.expires_at,
                remaining_uses=0,
                reason="Invitation usage limit has been reached.",
            )

        if family.require_owner_approval and invitation.status == InvitationStatus.PENDING:
            return InvitationValidateResponse(
                valid=True,
                can_accept=False,
                invitation_id=invitation.invitation_id,
                family_id=family.family_id,
                family_name=family.family_name,
                status=invitation.status,
                requires_owner_approval=True,
                expires_at=invitation.expires_at,
                remaining_uses=remaining_uses,
                reason="Invitation is awaiting family owner approval.",
            )

        return InvitationValidateResponse(
            valid=True,
            can_accept=True,
            invitation_id=invitation.invitation_id,
            family_id=family.family_id,
            family_name=family.family_name,
            status=invitation.status,
            requires_owner_approval=family.require_owner_approval,
            expires_at=invitation.expires_at,
            remaining_uses=remaining_uses,
            reason=None,
        )

    def approve_invitation(
        self, family_id: str, invitation_id: str, user: User
    ) -> Invitation:
        self._require_owner(family_id, user)
        invitation = self._require_family_invitation(family_id, invitation_id)
        self._sync_expiry_if_needed(invitation)

        if invitation.status == InvitationStatus.REVOKED:
            raise InvalidOperationError("Revoked invitations cannot be approved.")
        if invitation.status == InvitationStatus.EXPIRED:
            raise InvalidOperationError("Expired invitations cannot be approved.")
        if (
            invitation.status == InvitationStatus.ACCEPTED
            or invitation.uses_count >= invitation.max_uses
        ):
            raise ConflictError("Invitation has already been fully accepted.")

        invitation.status = InvitationStatus.APPROVED
        self._invitations.save(invitation)
        self._db.commit()
        self._db.refresh(invitation)
        return invitation

    def revoke_invitation(
        self, family_id: str, invitation_id: str, user: User
    ) -> Invitation:
        self._require_owner(family_id, user)
        invitation = self._require_family_invitation(family_id, invitation_id)

        if invitation.status == InvitationStatus.ACCEPTED:
            raise ConflictError("Fully accepted invitations cannot be revoked.")

        invitation.status = InvitationStatus.REVOKED
        self._invitations.save(invitation)
        self._db.commit()
        self._db.refresh(invitation)
        return invitation

    def accept_invitation(
        self, family_id: str | None, user: User, payload: InvitationAcceptRequest
    ) -> FamilyMembership:
        if family_id is not None:
            self._require_family(family_id)
        invitation = self._resolve_by_secret(family_id, payload.code, payload.token)
        resolved_family_id = invitation.family_id
        family = self._require_family(resolved_family_id)
        self._sync_expiry_if_needed(invitation)

        if invitation.status == InvitationStatus.REVOKED:
            raise InvalidOperationError("This invitation has been revoked.")
        if invitation.status == InvitationStatus.EXPIRED:
            raise InvalidOperationError("This invitation has expired.")
        if (
            invitation.status == InvitationStatus.ACCEPTED
            or invitation.uses_count >= invitation.max_uses
        ):
            raise ConflictError("This invitation has already reached its usage limit.")

        if family.require_owner_approval and invitation.status != InvitationStatus.APPROVED:
            raise PermissionDeniedError(
                "This invitation requires family owner approval before acceptance."
            )

        existing = self._families.get_membership(resolved_family_id, user.user_id)
        if existing is not None:
            raise ConflictError("You are already a member of this family.")

        allowed_statuses = (
            (InvitationStatus.APPROVED,)
            if family.require_owner_approval
            else (InvitationStatus.PENDING, InvitationStatus.APPROVED)
        )
        consumed = self._invitations.consume_use_atomically(
            invitation_id=invitation.invitation_id,
            now=utc_now(),
            allowed_statuses=allowed_statuses,
        )
        if not consumed:
            self._db.rollback()
            raise ConflictError("This invitation has already reached its usage limit or is no longer valid.")

        membership = FamilyMembership(
            family_id=resolved_family_id,
            user_id=user.user_id,
            role=FamilyRole.MEMBER,
            relation=payload.relation.strip() if payload.relation else None,
        )
        self._families.add_membership(membership)
        try:
            self._db.commit()
        except Exception as exc:
            self._db.rollback()
            raise ConflictError("You are already a member of this family.") from exc
        self._db.refresh(membership)
        return membership
