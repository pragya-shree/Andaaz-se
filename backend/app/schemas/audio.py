from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import AudioUploadStatus, TranscriptionStatus


class AudioUploadUrlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    family_id: str = Field(min_length=1)
    recipe_id: str | None = Field(default=None, min_length=1)
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=3, max_length=120)
    size_bytes: int = Field(ge=1)

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Filename cannot be blank.")
        return cleaned

    @field_validator("content_type")
    @classmethod
    def normalize_content_type(cls, value: str) -> str:
        cleaned = value.split(";")[0].strip().lower()
        if not cleaned:
            raise ValueError("Content type cannot be blank.")
        return cleaned


class AudioUploadUrlResponse(BaseModel):
    audio_id: str
    upload_url: str
    method: str = "PUT"
    required_headers: dict[str, str]
    expires_in_seconds: int
    status: AudioUploadStatus


class AudioConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audio_id: str = Field(min_length=1)
    recipe_id: str | None = Field(default=None, min_length=1)


class AudioRecordingResponse(BaseModel):
    """Public metadata for an audio recording; omits raw S3 object keys."""

    audio_id: str
    family_id: str
    uploader_id: str
    recipe_id: str | None = None
    original_filename: str
    content_type: str
    declared_size_bytes: int
    verified_size_bytes: int | None = None
    status: AudioUploadStatus
    created_at: datetime
    confirmed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class AudioPlaybackUrlResponse(BaseModel):
    audio_id: str
    playback_url: str
    expires_in_seconds: int
    content_type: str


class AudioCleanupResponse(BaseModel):
    deleted_count: int
    s3_objects_deleted: int


class AudioTranscribeRequest(BaseModel):
    """Explicit transcription request; rejects unsupported or guessed languages."""

    model_config = ConfigDict(extra="forbid")

    language_code: str = Field(min_length=2, max_length=16)

    @field_validator("language_code")
    @classmethod
    def validate_language_code(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("language_code cannot be blank.")
        return cleaned


class TranscriptionJobResponse(BaseModel):
    """Public transcription status and preserved transcript; omits raw S3 locations."""

    job_id: str
    audio_id: str
    recipe_id: str | None = None
    status: TranscriptionStatus
    language_code: str
    detected_language: str | None = None
    transcript_text: str | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
