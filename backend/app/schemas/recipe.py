from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import (
    IngredientCertainty,
    RecipeStatus,
    RecipeTransferStatus,
    validate_recipe_status_transition,
)


class IngredientBase(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    quantity: str = Field(min_length=1, max_length=120)
    original_phrase: str = Field(min_length=1, max_length=255)
    certainty: IngredientCertainty = IngredientCertainty.UNKNOWN
    display_order: int = Field(default=0, ge=0)


class IngredientCreate(IngredientBase):
    pass


class IngredientUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    quantity: str | None = Field(default=None, min_length=1, max_length=120)
    original_phrase: str | None = Field(default=None, min_length=1, max_length=255)
    certainty: IngredientCertainty | None = None
    display_order: int | None = Field(default=None, ge=0)


class IngredientResponse(IngredientBase):
    ingredient_id: str
    recipe_id: str

    model_config = ConfigDict(from_attributes=True)


class RecipeInstructionBase(BaseModel):
    step_number: int = Field(ge=1)
    instruction: str = Field(min_length=1)


class RecipeInstructionCreate(RecipeInstructionBase):
    pass


class RecipeInstructionUpdate(BaseModel):
    step_number: int | None = Field(default=None, ge=1)
    instruction: str | None = Field(default=None, min_length=1)


class RecipeInstructionResponse(RecipeInstructionBase):
    instruction_id: str
    recipe_id: str

    model_config = ConfigDict(from_attributes=True)


def _validate_unique_step_numbers(items: list[RecipeInstructionCreate]) -> None:
    steps = [item.step_number for item in items]
    if len(steps) != len(set(steps)):
        raise ValueError("Instruction step_number values must be unique within a recipe")


def _validate_sequential_step_numbers(items: list[RecipeInstructionCreate]) -> None:
    _validate_unique_step_numbers(items)
    if items:
        expected = list(range(1, len(items) + 1))
        actual = sorted(item.step_number for item in items)
        if actual != expected:
            raise ValueError(
                "Instruction step_number values must be sequential starting from 1"
            )


def _validate_unique_ingredient_orders(items: list[IngredientCreate]) -> None:
    orders = [item.display_order for item in items]
    if len(orders) != len(set(orders)):
        raise ValueError("Ingredient display_order values must be unique within a recipe")


class RecipeCreate(BaseModel):
    family_id: str = Field(min_length=1)
    contributor_id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    category: str | None = Field(default=None, max_length=80)
    preparation_time: str | None = Field(default=None, max_length=60)
    servings: int | None = Field(default=None, ge=1, le=200)
    original_language: str = Field(default="Hinglish", min_length=1, max_length=40)
    original_transcript: str | None = None
    audio_reference: str | None = Field(default=None, max_length=512)
    family_story: str | None = None
    status: RecipeStatus = RecipeStatus.DRAFT
    ingredients: list[IngredientCreate] = Field(default_factory=list)
    instructions: list[RecipeInstructionCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_instructions_order(self) -> "RecipeCreate":
        _validate_unique_step_numbers(self.instructions)
        return self


class RecipeUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    category: str | None = Field(default=None, max_length=80)
    preparation_time: str | None = Field(default=None, max_length=60)
    servings: int | None = Field(default=None, ge=1, le=200)
    original_language: str | None = Field(default=None, min_length=1, max_length=40)
    original_transcript: str | None = None
    audio_reference: str | None = Field(default=None, max_length=512)
    family_story: str | None = None
    status: RecipeStatus | None = None
    ingredients: list[IngredientCreate] | None = None
    instructions: list[RecipeInstructionCreate] | None = None

    @model_validator(mode="after")
    def validate_instructions_order(self) -> "RecipeUpdate":
        if self.instructions is not None:
            _validate_unique_step_numbers(self.instructions)
        return self


class RecipeStatusTransition(BaseModel):
    current_status: RecipeStatus
    target_status: RecipeStatus

    @model_validator(mode="after")
    def check_transition(self) -> "RecipeStatusTransition":
        validate_recipe_status_transition(self.current_status, self.target_status)
        return self


class RecipeCreateRequest(BaseModel):
    """API request payload for creating a recipe draft; contributor comes from auth."""

    model_config = ConfigDict(extra="forbid")

    family_id: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    category: str | None = Field(default=None, max_length=80)
    preparation_time: str | None = Field(default=None, max_length=60)
    servings: int | None = Field(default=None, ge=1, le=200)
    original_language: str = Field(default="Hinglish", min_length=1, max_length=40)
    original_transcript: str | None = None
    family_story: str | None = None
    ingredients: list[IngredientCreate] = Field(default_factory=list)
    instructions: list[RecipeInstructionCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_nested_items(self) -> "RecipeCreateRequest":
        _validate_unique_ingredient_orders(self.ingredients)
        _validate_sequential_step_numbers(self.instructions)
        return self


class RecipeUpdateRequest(BaseModel):
    """API request payload for updating recipe fields; preserves media, transcript, family, contributor, and status."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    category: str | None = Field(default=None, max_length=80)
    preparation_time: str | None = Field(default=None, max_length=60)
    servings: int | None = Field(default=None, ge=1, le=200)
    original_language: str | None = Field(default=None, min_length=1, max_length=40)
    family_story: str | None = None
    ingredients: list[IngredientCreate] | None = None
    instructions: list[RecipeInstructionCreate] | None = None

    @model_validator(mode="after")
    def validate_nested_items(self) -> "RecipeUpdateRequest":
        if self.ingredients is not None:
            _validate_unique_ingredient_orders(self.ingredients)
        if self.instructions is not None:
            _validate_sequential_step_numbers(self.instructions)
        return self


class RecipeTransitionRequest(BaseModel):
    """Dedicated workflow request payload for transitioning a recipe's lifecycle status."""

    model_config = ConfigDict(extra="forbid")

    target_status: RecipeStatus


class RecipeResponse(BaseModel):
    recipe_id: str
    family_id: str
    contributor_id: str
    contributor_name: str | None = None
    title: str
    description: str | None = None
    category: str | None = None
    preparation_time: str | None = None
    servings: int | None = None
    original_language: str
    original_transcript: str | None = None
    audio_reference: str | None = None
    family_story: str | None = None
    status: RecipeStatus
    transfer_status: RecipeTransferStatus = RecipeTransferStatus.PRESERVED
    created_at: datetime
    updated_at: datetime
    ingredients: list[IngredientResponse] = Field(default_factory=list)
    instructions: list[RecipeInstructionResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class RecipeListResponse(BaseModel):
    items: list[RecipeResponse]
    total: int
    limit: int
    offset: int
