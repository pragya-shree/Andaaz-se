"""SQLAlchemy 2.x ORM models for Andaaz Se domain entities."""

from datetime import datetime, timedelta
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum as SAEnum,
    Float,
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
    CookingEventType,
    ExtractionStatus,
    FamilyRole,
    IngredientCertainty,
    InvitationStatus,
    KnowledgeProvenance,
    QuestionStatus,
    RecipeStatus,
    ReviewStatus,
    SensoryType,
    TranscriptionStatus,
    VerificationStatus,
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


class MeasurementCalibration(Base):
    """Personal measurement calibration samples and observed range for a family contributor."""

    __tablename__ = "measurement_calibrations"
    __table_args__ = (
        CheckConstraint("sample_count >= 1", name="ck_calibration_sample_count_positive"),
        CheckConstraint(
            "observed_minimum <= observed_maximum",
            name="ck_calibration_min_le_max",
        ),
        Index("ix_calibrations_family_contributor", "family_id", "contributor_id"),
    )

    calibration_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    contributor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="RESTRICT"), index=True, nullable=False
    )
    family_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("families.family_id", ondelete="CASCADE"), index=True, nullable=False
    )
    recipe_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("recipes.recipe_id", ondelete="SET NULL"), index=True, nullable=True
    )
    instruction_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("recipe_instructions.instruction_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    measurement_name: Mapped[str] = mapped_column(String(120), nullable=False)
    original_expression: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[str] = mapped_column(String(40), nullable=False)
    observed_measurements_json: Mapped[str] = mapped_column(Text, nullable=False)
    observed_minimum: Mapped[float] = mapped_column(Float, nullable=False)
    observed_maximum: Mapped[float] = mapped_column(Float, nullable=False)
    observed_average: Mapped[float] = mapped_column(Float, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    measurement_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    provenance: Mapped[KnowledgeProvenance] = mapped_column(
        SAEnum(KnowledgeProvenance, native_enum=False, length=32),
        default=KnowledgeProvenance.MEASURED_OBSERVATION,
        nullable=False,
    )
    verification_status: Mapped[VerificationStatus] = mapped_column(
        SAEnum(VerificationStatus, native_enum=False, length=20),
        default=VerificationStatus.UNREVIEWED,
        index=True,
        nullable=False,
    )
    verified_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utc_now, onupdate=utc_now, nullable=False
    )


class SensoryObservation(Base):
    """Sensory cooking cues (colour, aroma, texture, consistency, sound) tied to a recipe."""

    __tablename__ = "sensory_observations"
    __table_args__ = (
        Index("ix_sensory_recipe_family", "recipe_id", "family_id"),
    )

    observation_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    recipe_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("recipes.recipe_id", ondelete="CASCADE"), index=True, nullable=False
    )
    family_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("families.family_id", ondelete="CASCADE"), index=True, nullable=False
    )
    instruction_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("recipe_instructions.instruction_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    contributor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="RESTRICT"), index=True, nullable=False
    )
    sensory_type: Mapped[SensoryType] = mapped_column(
        SAEnum(SensoryType, native_enum=False, length=24),
        default=SensoryType.OTHER,
        nullable=False,
    )
    original_expression: Mapped[str] = mapped_column(String(255), nullable=False)
    contributor_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    observable_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    provenance: Mapped[KnowledgeProvenance] = mapped_column(
        SAEnum(KnowledgeProvenance, native_enum=False, length=32),
        default=KnowledgeProvenance.CONTRIBUTOR_STATEMENT,
        nullable=False,
    )
    verification_status: Mapped[VerificationStatus] = mapped_column(
        SAEnum(VerificationStatus, native_enum=False, length=20),
        default=VerificationStatus.UNREVIEWED,
        index=True,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)


