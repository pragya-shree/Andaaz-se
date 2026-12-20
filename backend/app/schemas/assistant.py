from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import RecipeStatus


class AskDadiHistoryMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Conversation message content cannot be blank.")
        return cleaned


class AskDadiRequest(BaseModel):
    """Conversational question to Ask Dadi; never accepts client family/permission overrides."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=1000)
    conversation_history: list[AskDadiHistoryMessage] = Field(
        default_factory=list,
        max_length=10,
    )

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be blank.")
        return cleaned


class AskDadiRecipeRef(BaseModel):
    recipe_id: str
    family_id: str
    title: str
    category: str | None = None
    preparation_time: str | None = None
    contributor_name: str | None = None
    original_language: str
    status: RecipeStatus


class AskDadiSourceExcerpt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipe_id: str = Field(min_length=1)
    recipe_title: str | None = None
    excerpt: str = Field(min_length=1, max_length=500)


class AskDadiModelPayload(BaseModel):
    """Strict structured output expected from the Ask Dadi model provider."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1, max_length=4000)
    grounded: bool
    referenced_recipe_ids: list[str] = Field(default_factory=list, max_length=10)
    source_excerpts: list[AskDadiSourceExcerpt] = Field(default_factory=list, max_length=10)

    @field_validator("answer")
    @classmethod
    def validate_answer(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Model answer cannot be blank.")
        return cleaned


class AskDadiResponse(BaseModel):
    answer: str
    grounded: bool
    fallback_used: bool
    referenced_recipes: list[AskDadiRecipeRef] = Field(default_factory=list)
    source_excerpts: list[AskDadiSourceExcerpt] = Field(default_factory=list)
    model_id: str | None = None
    provider: str | None = None
