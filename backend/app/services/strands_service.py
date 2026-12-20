"""AWS Strands Agents integration for Ask Dadi using the existing Google Gemini configuration.

Uses the open-source `strands-agents[gemini]` Python SDK directly with Google Gemini API.
Does NOT use Amazon Bedrock, Amazon S3, AWS credentials, or any additional cloud services.
"""

from collections.abc import Sequence
from dataclasses import dataclass
import json
import logging
import time
from typing import Any, Protocol

from google.genai import errors as genai_errors
from google.genai import types as genai_types
import httpx
from pydantic import ValidationError
from strands import Agent
from strands.models.gemini import GeminiModel
from strands.retry import ModelRetryStrategy
from strands.types.content import Message
from strands.types.exceptions import (
    ContextWindowOverflowException,
    ModelNetworkException,
    ModelThrottledException,
)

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
from app.schemas.assistant import AskDadiHistoryMessage, AskDadiModelPayload
from app.services.gemini_service import _SECRET_FRAGMENT_RE

logger = logging.getLogger(__name__)

STRANDS_PROVIDER_ID = "strands-gemini"

_STRANDS_TIMEOUT_MIN_SECONDS = 5.0
_STRANDS_TIMEOUT_MAX_SECONDS = 120.0
_DEFAULT_MAX_TURNS = 6
_DEFAULT_STRUCTURED_OUTPUT_ATTEMPTS = 2

_ASK_DADI_STRANDS_SYSTEM_PROMPT = """You are "Ask Dadi", a warm, caring, concise family cooking companion for Andaaz Se.

HOW TO WORK:
1. Always search the family cookbook first using `search_family_recipes` before answering any cooking, ingredient, or family-story question.
2. When a relevant recipe is found, call `get_recipe_details` with its exact `recipe_id` so you read the full recorded ingredients, quantities, cooking steps, and family notes.
3. Never ask the user for a family ID and never invent recipe IDs.

PERSONALITY & LANGUAGE:
4. Answer in the same language the family member used (English, Hindi, or Hinglish) whenever possible.
5. Keep answers warm, respectful, simple to read, natural, and concise. Explain cooking steps simply.

STRICT GROUNDING RULES:
6. Base every factual recipe claim strictly on details returned by `search_family_recipes` and `get_recipe_details`.
7. Preserve original quantities, cooking instructions, and traditional Hindi/Hinglish/English expressions verbatim (such as "thoda sa", "andaaz se", "ek mutthi", "dheemi aanch", "swaad anusaar").
8. Never invent missing ingredients, weights, measurements, oven temperatures, cooking times, servings, or extra cooking steps.
9. If you add a brief, general clarifying phrase to explain a step simply, clearly distinguish recorded family recipe facts from general explanation.
10. Never pretend to know an unrecorded family story, memory, or tradition.
11. If the family cookbook does not contain the requested recipe or answer, set `grounded` to false, leave `referenced_recipe_ids` and `source_excerpts` empty, and honestly tell the family member that the recorded cookbook does not have that information yet.
12. When `grounded` is true, only include exact `recipe_id` values and short verbatim `excerpt` snippets from recipes you actually retrieved in this conversation.

Always finish by returning your structured response."""


@dataclass(frozen=True)
class StrandsAssistantResult:
    """Result returned by an Ask Dadi Strands Agent execution."""

    model_id: str
    provider: str
    payload: AskDadiModelPayload


class StrandsAskDadiRunner(Protocol):
    """Protocol for running Ask Dadi via Strands Agents with scoped read-only tools."""

    def answer_question(
        self,
        *,
        question: str,
        tools: Sequence[Any],
        conversation_history: list[AskDadiHistoryMessage],
    ) -> StrandsAssistantResult: ...


def _sanitize_error_detail(raw: str | None) -> str:
    if not raw:
        return "unavailable"
    single_line = " ".join(str(raw).split())
    return _SECRET_FRAGMENT_RE.sub("[REDACTED]", single_line)[:300]


def validate_strands_gemini_settings(settings: Settings) -> tuple[str, str]:
    """Validate shared Gemini settings for Strands without duplicating configuration."""
    if not settings.strands_enabled:
        raise ServiceUnavailableError(
            "The family recipe assistant is not turned on right now."
        )
    if not settings.gemini_enabled:
        raise ServiceUnavailableError(
            "Ask Dadi requires GEMINI_ENABLED=true along with a valid GEMINI_API_KEY and GEMINI_MODEL_ID."
        )
    cleaned_key = (settings.gemini_api_key or "").strip()
    if not cleaned_key or cleaned_key.lower() in _WEAK_GEMINI_KEYS:
        raise ServiceUnavailableError(
            "Ask Dadi is missing a valid Gemini API key configuration."
        )
    cleaned_model = (settings.gemini_model_id or "").strip()
    if not cleaned_model:
        raise ServiceUnavailableError(
            "Ask Dadi is missing its Gemini model configuration."
        )
    if is_deprecated_gemini_model(cleaned_model):
        raise ServiceUnavailableError(
            f"Configured Gemini model '{cleaned_model}' is deprecated or unsupported. "
            "Update GEMINI_MODEL_ID to a supported model such as 'gemini-3.8-flash'."
        )
    if cleaned_model.startswith("models/"):
        cleaned_model = cleaned_model[len("models/") :]
    return cleaned_key, cleaned_model


