"""Pydantic schemas for Missing Memory Detector analysis and follow-up Q&A."""

from datetime import datetime
from pydantic import BaseModel, Field

from app.models.enums import KnowledgeProvenance, QuestionStatus


class MissingKnowledgeQuestionDraft(BaseModel):
    question: str = Field(min_length=5, max_length=600)
    reason_for_question: str = Field(min_length=3, max_length=600)
    knowledge_category: str = Field(default="other", max_length=60)
    instruction_step_number: int | None = Field(default=None, ge=1)
    ambiguous_phrase: str | None = Field(default=None, max_length=255)


class MissingMemoryAnalysisPayload(BaseModel):
    questions: list[MissingKnowledgeQuestionDraft] = Field(default_factory=list)
    suggested_calibrations: list[str] = Field(default_factory=list)
    suggested_sensory_cues: list[str] = Field(default_factory=list)


class KnowledgeQuestionResponse(BaseModel):
    question_id: str
    recipe_id: str
    family_id: str
    instruction_id: str | None = None
    question: str
    reason_for_question: str | None = None
    knowledge_category: str
    status: QuestionStatus
    contributor_id: str | None = None
    response_text: str | None = None
    response_audio_reference: str | None = None
    provenance: KnowledgeProvenance
    created_at: datetime
    resolved_at: datetime | None = None


class KnowledgeQuestionAnswerRequest(BaseModel):
    response_text: str | None = Field(default=None, max_length=3000)
    response_audio_reference: str | None = Field(default=None, max_length=512)
    mark_unknown: bool = False


class KnowledgeQuestionDeclineRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class KnowledgeAnalysisResponse(BaseModel):
    recipe_id: str
    generated_count: int
    skipped_duplicates_count: int
    analysis_source: str
    questions: list[KnowledgeQuestionResponse]
    suggested_calibrations: list[str] = Field(default_factory=list)
    suggested_sensory_cues: list[str] = Field(default_factory=list)
