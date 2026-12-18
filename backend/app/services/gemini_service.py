"""Google Gemini Developer API adapter for direct audio-to-recipe extraction."""

from dataclasses import dataclass
import json
import logging
import re
import time
from typing import Any, Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import ValidationError

from app.core.config import (
    _WEAK_GEMINI_KEYS,
    Settings,
    is_deprecated_gemini_model,
)
from app.core.exceptions import (
    GatewayTimeoutError,
    InvalidOperationError,
    QuotaExceededError,
    ServiceUnavailableError,
)
from app.schemas.ai import (
    ExtractedRecipePayload,
    GeminiExtractedRecipeModelPayload,
    GeminiModelCheckResponse,
)

logger = logging.getLogger(__name__)

_GEMINI_RECIPE_SYSTEM_PROMPT = """You listen to spoken Indian family recipe recordings in Hindi, Hinglish, or English (including natural code-switching) and return a structured recipe JSON for Andaaz Se.

Return ONLY valid JSON matching the requested schema.

CRITICAL INTEGRITY RULES:
1. Extract ONLY what the speaker actually says: recipe title, ingredients, quantities (ONLY when explicitly mentioned), cooking instructions in the order spoken, optional cooking tips, optional family story, and the verbatim original_transcript in the speaker's words.
2. NEVER invent ingredients, exact weights/volumes, temperatures, preparation times, cooking times, servings, or cooking instructions.
3. Preserve approximate measurements verbatim (e.g., "thoda sa", "andaaz se", "ek mutthi", "chutki bhar", "swaad anusaar") in original_phrase and quantity. Do NOT convert vague phrases into grams, millilitres, or cups.
4. For each ingredient:
   - "EXPLICIT": directly stated with its amount or phrase in the audio.
   - "INFERRED": mentioned or implied in context without inventing a numeric quantity (keep quantity null unless stated).
   - "UNKNOWN": mentioned without a clear quantity (set quantity to null).
5. Number cooking instructions sequentially starting from 1 in the exact spoken order.
6. Set description, category, preparation_time, cooking_time, servings, and family_story to null unless spoken in the recording.
7. If no clear dish name is spoken, set title to a brief faithful phrase from the recording (e.g., "Spoken Family Recipe")."""


@dataclass(frozen=True)
class GeminiAudioExtractionResult:
    model_id: str
    original_transcript: str | None
    payload: ExtractedRecipePayload


class DirectAudioExtractor(Protocol):
    """Contract for extracting structured recipe drafts directly from recorded audio."""

    def extract_from_audio(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        language_hint: str,
    ) -> GeminiAudioExtractionResult: ...

    def verify_model_availability(self) -> GeminiModelCheckResponse: ...


_SECRET_FRAGMENT_RE = re.compile(r"(AIza[0-9A-Za-z\-_]{10,}|key=[^&\s]+)", re.IGNORECASE)


_GEMINI_TIMEOUT_MIN_SECONDS = 5.0
_GEMINI_TIMEOUT_MAX_SECONDS = 180.0
_GEMINI_MAX_ATTEMPTS = 2  # initial request + at most one controlled retry on 504/timeout


def _sanitize_api_error_details(exc: genai_errors.APIError) -> tuple[str | None, str | None]:
    """Extract sanitized Gemini status and message without leaking keys, audio, or recipe text."""
    api_status = getattr(exc, "status", None)
    status_str = str(api_status).strip() if api_status else None
    raw_message = getattr(exc, "message", None)
    if not isinstance(raw_message, str) or not raw_message.strip():
        return status_str, None
    single_line = " ".join(raw_message.split())
    redacted = _SECRET_FRAGMENT_RE.sub("[REDACTED]", single_line)
    return status_str, redacted[:300]


