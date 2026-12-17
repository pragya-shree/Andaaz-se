"""SQLAlchemy 2.x ORM models for Andaaz Se domain entities."""

from datetime import datetime, timedelta
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, UTCDateTime, utc_now
from app.models.enums import (
    AudioUploadStatus,
    ExtractionStatus,
    FamilyRole,
    IngredientCertainty,
    InvitationStatus,
    RecipeStatus,
    TranscriptionStatus,
)


def _new_uuid() -> str:
    return str(uuid.uuid4())


def _default_invitation_expiry() -> datetime:
    return utc_now() + timedelta(days=7)


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    cognito_sub: Mapped[str | None] = mapped_column(
        String(128), unique=True, index=True, nullable=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    token_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(32), default="English", nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utc_now, onupdate=utc_now, nullable=False
    )

    owned_families: Mapped[list["Family"]] = relationship(
        back_populates="owner", foreign_keys="Family.owner_id"
    )
    memberships: Mapped[list["FamilyMembership"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    recipes: Mapped[list["Recipe"]] = relationship(
        back_populates="contributor", foreign_keys="Recipe.contributor_id"
    )


class Family(Base):
    __tablename__ = "families"

    family_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    family_name: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="RESTRICT"), index=True, nullable=False
    )
    require_owner_approval: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)

    owner: Mapped["User"] = relationship(back_populates="owned_families", foreign_keys=[owner_id])
    memberships: Mapped[list["FamilyMembership"]] = relationship(
        back_populates="family", cascade="all, delete-orphan"
    )
    invitations: Mapped[list["Invitation"]] = relationship(
        back_populates="family", cascade="all, delete-orphan"
    )
    recipes: Mapped[list["Recipe"]] = relationship(
        back_populates="family", cascade="all, delete-orphan"
    )


class FamilyMembership(Base):
    __tablename__ = "family_memberships"
    __table_args__ = (
        UniqueConstraint("family_id", "user_id", name="uq_family_membership_family_user"),
    )

    membership_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    family_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("families.family_id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[FamilyRole] = mapped_column(
        SAEnum(FamilyRole, native_enum=False, length=20),
        default=FamilyRole.MEMBER,
        nullable=False,
    )
    relation: Mapped[str | None] = mapped_column(String(80), nullable=True)
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)

    family: Mapped["Family"] = relationship(back_populates="memberships")
    user: Mapped["User"] = relationship(back_populates="memberships")


class Invitation(Base):
    """Stores hashed invitation credentials only; raw secrets must never be persisted."""

    __tablename__ = "invitations"
    __table_args__ = (
        CheckConstraint("max_uses >= 1", name="ck_invitation_max_uses_positive"),
        CheckConstraint("uses_count >= 0", name="ck_invitation_uses_count_non_negative"),
    )

    invitation_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    family_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("families.family_id", ondelete="CASCADE"), index=True, nullable=False
    )
    code_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=_default_invitation_expiry, nullable=False
    )
    max_uses: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    uses_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[InvitationStatus] = mapped_column(
        SAEnum(InvitationStatus, native_enum=False, length=20),
        default=InvitationStatus.PENDING,
        index=True,
        nullable=False,
    )
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="RESTRICT"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)

    family: Mapped["Family"] = relationship(back_populates="invitations")
    creator: Mapped["User"] = relationship(foreign_keys=[created_by])


class Recipe(Base):
    __tablename__ = "recipes"

    recipe_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    family_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("families.family_id", ondelete="CASCADE"), index=True, nullable=False
    )
    contributor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="RESTRICT"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str | None] = mapped_column(String(80), index=True, nullable=True)
    preparation_time: Mapped[str | None] = mapped_column(String(60), nullable=True)
    servings: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original_language: Mapped[str] = mapped_column(String(40), default="Hinglish", nullable=False)
    original_transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    family_story: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[RecipeStatus] = mapped_column(
        SAEnum(RecipeStatus, native_enum=False, length=20),
        default=RecipeStatus.DRAFT,
        index=True,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utc_now, onupdate=utc_now, nullable=False
    )

    family: Mapped["Family"] = relationship(back_populates="recipes")
    contributor: Mapped["User"] = relationship(back_populates="recipes")
    ingredients: Mapped[list["Ingredient"]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="Ingredient.display_order",
    )
    instructions: Mapped[list["RecipeInstruction"]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="RecipeInstruction.step_number",
    )


