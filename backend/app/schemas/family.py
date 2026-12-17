from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import FamilyRole, InvitationStatus


class FamilyBase(BaseModel):
    family_name: str = Field(min_length=1, max_length=150)
    require_owner_approval: bool = True


class FamilyCreate(FamilyBase):
    owner_id: str = Field(min_length=1)


class FamilyCreateRequest(FamilyBase):
    """API request body for creating a family; owner comes from authenticated user."""


class FamilyUpdate(BaseModel):
    family_name: str | None = Field(default=None, min_length=1, max_length=150)
    require_owner_approval: bool | None = None


class FamilyResponse(FamilyBase):
    family_id: str
    owner_id: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FamilyMembershipCreate(BaseModel):
    family_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    role: FamilyRole = FamilyRole.MEMBER
    relation: str | None = Field(default=None, max_length=80)


class FamilyMembershipUpdate(BaseModel):
    role: FamilyRole | None = None
    relation: str | None = Field(default=None, max_length=80)


class FamilyMembershipResponse(BaseModel):
    membership_id: str
    family_id: str
    user_id: str
    role: FamilyRole
    relation: str | None = None
    joined_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FamilyMemberDetailResponse(FamilyMembershipResponse):
    user_name: str
    user_email: str


class InvitationCreate(BaseModel):
    family_id: str = Field(min_length=1)
    created_by: str = Field(min_length=1)
    expires_in_days: int = Field(default=7, ge=1, le=30)
    max_uses: int = Field(default=1, ge=1, le=25)


class InvitationCreateRequest(BaseModel):
    """API request body for creating an invitation; creator and family come from auth/path."""

    expires_in_days: int = Field(default=7, ge=1, le=30)
    max_uses: int = Field(default=1, ge=1, le=25)


class InvitationResponse(BaseModel):
    """Public invitation metadata; omits secret hashes."""

    invitation_id: str
    family_id: str
    expires_at: datetime
    max_uses: int
    uses_count: int
    status: InvitationStatus
    created_by: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class InvitationCreatedResponse(InvitationResponse):
    """Returned once upon invitation creation with raw secret credentials."""

    invitation_code: str
    invitation_token: str


class InvitationSecretInput(BaseModel):
    code: str | None = Field(default=None, min_length=1, max_length=64)
    token: str | None = Field(default=None, min_length=1, max_length=256)

    @model_validator(mode="after")
    def require_code_or_token(self) -> "InvitationSecretInput":
        if not (self.code and self.code.strip()) and not (self.token and self.token.strip()):
            raise ValueError("Provide either an invitation code or an invitation token")
        return self


class InvitationValidateRequest(InvitationSecretInput):
    pass


class InvitationValidateResponse(BaseModel):
    valid: bool
    can_accept: bool
    invitation_id: str | None = None
    family_id: str
    family_name: str | None = None
    status: InvitationStatus | None = None
    requires_owner_approval: bool
    expires_at: datetime | None = None
    remaining_uses: int = 0
    reason: str | None = None


class InvitationAcceptRequest(InvitationSecretInput):
    relation: str | None = Field(default=None, max_length=80)
