"""Pydantic schemas for Andaaz Calibration Engine, Sensory Observations, and Cooking Events."""

from datetime import datetime
from pydantic import BaseModel, Field

from app.models.enums import (
    CookingEventType,
    KnowledgeProvenance,
    SensoryType,
    VerificationStatus,
)


class CalibrationCreateRequest(BaseModel):
    measurement_name: str = Field(min_length=1, max_length=120)
    original_expression: str = Field(min_length=1, max_length=255)
    unit: str = Field(min_length=1, max_length=40)
    initial_measurement: float = Field(gt=0, le=100_000)
    recipe_id: str | None = Field(default=None, min_length=1)
    instruction_id: str | None = Field(default=None, min_length=1)
    measurement_context: str | None = Field(default=None, max_length=1000)
    evidence_reference: str | None = Field(default=None, max_length=512)


class MeasurementSampleAddRequest(BaseModel):
    value: float = Field(gt=0, le=100_000)
    measurement_context: str | None = Field(default=None, max_length=1000)
    evidence_reference: str | None = Field(default=None, max_length=512)


class CalibrationVerifyRequest(BaseModel):
    verification_status: VerificationStatus


class CalibrationResponse(BaseModel):
    calibration_id: str
    contributor_id: str
    contributor_name: str | None = None
    family_id: str
    recipe_id: str | None = None
    instruction_id: str | None = None
    measurement_name: str
    original_expression: str
    unit: str
    observed_measurements: list[float]
    observed_minimum: float
    observed_maximum: float
    observed_average: float
    sample_count: int
    measurement_context: str | None = None
    evidence_reference: str | None = None
    provenance: KnowledgeProvenance
    verification_status: VerificationStatus
    verified_by: str | None = None
    disclaimer: str = (
        "Personal observed range for this contributor only — never a universal unit conversion."
    )
    created_at: datetime
    updated_at: datetime


class SensoryObservationCreateRequest(BaseModel):
    instruction_id: str | None = Field(default=None, min_length=1)
    sensory_type: SensoryType
    original_expression: str = Field(min_length=1, max_length=255)
    contributor_explanation: str | None = Field(default=None, max_length=2000)
    observable_description: str | None = Field(default=None, max_length=2000)
    audio_reference: str | None = Field(default=None, max_length=512)


class SensoryObservationResponse(BaseModel):
    observation_id: str
    recipe_id: str
    family_id: str
    instruction_id: str | None = None
    contributor_id: str
    contributor_name: str | None = None
    sensory_type: SensoryType
    original_expression: str
    contributor_explanation: str | None = None
    observable_description: str | None = None
    audio_reference: str | None = None
    provenance: KnowledgeProvenance
    verification_status: VerificationStatus
    created_at: datetime


class CookingEventCreateRequest(BaseModel):
    instruction_id: str | None = Field(default=None, min_length=1)
    event_type: CookingEventType
    description: str = Field(min_length=1, max_length=2000)
    original_statement: str | None = Field(default=None, max_length=2000)
    audio_reference: str | None = Field(default=None, max_length=512)
    audio_start_seconds: float | None = Field(default=None, ge=0)
    audio_end_seconds: float | None = Field(default=None, ge=0)


class CookingEventResponse(BaseModel):
    event_id: str
    recipe_id: str
    family_id: str
    instruction_id: str | None = None
    contributor_id: str
    contributor_name: str | None = None
    event_type: CookingEventType
    description: str
    original_statement: str | None = None
    audio_reference: str | None = None
    audio_start_seconds: float | None = None
    audio_end_seconds: float | None = None
    source_type: KnowledgeProvenance
    verification_status: VerificationStatus
    created_at: datetime