class Ingredient(Base):
    __tablename__ = "ingredients"
    __table_args__ = (
        Index("ix_ingredients_recipe_order", "recipe_id", "display_order"),
    )

    ingredient_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    recipe_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("recipes.recipe_id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    quantity: Mapped[str] = mapped_column(String(120), nullable=False)
    original_phrase: Mapped[str] = mapped_column(String(255), nullable=False)
    certainty: Mapped[IngredientCertainty] = mapped_column(
        SAEnum(IngredientCertainty, native_enum=False, length=20),
        default=IngredientCertainty.UNKNOWN,
        nullable=False,
    )
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    recipe: Mapped["Recipe"] = relationship(back_populates="ingredients")


class RecipeInstruction(Base):
    __tablename__ = "recipe_instructions"
    __table_args__ = (
        UniqueConstraint("recipe_id", "step_number", name="uq_recipe_instruction_step"),
        CheckConstraint("step_number >= 1", name="ck_recipe_instruction_step_positive"),
    )

    instruction_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    recipe_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("recipes.recipe_id", ondelete="CASCADE"), index=True, nullable=False
    )
    step_number: Mapped[int] = mapped_column(Integer, nullable=False)
    instruction: Mapped[str] = mapped_column(Text, nullable=False)

    recipe: Mapped["Recipe"] = relationship(back_populates="instructions")


class AudioRecording(Base):
    """Tracks private family recipe audio uploads stored in Amazon S3."""

    __tablename__ = "audio_recordings"
    __table_args__ = (
        CheckConstraint("declared_size_bytes >= 1", name="ck_audio_declared_size_positive"),
    )

    audio_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    family_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("families.family_id", ondelete="CASCADE"), index=True, nullable=False
    )
    uploader_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="RESTRICT"), index=True, nullable=False
    )
    recipe_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("recipes.recipe_id", ondelete="SET NULL"), index=True, nullable=True
    )
    object_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    declared_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    verified_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[AudioUploadStatus] = mapped_column(
        SAEnum(AudioUploadStatus, native_enum=False, length=20),
        default=AudioUploadStatus.PENDING,
        index=True,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class TranscriptionJob(Base):
    """Tracks asynchronous Amazon Transcribe jobs for confirmed family audio recordings."""

    __tablename__ = "transcription_jobs"

    job_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    audio_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("audio_recordings.audio_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    family_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("families.family_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    recipe_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("recipes.recipe_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    requested_by: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.user_id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    aws_job_name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    language_code: Mapped[str] = mapped_column(String(16), nullable=False)
    detected_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[TranscriptionStatus] = mapped_column(
        SAEnum(TranscriptionStatus, native_enum=False, length=20),
        default=TranscriptionStatus.PENDING,
        index=True,
        nullable=False,
    )
    transcript_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    transcript_location: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utc_now, onupdate=utc_now, nullable=False
    )


class RecipeExtractionJob(Base):
    """Tracks Amazon Bedrock structured recipe extraction runs from completed transcripts."""

    __tablename__ = "recipe_extraction_jobs"

    extraction_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    audio_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("audio_recordings.audio_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    transcription_job_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("transcription_jobs.job_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    family_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("families.family_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    recipe_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("recipes.recipe_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    requested_by: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.user_id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    model_id: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[ExtractionStatus] = mapped_column(
        SAEnum(ExtractionStatus, native_enum=False, length=20),
        default=ExtractionStatus.PENDING,
        index=True,
        nullable=False,
    )
    structured_payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utc_now, onupdate=utc_now, nullable=False
    )


class RateLimitBucket(Base):
    """Shared database-backed fixed-window rate limit counter for multi-worker deployments."""

    __tablename__ = "rate_limit_buckets"

    bucket_key: Mapped[str] = mapped_column(String(200), primary_key=True)
    window_start_epoch: Mapped[int] = mapped_column(Integer, nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utc_now, onupdate=utc_now, nullable=False
    )
