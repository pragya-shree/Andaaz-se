"""Pydantic schemas for Recipe Debugger, Cookback Attempts, and Context Adaptations."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

from app.models.enums import KnowledgeProvenance, ReviewStatus, VerificationStatus


class CookbackAttemptCreateRequest(BaseModel):
    equipment_context: str | None = Field(default=None, max_length=255)
    ingredients_used: list[str] = Field(default_factory=list, max_length=100)
    actual_quantities: dict[str, str] = Field(default_factory=dict)
    actual_steps: list[str] = Field(default_factory=list, max_length=100)
    observed_outcome: str = Field(min_length=2, max_length=2000)
    difficulty_notes: str | None = Field(default=None, max_length=2000)
    evidence_reference: str | None = Field(default=None, max_length=512)


class DebuggingFindingDraft(BaseModel):
    deviation_type: str = Field(min_length=2, max_length=80)
    instruction_step_number: int | None = Field(default=None, ge=1)
    expected_instruction: str | None = Field(default=None, max_length=1000)
    reported_action: str | None = Field(default=None, max_length=1000)
    possible_explanation: str = Field(min_length=3, max_length=1500)
    supporting_event_id: str | None = Field(default=None, max_length=36)
    evidence_level: Literal[
        "family_confirmed",
        "recipe_instruction",
        "general_hypothesis",
        "insufficient_evidence",
    ] = "general_hypothesis"


class RecipeDebugModelPayload(BaseModel):
    summary: str = Field(min_length=3, max_length=2000)
    has_sufficient_evidence: bool = True
    follow_up_questions: list[str] = Field(default_factory=list)
    findings: list[DebuggingFindingDraft] = Field(default_factory=list)


class DebuggingFindingResponse(BaseModel):
    finding_id: str
    cookback_attempt_id: str
    instruction_id: str | None = None
    deviation_type: str
    expected_instruction: str | None = None
    reported_action: str | None = None
    possible_explanation: str
    supporting_event_id: str | None = None
    supporting_event_audio_reference: str | None = None
    supporting_event_statement: str | None = None
    evidence_level: str
    verification_status: VerificationStatus
    created_at: datetime


class CookbackAttemptResponse(BaseModel):
    attempt_id: str
    recipe_id: str
    cook_id: str
    cook_name: str | None = None
    family_id: str
    equipment_context: str | None = None
    ingredients_used: list[str] = Field(default_factory=list)
    actual_quantities: dict[str, str] = Field(default_factory=dict)
    actual_steps: list[str] = Field(default_factory=list)
    observed_outcome: str
    difficulty_notes: str | None = None
    evidence_reference: str | None = None
    debugging_summary: str | None = None
    has_sufficient_evidence: bool = True
    follow_up_questions: list[str] = Field(default_factory=list)
    debug_source: str | None = None
    findings: list[DebuggingFindingResponse] = Field(default_factory=list)
    reviewer_id: str | None = None
    reviewer_name: str | None = None
    review_status: ReviewStatus
    review_notes: str | None = None
    created_at: datetime
    updated_at: datetime


class CookbackReviewRequest(BaseModel):
    review_status: Literal[ReviewStatus.APPROVED, ReviewStatus.REJECTED]
    review_notes: str | None = Field(default=None, max_length=1500)


class AdaptationCreateRequest(BaseModel):
    source_context: str = Field(min_length=2, max_length=200)
    target_context: str = Field(min_length=2, max_length=200)
    adaptation_instructions: str | None = Field(default=None, max_length=4000)
    preserved_sensory_cues: list[str] = Field(default_factory=list)
    use_ai: bool = False


class AdaptationModelPayload(BaseModel):
    adaptation_instructions: str = Field(min_length=5, max_length=4000)
    preserved_sensory_cues: list[str] = Field(default_factory=list)


class AdaptationResponse(BaseModel):
    adaptation_id: str
    recipe_id: str
    family_id: str
    source_context: str
    target_context: str
    adaptation_instructions: str
    preserved_sensory_cues: list[str] = Field(default_factory=list)
    source_type: KnowledgeProvenance
    verification_status: VerificationStatus
    created_by: str
    created_at: datetime
