"""Domain enumerations and lifecycle transition rules."""

from enum import Enum


class FamilyRole(str, Enum):
    OWNER = "OWNER"
    MEMBER = "MEMBER"


class IngredientCertainty(str, Enum):
    EXPLICIT = "EXPLICIT"
    INFERRED = "INFERRED"
    UNKNOWN = "UNKNOWN"


class RecipeStatus(str, Enum):
    UPLOADING = "UPLOADING"
    PROCESSING = "PROCESSING"
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"


class InvitationStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    ACCEPTED = "ACCEPTED"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class AudioUploadStatus(str, Enum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    FAILED = "FAILED"


class TranscriptionStatus(str, Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ExtractionStatus(str, Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class KnowledgeProvenance(str, Enum):
    CONTRIBUTOR_STATEMENT = "contributor_statement"
    MEASURED_OBSERVATION = "measured_observation"
    FAMILY_CONFIRMED = "family_confirmed"
    AI_INFERENCE = "ai_inference"
    MANUALLY_ENTERED = "manually_entered"


class VerificationStatus(str, Enum):
    UNREVIEWED = "unreviewed"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"


class SensoryType(str, Enum):
    COLOUR = "colour"
    AROMA = "aroma"
    TEXTURE = "texture"
    CONSISTENCY = "consistency"
    SOUND = "sound"
    VISUAL_CUE = "visual_cue"
    OTHER = "other"


class QuestionStatus(str, Enum):
    PENDING = "pending"
    ANSWERED = "answered"
    DECLINED = "declined"
    UNKNOWN = "unknown"
    DISMISSED = "dismissed"


class CookingEventType(str, Enum):
    CORRECTION = "correction"
    OBSERVATION = "observation"
    FAILURE = "failure"
    TIP = "tip"
    SUCCESSFUL_RECREATION = "successful_recreation"
    OTHER = "other"


class ReviewStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class RecipeTransferStatus(str, Enum):
    PRESERVED = "preserved"
    RECREATED = "recreated"
    FAMILY_VERIFIED = "family_verified"


ALLOWED_RECIPE_STATUS_TRANSITIONS: dict[RecipeStatus, frozenset[RecipeStatus]] = {
    RecipeStatus.UPLOADING: frozenset(
        {RecipeStatus.PROCESSING, RecipeStatus.DRAFT, RecipeStatus.FAILED}
    ),
    RecipeStatus.PROCESSING: frozenset({RecipeStatus.DRAFT, RecipeStatus.FAILED}),
    RecipeStatus.DRAFT: frozenset(
        {RecipeStatus.PROCESSING, RecipeStatus.APPROVED, RecipeStatus.PUBLISHED}
    ),
    RecipeStatus.APPROVED: frozenset({RecipeStatus.PUBLISHED, RecipeStatus.DRAFT}),
    RecipeStatus.PUBLISHED: frozenset({RecipeStatus.DRAFT}),
    RecipeStatus.FAILED: frozenset(
        {RecipeStatus.UPLOADING, RecipeStatus.PROCESSING, RecipeStatus.DRAFT}
    ),
}


def can_transition_recipe_status(current: RecipeStatus, target: RecipeStatus) -> bool:
    """Return True if transitioning from current to target recipe status is permitted."""
    if current == target:
        return True
    return target in ALLOWED_RECIPE_STATUS_TRANSITIONS[current]


def validate_recipe_status_transition(current: RecipeStatus, target: RecipeStatus) -> None:
    """Raise ValueError when a recipe status transition violates lifecycle rules."""
    if not can_transition_recipe_status(current, target):
        raise ValueError(
            f"Invalid recipe status transition from {current.value} to {target.value}"
        )
