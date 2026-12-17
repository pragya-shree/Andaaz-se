"""Domain business logic for family spaces and memberships."""

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, PermissionDeniedError
from app.models.domain import Family, FamilyMembership, User
from app.models.enums import FamilyRole
from app.repositories.interfaces import FamilyRepository
from app.schemas.family import FamilyCreateRequest, FamilyUpdate


class FamilyService:
    def __init__(self, families: FamilyRepository, db: Session) -> None:
        self._families = families
        self._db = db

    def create_family(self, owner: User, payload: FamilyCreateRequest) -> Family:
        family = Family(
            family_name=payload.family_name.strip(),
            owner_id=owner.user_id,
            require_owner_approval=payload.require_owner_approval,
        )
        self._families.add(family)

        membership = FamilyMembership(
            family_id=family.family_id,
            user_id=owner.user_id,
            role=FamilyRole.OWNER,
        )
        self._families.add_membership(membership)
        self._db.commit()
        self._db.refresh(family)
        return family

    def list_user_families(self, user: User) -> list[Family]:
        return self._families.list_for_user(user.user_id)

    def _require_family(self, family_id: str) -> Family:
        family = self._families.get_by_id(family_id)
        if family is None:
            raise NotFoundError("Family not found.")
        return family

    def require_membership(self, family_id: str, user: User) -> tuple[Family, FamilyMembership]:
        family = self._require_family(family_id)
        membership = self._families.get_membership(family_id, user.user_id)
        if membership is None:
            raise PermissionDeniedError("You are not a member of this family.")
        return family, membership

    def require_owner(self, family_id: str, user: User) -> tuple[Family, FamilyMembership]:
        family, membership = self.require_membership(family_id, user)
        if membership.role != FamilyRole.OWNER:
            raise PermissionDeniedError("Only the family owner can perform this action.")
        return family, membership

    def get_family(self, family_id: str, user: User) -> Family:
        family, _ = self.require_membership(family_id, user)
        return family

    def list_members(self, family_id: str, user: User) -> list[FamilyMembership]:
        self.require_membership(family_id, user)
        return self._families.list_memberships(family_id)

    def get_my_membership(self, family_id: str, user: User) -> FamilyMembership:
        _, membership = self.require_membership(family_id, user)
        return membership

    def update_family(
        self, family_id: str, user: User, payload: FamilyUpdate
    ) -> Family:
        family, _ = self.require_owner(family_id, user)
        if payload.family_name is not None:
            family.family_name = payload.family_name.strip()
        if payload.require_owner_approval is not None:
            family.require_owner_approval = payload.require_owner_approval

        self._families.update(family)
        self._db.commit()
        self._db.refresh(family)
        return family
