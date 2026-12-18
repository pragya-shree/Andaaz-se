from datetime import datetime
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import ExtractionStatus, IngredientCertainty

_DIGIT_RE = re.compile(r"\d")
_NUMERIC_UNIT_RE = re.compile(
    r"\b\d+(?:[./]\d+)?\s*(?:g|gm|gms|gram|grams|kg|ml|l|litre|liters|liter|oz|lb|lbs|tsp|tbsp|cup|cups)\b",
    re.IGNORECASE,
)
_VAGUE_MARKERS = (
    "thoda",
    "andaaz",
    "andaz",
    "mutthi",
    "chutki",
    "hisaab",
    "swaad",
    "swad",
    "as needed",
    "to taste",
    "pinch",
    "handful",
    "little",
    "some ",
)


class ExtractedIngredient(BaseModel):
    """Structured ingredient extracted from transcript; preserves approximate phrasing."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    quantity: str | None = Field(default=None, max_length=120)
    original_phrase: str = Field(min_length=1, max_length=255)
    certainty: IngredientCertainty

    @field_validator("name", "original_phrase")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("quantity")
    @classmethod
    def normalize_quantity(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def validate_non_fabricated_precision(self) -> "ExtractedIngredient":
        phrase_lower = self.original_phrase.lower()
        has_digits_in_phrase = bool(_DIGIT_RE.search(phrase_lower))
        has_vague_marker = any(marker in phrase_lower for marker in _VAGUE_MARKERS)

        if self.quantity:
            if has_vague_marker and not has_digits_in_phrase and _NUMERIC_UNIT_RE.search(self.quantity):
                raise ValueError(
                    f"Refusing fabricated numeric measurement '{self.quantity}' for vague phrase '{self.original_phrase}'."
                )
            if self.certainty == IngredientCertainty.UNKNOWN and _NUMERIC_UNIT_RE.search(self.quantity):
                raise ValueError(
                    f"UNKNOWN ingredient '{self.name}' cannot carry fabricated measurement '{self.quantity}'."
                )
        return self


class ExtractedInstruction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_number: int = Field(ge=1)
    instruction: str = Field(min_length=1)

    @field_validator("instruction")
    @classmethod
    def validate_instruction(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Instruction cannot be blank.")
        return cleaned


class ExtractedRecipePayload(BaseModel):
    """Strict structured output expected from Amazon Bedrock recipe extraction."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    family_story: str | None = None
    category: str | None = Field(default=None, max_length=80)
    preparation_time: str | None = Field(default=None, max_length=60)
    cooking_time: str | None = Field(default=None, max_length=60)
    servings: int | None = Field(default=None, ge=1, le=200)
    ingredients: list[ExtractedIngredient] = Field(default_factory=list)
    instructions: list[ExtractedInstruction] = Field(default_factory=list)
    cooking_tips: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Extracted recipe title cannot be blank.")
        return cleaned

    @field_validator("cooking_tips")
    @classmethod
    def validate_tips(cls, values: list[str]) -> list[str]:
        return [item.strip() for item in values if isinstance(item, str) and item.strip()]

    @model_validator(mode="after")
    def validate_sequential_steps(self) -> "ExtractedRecipePayload":
        steps = [step.step_number for step in self.instructions]
        if len(steps) != len(set(steps)):
            raise ValueError("Extracted instruction step_number values must be unique.")
        if steps and sorted(steps) != list(range(1, len(steps) + 1)):
            raise ValueError("Extracted instruction step_number values must be sequential from 1.")
        return self


class RecipeExtractionJobResponse(BaseModel):
    """API response for Amazon Bedrock recipe extraction status and draft preview."""

    extraction_id: str
    audio_id: str
    transcription_job_id: str
    recipe_id: str | None = None
    model_id: str
    status: ExtractionStatus
    structured_recipe: ExtractedRecipePayload | None = None
    requires_human_review: bool = True
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime


class GeminiExtractedRecipeModelPayload(ExtractedRecipePayload):
    """Structured recipe and optional spoken transcript extracted directly from audio."""

    original_transcript: str | None = None

    @field_validator("original_transcript")
    @classmethod
    def normalize_transcript(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class DirectAudioRecipeExtractionResponse(BaseModel):
    """API response for direct Gemini audio recipe extraction (does not persist audio)."""

    model_id: str
    language_hint: str
    original_transcript: str | None = None
    structured_recipe: ExtractedRecipePayload
    requires_human_review: bool = True


class GeminiModelCheckResponse(BaseModel):
    """Metadata-only model availability status without incurring generation token charges."""

    configured: bool
    available: bool
    model_id: str
    supports_generate_content: bool
    detail: str