def _is_retryable_timeout_error(exc: Exception) -> bool:
    """Return True only for 504 DEADLINE_EXCEEDED or socket/client timeout exceptions."""
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        api_status = str(getattr(exc, "status", "") or "").upper()
        return code == 504 or api_status == "DEADLINE_EXCEEDED"
    if isinstance(exc, TimeoutError):
        return True
    return "timeout" in type(exc).__name__.lower()


def _strip_json_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


class GeminiAudioExtractor:
    """Google Gen AI SDK implementation sending inline audio bytes to Gemini."""

    def __init__(
        self,
        settings: Settings,
        genai_client: Any | None = None,
    ) -> None:
        if not settings.gemini_enabled:
            raise ServiceUnavailableError(
                "Automatic recipe extraction is not turned on right now."
            )
        cleaned_key = (settings.gemini_api_key or "").strip()
        if not cleaned_key or cleaned_key.lower() in _WEAK_GEMINI_KEYS:
            raise ServiceUnavailableError(
                "Automatic recipe extraction is missing a valid Gemini API key configuration."
            )
        cleaned_model = (settings.gemini_model_id or "").strip()
        if not cleaned_model:
            raise ServiceUnavailableError(
                "Automatic recipe extraction is missing its Gemini model configuration."
            )
        if is_deprecated_gemini_model(cleaned_model):
            raise ServiceUnavailableError(
                f"Configured Gemini model '{cleaned_model}' is deprecated or unsupported. "
                "Update GEMINI_MODEL_ID to a supported audio-capable free-tier model such as 'gemini-3.8-flash'."
            )

        if cleaned_model.startswith("models/"):
            cleaned_model = cleaned_model[len("models/") :]

        self._model_id = cleaned_model
        bounded_timeout_seconds = min(
            _GEMINI_TIMEOUT_MAX_SECONDS,
            max(_GEMINI_TIMEOUT_MIN_SECONDS, float(settings.gemini_timeout_seconds)),
        )
        self._retry_backoff_seconds = min(
            10.0,
            max(0.0, float(settings.gemini_retry_backoff_seconds)),
        )
        timeout_ms = int(bounded_timeout_seconds * 1000)
        self._client = genai_client or genai.Client(
            api_key=cleaned_key,
            http_options=genai_types.HttpOptions(timeout=timeout_ms),
        )

    def verify_model_availability(self) -> GeminiModelCheckResponse:
        """Check via zero-token metadata lookup whether the configured model is accessible."""
        try:
            model_info = self._client.models.get(model=self._model_id)
        except genai_errors.APIError as exc:
            status_code = getattr(exc, "code", None)
            api_status, sanitized_message = _sanitize_api_error_details(exc)
            logger.warning(
                "Gemini model availability check failed (model=%s, code=%s, status=%s, detail=%s).",
                self._model_id,
                status_code,
                api_status,
                sanitized_message or "unavailable",
            )
            if status_code == 429 or "RESOURCE_EXHAUSTED" in str(exc):
                raise QuotaExceededError(
                    "Google Gemini quota or rate limit was reached while checking model availability."
                ) from exc
            if status_code in {401, 403}:
                raise ServiceUnavailableError(
                    "Gemini API key is invalid or does not have free-tier access to the configured model."
                ) from exc
            if status_code == 404:
                raise ServiceUnavailableError(
                    f"Configured Gemini model '{self._model_id}' is unavailable or not found in this project."
                ) from exc
            raise ServiceUnavailableError(
                f"Could not verify Gemini model '{self._model_id}' right now."
            ) from exc
        except (TimeoutError, OSError) as exc:
            logger.warning(
                "Network/timeout error checking Gemini model availability: %s",
                type(exc).__name__,
            )
            raise ServiceUnavailableError(
                "Timed out or lost connection while verifying the configured Gemini model."
            ) from exc

        raw_actions = getattr(model_info, "supported_actions", None)
        supported_actions = (
            [str(action).lower() for action in raw_actions]
            if isinstance(raw_actions, (list, tuple))
            else []
        )
        # If SDK returns supported_actions metadata, enforce generateContent capability.
        supports_generate_content = (
            True if not supported_actions else "generatecontent" in supported_actions
        )
        if not supports_generate_content:
            raise ServiceUnavailableError(
                f"Configured Gemini model '{self._model_id}' does not support generateContent audio extraction."
            )

        return GeminiModelCheckResponse(
            configured=True,
            available=True,
            model_id=self._model_id,
            supports_generate_content=True,
            detail=f"Model '{self._model_id}' is reachable and supports generateContent.",
        )

    def extract_from_audio(
        self,
        *,
        audio_bytes: bytes,
        mime_type: str,
        language_hint: str,
    ) -> GeminiAudioExtractionResult:
        clean_language = language_hint.strip() or "Hinglish"
        audio_size_bytes = len(audio_bytes)
        prompt_text = (
            f"Spoken language preference: {clean_language}.\n"
            "Listen carefully to this family recipe audio and extract only the stated "
            "recipe name, ingredients, quantities if explicitly mentioned, cooking steps "
            "in spoken order, optional tips, optional family story, and original_transcript."
        )
        request_config = genai_types.GenerateContentConfig(
            system_instruction=_GEMINI_RECIPE_SYSTEM_PROMPT,
            temperature=0.0,
            max_output_tokens=2048,
            response_mime_type="application/json",
            response_json_schema=GeminiExtractedRecipeModelPayload.model_json_schema(),
        )
        request_contents = [
            genai_types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
            prompt_text,
        ]

        overall_started = time.monotonic()
        response: Any = None
        completed_attempts = 0

        for attempt in range(1, _GEMINI_MAX_ATTEMPTS + 1):
            completed_attempts = attempt
            attempt_started = time.monotonic()
            try:
                response = self._client.models.generate_content(
                    model=self._model_id,
                    contents=request_contents,
                    config=request_config,
                )
                break
            except genai_errors.APIError as exc:
                attempt_elapsed = time.monotonic() - attempt_started
                status_code = getattr(exc, "code", None)
                api_status, sanitized_message = _sanitize_api_error_details(exc)

                if _is_retryable_timeout_error(exc):
                    if attempt < _GEMINI_MAX_ATTEMPTS:
                        logger.warning(
                            "Gemini audio extraction timed out; retrying once "
                            "(model=%s, mime_type=%s, audio_size_bytes=%d, attempt=%d/%d, "
                            "duration_seconds=%.2f, code=%s, status=%s).",
                            self._model_id,
                            mime_type,
                            audio_size_bytes,
                            attempt,
                            _GEMINI_MAX_ATTEMPTS,
                            attempt_elapsed,
                            status_code,
                            api_status or "DEADLINE_EXCEEDED",
                        )
                        if self._retry_backoff_seconds > 0:
                            time.sleep(self._retry_backoff_seconds)
                        continue

                    logger.warning(
                        "Gemini audio extraction timed out after %d attempts "
                        "(model=%s, mime_type=%s, audio_size_bytes=%d, total_duration_seconds=%.2f, "
                        "code=%s, status=%s, detail=%s).",
                        attempt,
                        self._model_id,
                        mime_type,
                        audio_size_bytes,
                        time.monotonic() - overall_started,
                        status_code,
                        api_status or "DEADLINE_EXCEEDED",
                        sanitized_message or "deadline expired",
                    )
                    raise GatewayTimeoutError(
                        "Preparing your recipe took too long just now. Your recording is safe here, "
                        "and you can try again or add the recipe details yourself."
                    ) from exc

                logger.warning(
                    "Gemini API error during audio extraction "
                    "(model=%s, mime_type=%s, audio_size_bytes=%d, attempt=%d, "
                    "duration_seconds=%.2f, code=%s, status=%s, detail=%s).",
                    self._model_id,
                    mime_type,
                    audio_size_bytes,
                    attempt,
                    attempt_elapsed,
                    status_code,
                    api_status,
                    sanitized_message or "unavailable",
                )
                if status_code == 429 or "RESOURCE_EXHAUSTED" in str(exc):
                    raise QuotaExceededError(
                        "Google Gemini quota or rate limit was reached right now. Please add the recipe details yourself or try again shortly."
                    ) from exc
                if status_code == 400:
                    raise InvalidOperationError(
                        f"Configured Gemini model '{self._model_id}' rejected the audio input or structured schema."
                    ) from exc
                if status_code in {401, 403}:
                    raise ServiceUnavailableError(
                        "Google Gemini authentication or free-tier model access is unavailable."
                    ) from exc
                if status_code == 404:
                    raise ServiceUnavailableError(
                        f"Configured Gemini model '{self._model_id}' is unavailable or not found in this project."
                    ) from exc
                raise ServiceUnavailableError(
                    "Google Gemini is temporarily unavailable right now."
                ) from exc
            except Exception as exc:
                attempt_elapsed = time.monotonic() - attempt_started
                if _is_retryable_timeout_error(exc):
                    if attempt < _GEMINI_MAX_ATTEMPTS:
                        logger.warning(
                            "Gemini client request timed out; retrying once "
                            "(model=%s, mime_type=%s, audio_size_bytes=%d, attempt=%d/%d, "
                            "duration_seconds=%.2f, error=%s).",
                            self._model_id,
                            mime_type,
                            audio_size_bytes,
                            attempt,
                            _GEMINI_MAX_ATTEMPTS,
                            attempt_elapsed,
                            type(exc).__name__,
                        )
                        if self._retry_backoff_seconds > 0:
                            time.sleep(self._retry_backoff_seconds)
                        continue

                    logger.warning(
                        "Gemini client request timed out after %d attempts "
                        "(model=%s, mime_type=%s, audio_size_bytes=%d, total_duration_seconds=%.2f, error=%s).",
                        attempt,
                        self._model_id,
                        mime_type,
                        audio_size_bytes,
                        time.monotonic() - overall_started,
                        type(exc).__name__,
                    )
                    raise GatewayTimeoutError(
                        "Preparing your recipe took too long just now. Your recording is safe here, "
                        "and you can try again or add the recipe details yourself."
                    ) from exc

                logger.warning(
                    "Unexpected error invoking Gemini client "
                    "(model=%s, mime_type=%s, audio_size_bytes=%d, attempt=%d, duration_seconds=%.2f, error=%s).",
                    self._model_id,
                    mime_type,
                    audio_size_bytes,
                    attempt,
                    attempt_elapsed,
                    type(exc).__name__,
                )
                raise ServiceUnavailableError(
                    "Could not prepare the recipe automatically right now."
                ) from exc

        logger.info(
            "Gemini audio extraction completed "
            "(model=%s, mime_type=%s, audio_size_bytes=%d, attempts=%d, duration_seconds=%.2f).",
            self._model_id,
            mime_type,
            audio_size_bytes,
            completed_attempts,
            time.monotonic() - overall_started,
        )

        raw_text = getattr(response, "text", None)
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise InvalidOperationError(
                "Gemini returned an empty response instead of recipe details."
            )

        try:
            parsed_json = json.loads(_strip_json_fences(raw_text))
        except json.JSONDecodeError as exc:
            raise InvalidOperationError(
                "Gemini returned invalid JSON for recipe extraction."
            ) from exc

        try:
            validated = GeminiExtractedRecipeModelPayload.model_validate(parsed_json)
        except ValidationError as exc:
            raise InvalidOperationError(
                f"Gemini returned an invalid recipe structure: {exc.errors()[0].get('msg', 'validation failed')}"
            ) from exc

        structured_payload = ExtractedRecipePayload.model_validate(
            validated.model_dump(exclude={"original_transcript"})
        )
        return GeminiAudioExtractionResult(
            model_id=self._model_id,
            original_transcript=validated.original_transcript,
            payload=structured_payload,
        )