def build_gemini_model(
    settings: Settings,
    *,
    genai_client: Any | None = None,
) -> tuple[GeminiModel, str]:
    """Build a Strands GeminiModel reusing Andaaz Se's existing Gemini settings."""
    cleaned_key, cleaned_model = validate_strands_gemini_settings(settings)
    bounded_timeout = min(
        _STRANDS_TIMEOUT_MAX_SECONDS,
        max(_STRANDS_TIMEOUT_MIN_SECONDS, float(settings.strands_timeout_seconds)),
    )
    timeout_ms = int(bounded_timeout * 1000)
    params = {
        "temperature": 0.2,
        "max_output_tokens": int(settings.strands_max_output_tokens),
    }

    try:
        if genai_client is not None:
            model = GeminiModel(
                client=genai_client,
                model_id=cleaned_model,
                params=params,
            )
        else:
            model = GeminiModel(
                client_args={
                    "api_key": cleaned_key,
                    "http_options": genai_types.HttpOptions(timeout=timeout_ms),
                },
                model_id=cleaned_model,
                params=params,
            )
    except Exception as exc:
        logger.warning(
            "Failed to initialize Strands GeminiModel (model=%s, error=%s).",
            cleaned_model,
            type(exc).__name__,
        )
        raise ServiceUnavailableError(
            "Could not start the Ask Dadi family recipe assistant right now."
        ) from exc

    return model, cleaned_model


def _to_strands_messages(
    conversation_history: list[AskDadiHistoryMessage],
) -> list[Message]:
    messages: list[Message] = []
    for turn in conversation_history:
        messages.append(
            {
                "role": turn.role,
                "content": [{"text": turn.content}],
            }
        )
    return messages


def _extract_payload_from_result(result: Any) -> AskDadiModelPayload:
    structured = getattr(result, "structured_output", None)
    if isinstance(structured, AskDadiModelPayload):
        return structured
    if structured is not None:
        return AskDadiModelPayload.model_validate(structured)

    # Secondary check: if the model emitted valid JSON text matching AskDadiModelPayload.
    message = getattr(result, "message", None)
    if isinstance(message, dict):
        parts = message.get("content") or []
        text_chunks = [
            block["text"]
            for block in parts
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        ]
        raw_text = "\n".join(text_chunks).strip()
        if raw_text:
            cleaned = raw_text
            if cleaned.startswith("```"):
                lines = cleaned.splitlines()
                if lines and lines[0].startswith("```"):
                    lines = lines[1:]
                if lines and lines[-1].strip() == "```":
                    lines = lines[:-1]
                cleaned = "\n".join(lines).strip()
            try:
                parsed = json.loads(cleaned)
                return AskDadiModelPayload.model_validate(parsed)
            except (json.JSONDecodeError, ValidationError):
                pass

    raise InvalidOperationError(
        "Ask Dadi could not prepare a grounded response in the expected format. Please try asking again."
    )


