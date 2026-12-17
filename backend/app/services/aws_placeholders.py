"""Service interfaces for incremental AWS integration in future phases.

Phase 1 defines clean abstractions only; no AWS SDK calls or simulated AI outputs
are implemented here.
"""

from typing import Protocol


class AuthProvider(Protocol):
    """Abstraction for user identity verification (future: Amazon Cognito)."""

    def verify_token(self, token: str) -> dict[str, str]: ...


class AudioStorageService(Protocol):
    """Abstraction for preserving original recipe recordings (future: Amazon S3)."""

    def generate_upload_target(self, family_id: str, recipe_id: str, content_type: str) -> dict[str, str]: ...


class TranscriptionService(Protocol):
    """Abstraction for multilingual speech-to-text (future: Amazon Transcribe)."""

    def start_transcription(self, audio_reference: str, language_code: str) -> str: ...


class RecipeExtractionService(Protocol):
    """Abstraction for structured recipe extraction (future: Amazon Bedrock)."""

    def extract_recipe(self, transcript: str, language_code: str) -> dict[str, object]: ...