class KnowledgeQuestion(Base):
    """Missing Memory Detector questions and contributor clarifications."""

    __tablename__ = "knowledge_questions"
    __table_args__ = (
        UniqueConstraint(
            "recipe_id",
            "normalized_question_hash",
            name="uq_knowledge_question_recipe_hash",
        ),
        Index("ix_knowledge_questions_recipe_status", "recipe_id", "status"),
    )

    question_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    recipe_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("recipes.recipe_id", ondelete="CASCADE"), index=True, nullable=False
    )
    family_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("families.family_id", ondelete="CASCADE"), index=True, nullable=False
    )
    instruction_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("recipe_instructions.instruction_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_question_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    reason_for_question: Mapped[str | None] = mapped_column(Text, nullable=True)
    knowledge_category: Mapped[str] = mapped_column(String(60), default="other", nullable=False)
    status: Mapped[QuestionStatus] = mapped_column(
        SAEnum(QuestionStatus, native_enum=False, length=20),
        default=QuestionStatus.PENDING,
        index=True,
        nullable=False,
    )
    contributor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="SET NULL"), index=True, nullable=True
    )
    response_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    response_audio_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    provenance: Mapped[KnowledgeProvenance] = mapped_column(
        SAEnum(KnowledgeProvenance, native_enum=False, length=32),
        default=KnowledgeProvenance.AI_INFERENCE,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class CookingEvent(Base):
    """Timestamped family cooking evidence events (corrections, tips, failures, observations)."""

    __tablename__ = "cooking_events"
    __table_args__ = (
        Index("ix_cooking_events_recipe_type", "recipe_id", "event_type"),
    )

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    recipe_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("recipes.recipe_id", ondelete="CASCADE"), index=True, nullable=False
    )
    family_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("families.family_id", ondelete="CASCADE"), index=True, nullable=False
    )
    instruction_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("recipe_instructions.instruction_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    contributor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="RESTRICT"), index=True, nullable=False
    )
    event_type: Mapped[CookingEventType] = mapped_column(
        SAEnum(CookingEventType, native_enum=False, length=32),
        default=CookingEventType.OBSERVATION,
        nullable=False,
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    original_statement: Mapped[str | None] = mapped_column(Text, nullable=True)
    audio_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    audio_start_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    audio_end_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_type: Mapped[KnowledgeProvenance] = mapped_column(
        SAEnum(KnowledgeProvenance, native_enum=False, length=32),
        default=KnowledgeProvenance.CONTRIBUTOR_STATEMENT,
        nullable=False,
    )
    verification_status: Mapped[VerificationStatus] = mapped_column(
        SAEnum(VerificationStatus, native_enum=False, length=20),
        default=VerificationStatus.UNREVIEWED,
        index=True,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)


class CookbackAttempt(Base):
    """Records a family member's recreation attempt and reviewer outcome."""

    __tablename__ = "cookback_attempts"
    __table_args__ = (
        Index("ix_cookback_recipe_status", "recipe_id", "review_status"),
    )

    attempt_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    recipe_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("recipes.recipe_id", ondelete="CASCADE"), index=True, nullable=False
    )
    cook_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="RESTRICT"), index=True, nullable=False
    )
    family_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("families.family_id", ondelete="CASCADE"), index=True, nullable=False
    )
    equipment_context: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ingredients_used_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    actual_quantities_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    actual_steps_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed_outcome: Mapped[str] = mapped_column(Text, nullable=False)
    difficulty_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_reference: Mapped[str | None] = mapped_column(String(512), nullable=True)
    debugging_result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewer_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="SET NULL"), index=True, nullable=True
    )
    review_status: Mapped[ReviewStatus] = mapped_column(
        SAEnum(ReviewStatus, native_enum=False, length=20),
        default=ReviewStatus.PENDING,
        index=True,
        nullable=False,
    )
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utc_now, onupdate=utc_now, nullable=False
    )

    findings: Mapped[list["DebuggingFinding"]] = relationship(
        back_populates="attempt", cascade="all, delete-orphan"
    )


class DebuggingFinding(Base):
    """Individual deviation finding comparing a cook-back attempt against family evidence."""

    __tablename__ = "debugging_findings"

    finding_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    cookback_attempt_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("cookback_attempts.attempt_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    instruction_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("recipe_instructions.instruction_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    deviation_type: Mapped[str] = mapped_column(String(80), nullable=False)
    expected_instruction: Mapped[str | None] = mapped_column(Text, nullable=True)
    reported_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    possible_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_event_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("cooking_events.event_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    evidence_level: Mapped[str] = mapped_column(String(40), nullable=False)
    verification_status: Mapped[VerificationStatus] = mapped_column(
        SAEnum(VerificationStatus, native_enum=False, length=20),
        default=VerificationStatus.UNREVIEWED,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)

    attempt: Mapped["CookbackAttempt"] = relationship(back_populates="findings")


class AdaptationRecord(Base):
    """Context adaptations (e.g. induction vs gas, pressure cooker) keeping original recipe immutable."""

    __tablename__ = "adaptation_records"
    __table_args__ = (
        Index("ix_adaptations_recipe_family", "recipe_id", "family_id"),
    )

    adaptation_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    recipe_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("recipes.recipe_id", ondelete="CASCADE"), index=True, nullable=False
    )
    family_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("families.family_id", ondelete="CASCADE"), index=True, nullable=False
    )
    source_context: Mapped[str] = mapped_column(String(200), nullable=False)
    target_context: Mapped[str] = mapped_column(String(200), nullable=False)
    adaptation_instructions: Mapped[str] = mapped_column(Text, nullable=False)
    preserved_sensory_cues_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[KnowledgeProvenance] = mapped_column(
        SAEnum(KnowledgeProvenance, native_enum=False, length=32),
        default=KnowledgeProvenance.AI_INFERENCE,
        nullable=False,
    )
    verification_status: Mapped[VerificationStatus] = mapped_column(
        SAEnum(VerificationStatus, native_enum=False, length=20),
        default=VerificationStatus.UNREVIEWED,
        index=True,
        nullable=False,
    )
    created_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.user_id", ondelete="RESTRICT"), index=True, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, nullable=False)