def _is_timeout_exception(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return True
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        api_status = str(getattr(exc, "status", "") or "").upper()
        return code == 504 or api_status == "DEADLINE_EXCEEDED"
    name = type(exc).__name__.lower()
    return "timeout" in name


def _map_strands_error(exc: Exception, model_id: str, elapsed: float) -> Exception:
    detail = _sanitize_error_detail(str(exc))

    if isinstance(exc, ModelThrottledException):
        logger.warning(
            "Strands Gemini request throttled or unavailable (model=%s, duration_seconds=%.2f, detail=%s).",
            model_id,
            elapsed,
            detail,
        )
        cause = exc.__cause__
        cause_code = getattr(cause, "code", None)
        cause_status = str(getattr(cause, "status", "") or "").upper()
        if cause_code == 429 or "RESOURCE_EXHAUSTED" in cause_status or "429" in detail or "RESOURCE_EXHAUSTED" in detail:
            return QuotaExceededError(
                "Ask Dadi has reached its Gemini usage limit for now. Please try again in a little while."
            )
        return ServiceUnavailableError(
            "Ask Dadi is temporarily busy right now. Please try again shortly."
        )

    if isinstance(exc, ContextWindowOverflowException):
        logger.warning(
            "Strands Gemini context overflow (model=%s, duration_seconds=%.2f).",
            model_id,
            elapsed,
        )
        return InvalidOperationError(
            "This conversation got a bit too long. Please start a new conversation and ask again."
        )

    if _is_timeout_exception(exc):
        logger.warning(
            "Strands Gemini request timed out (model=%s, duration_seconds=%.2f, error=%s).",
            model_id,
            elapsed,
            type(exc).__name__,
        )
        return GatewayTimeoutError(
            "Ask Dadi took too long to answer just now. Please try your question again."
        )

    if isinstance(exc, genai_errors.APIError):
        status_code = getattr(exc, "code", None)
        logger.warning(
            "Gemini API error during Strands Ask Dadi (model=%s, code=%s, duration_seconds=%.2f, detail=%s).",
            model_id,
            status_code,
            elapsed,
            detail,
        )
        if status_code == 429 or "RESOURCE_EXHAUSTED" in detail:
            return QuotaExceededError(
                "Ask Dadi has reached its Gemini usage limit for now. Please try again in a little while."
            )
        if status_code in {401, 403}:
            return ServiceUnavailableError(
                "Ask Dadi could not authenticate with Google Gemini. Please check the Gemini API key configuration."
            )
        if status_code == 404:
            return ServiceUnavailableError(
                f"Configured Gemini model '{model_id}' is unavailable or not found in this project."
            )
        return ServiceUnavailableError(
            "Google Gemini is temporarily unavailable for Ask Dadi right now."
        )

    if isinstance(exc, ModelNetworkException):
        logger.warning(
            "Network error during Strands Ask Dadi (model=%s, duration_seconds=%.2f, detail=%s).",
            model_id,
            elapsed,
            detail,
        )
        return ServiceUnavailableError(
            "Lost connection while waiting for Ask Dadi. Please try again shortly."
        )

    logger.warning(
        "Unexpected error during Strands Ask Dadi (model=%s, duration_seconds=%.2f, error=%s).",
        model_id,
        elapsed,
        type(exc).__name__,
    )
    return ServiceUnavailableError(
        "Ask Dadi could not answer right now. Please try again shortly."
    )


class AskDadiStrandsService:
    """Runs Ask Dadi through a genuine Strands Agent backed by Google Gemini."""

    def __init__(
        self,
        settings: Settings,
        *,
        model: Any | None = None,
        genai_client: Any | None = None,
        model_id_override: str | None = None,
    ) -> None:
        if model is not None:
            # Allows injecting a fake/custom Strands Model in unit tests.
            self._model = model
            self._model_id = (model_id_override or settings.gemini_model_id or "test-model").strip()
        else:
            self._model, self._model_id = build_gemini_model(
                settings, genai_client=genai_client
            )

    def answer_question(
        self,
        *,
        question: str,
        tools: Sequence[Any],
        conversation_history: list[AskDadiHistoryMessage],
    ) -> StrandsAssistantResult:
        history_messages = _to_strands_messages(conversation_history)

        try:
            agent = Agent(
                model=self._model,
                tools=list(tools),
                system_prompt=_ASK_DADI_STRANDS_SYSTEM_PROMPT,
                messages=history_messages,
                callback_handler=None,
                load_tools_from_directory=False,
                retry_strategy=ModelRetryStrategy(max_attempts=1),
                name="AskDadi",
                description="Grounded family cookbook companion for Andaaz Se.",
            )
        except Exception as exc:
            logger.warning(
                "Failed to initialize Strands Agent (model=%s, error=%s).",
                self._model_id,
                type(exc).__name__,
            )
            raise ServiceUnavailableError(
                "Could not initialize the Ask Dadi assistant right now."
            ) from exc

        started = time.monotonic()
        try:
            result = agent(
                question,
                limits={
                    "turns": _DEFAULT_MAX_TURNS,
                    "structured_output_attempts": _DEFAULT_STRUCTURED_OUTPUT_ATTEMPTS,
                },
                structured_output_model=AskDadiModelPayload,
            )
        except (
            QuotaExceededError,
            GatewayTimeoutError,
            ServiceUnavailableError,
            InvalidOperationError,
        ):
            raise
        except Exception as exc:
            raise _map_strands_error(exc, self._model_id, time.monotonic() - started) from exc

        elapsed = time.monotonic() - started
        stop_reason = getattr(result, "stop_reason", None)
        logger.info(
            "Strands Ask Dadi completed (model=%s, stop_reason=%s, duration_seconds=%.2f).",
            self._model_id,
            stop_reason,
            elapsed,
        )

        payload = _extract_payload_from_result(result)
        return StrandsAssistantResult(
            model_id=self._model_id,
            provider=STRANDS_PROVIDER_ID,
            payload=payload,
        )
