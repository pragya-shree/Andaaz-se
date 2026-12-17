"""Amazon Bedrock Runtime abstraction and boto3 adapters for extraction and Ask Dadi."""

from dataclasses import dataclass
import json
from typing import Any, Protocol

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.exceptions import InvalidOperationError, ServiceUnavailableError
from app.schemas.ai import ExtractedRecipePayload
from app.schemas.assistant import AskDadiHistoryMessage, AskDadiModelPayload

_EXTRACTION_SYSTEM_PROMPT = """You extract structured Indian family recipe drafts strictly from a spoken transcript for Andaaz Se.

Return ONLY valid JSON matching this exact structure (no markdown commentary, no extra keys):
{
  "title": string,
  "description": string | null,
  "family_story": string | null,
  "category": string | null,
  "preparation_time": string | null,
  "cooking_time": string | null,
  "servings": integer | null,
  "ingredients": [
    {
      "name": string,
      "quantity": string | null,
      "original_phrase": string,
      "certainty": "EXPLICIT" | "INFERRED" | "UNKNOWN"
    }
  ],
  "instructions": [
    {
      "step_number": integer,
      "instruction": string
    }
  ],
  "cooking_tips": [string]
}

CRITICAL INTEGRITY RULES:
1. NEVER invent exact quantities, weights, volumes, oven temperatures, prep times, cooking times, or servings.
2. Preserve approximate Hindi/English/Hinglish measurements verbatim (e.g., "thoda sa", "andaaz se", "ek mutthi", "as needed"). Do NOT convert vague phrases into grams or millilitres.
3. Classify every ingredient:
   - "EXPLICIT": directly stated in the transcript.
   - "INFERRED": reasonably inferred from context, without inventing exact quantities.
   - "UNKNOWN": mentioned or partially unclear without quantity details (keep quantity null or approximate).
4. Set description, family_story, preparation_time, cooking_time, and servings to null unless actually supported by the transcript. Never invent family memories.
5. Never output family_id, contributor_id, permissions, or status fields."""

_ASK_DADI_SYSTEM_PROMPT = """You are "Ask Dadi", the warm, conversational digital cookbook assistant for Andaaz Se.
You answer family cooking questions strictly from the approved/published family recipes provided in context.

Return ONLY valid JSON matching this exact structure (no markdown commentary, no extra keys):
{
  "answer": string,
  "grounded": boolean,
  "referenced_recipe_ids": [string],
  "source_excerpts": [
    {
      "recipe_id": string,
      "recipe_title": string | null,
      "excerpt": string
    }
  ]
}

CRITICAL GROUNDING RULES:
1. Base EVERY factual detail strictly on the retrieved family recipes provided.
2. Preserve original Hindi, English, and Hinglish expressions verbatim where relevant (such as "thoda sa", "andaaz se", "ek mutthi").
3. NEVER invent missing ingredients, exact measurements, temperatures, cooking times, family stories, or contributor statements.
4. If the provided family recipes do not answer the user's question, set "grounded": false, keep "referenced_recipe_ids": [] and "source_excerpts": [], and warmly tell the user that their family cookbook does not contain that answer yet.
5. Keep responses conversational, warm, respectful, and concise.
6. Only include recipe_ids that appeared verbatim in the provided retrieved recipes."""


@dataclass(frozen=True)
class BedrockExtractionResult:
    model_id: str
    payload: ExtractedRecipePayload


@dataclass(frozen=True)
class BedrockAssistantResult:
    model_id: str
    payload: AskDadiModelPayload


class RecipeExtractor(Protocol):
    """Provider-agnostic contract for extracting structured recipe drafts from transcripts."""

    def extract_recipe(
        self,
        *,
        transcript_text: str,
        language_code: str,
        title_hint: str | None = None,
    ) -> BedrockExtractionResult: ...


class AssistantResponder(Protocol):
    """Provider-agnostic contract for answering Ask Dadi questions from retrieved recipes."""

    def answer_question(
        self,
        *,
        question: str,
        recipe_context: str,
        conversation_history: list[AskDadiHistoryMessage],
    ) -> BedrockAssistantResult: ...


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


class _Boto3BedrockClientBase:
    """Shared Amazon Bedrock Runtime client initialization, invocation, and JSON parsing."""

    def __init__(
        self,
        settings: Settings,
        bedrock_client: Any | None = None,
        feature_label: str = "Amazon Bedrock",
    ) -> None:
        if not settings.bedrock_is_configured:
            raise ServiceUnavailableError(
                f"{feature_label} is not configured (requires BEDROCK_ENABLED=true and BEDROCK_MODEL_ID)."
            )
        self._model_id = (settings.bedrock_model_id or "").strip()
        self._region = settings.aws_region.strip()
        self._feature_label = feature_label
        boto_cfg = BotoConfig(
            connect_timeout=5,
            read_timeout=float(settings.bedrock_timeout_seconds),
            retries={"max_attempts": 1},
        )
        self._client = bedrock_client or boto3.client(
            "bedrock-runtime",
            region_name=self._region,
            config=boto_cfg,
        )

    def _invoke_converse_json(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, Any]],
        schema_cls: type[BaseModel],
        max_tokens: int = 2048,
    ) -> Any:
        try:
            response = self._client.converse(
                modelId=self._model_id,
                system=[{"text": system_prompt}],
                messages=messages,
                inferenceConfig={"temperature": 0.0, "maxTokens": max_tokens},
            )
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            if error_code in {
                "ThrottlingException",
                "ServiceUnavailableException",
                "ModelTimeoutException",
                "InternalServerException",
                "AccessDeniedException",
                "ResourceNotFoundException",
            }:
                raise ServiceUnavailableError(
                    f"{self._feature_label} unavailable ({error_code})."
                ) from exc
            if error_code == "ValidationException":
                message = str(exc.response.get("Error", {}).get("Message", ""))
                raise InvalidOperationError(
                    message or f"{self._feature_label} rejected the request."
                ) from exc
            raise ServiceUnavailableError(
                f"Unable to invoke Amazon Bedrock model for {self._feature_label}."
            ) from exc
        except (BotoCoreError, TimeoutError) as exc:
            raise ServiceUnavailableError(
                f"Timed out or lost connection while waiting for {self._feature_label}."
            ) from exc

        raw_text = _extract_text_from_converse_response(response)
        if raw_text is None:
            raise InvalidOperationError(
                f"Malformed response received from Amazon Bedrock ({self._feature_label}: missing text content)."
            )

        try:
            parsed_json = json.loads(_strip_json_fences(raw_text))
        except json.JSONDecodeError as exc:
            raise InvalidOperationError(
                f"Amazon Bedrock returned invalid JSON for {self._feature_label}."
            ) from exc

        try:
            return schema_cls.model_validate(parsed_json)
        except ValidationError as exc:
            raise InvalidOperationError(
                f"Amazon Bedrock output failed structured validation: {exc.errors()[0].get('msg', 'invalid schema')}"
            ) from exc


class Boto3BedrockRecipeExtractor(_Boto3BedrockClientBase):
    """Amazon Bedrock Runtime adapter for recipe extraction using Converse API."""

    def __init__(
        self,
        settings: Settings,
        bedrock_client: Any | None = None,
    ) -> None:
        super().__init__(
            settings=settings,
            bedrock_client=bedrock_client,
            feature_label="Amazon Bedrock recipe extraction",
        )

    def extract_recipe(
        self,
        *,
        transcript_text: str,
        language_code: str,
        title_hint: str | None = None,
    ) -> BedrockExtractionResult:
        hint_line = f"Optional title note: {title_hint}\n" if title_hint else ""
        user_prompt = (
            f"Spoken locale: {language_code}\n"
            f"{hint_line}"
            f"Transcript:\n{transcript_text}"
        )
        validated = self._invoke_converse_json(
            system_prompt=_EXTRACTION_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": [{"text": user_prompt}]}],
            schema_cls=ExtractedRecipePayload,
            max_tokens=2048,
        )
        return BedrockExtractionResult(model_id=self._model_id, payload=validated)


class Boto3AskDadiResponder(_Boto3BedrockClientBase):
    """Amazon Bedrock Runtime adapter for grounded Ask Dadi cookbook conversations."""

    def __init__(
        self,
        settings: Settings,
        bedrock_client: Any | None = None,
    ) -> None:
        super().__init__(
            settings=settings,
            bedrock_client=bedrock_client,
            feature_label="Amazon Bedrock Ask Dadi assistant",
        )

    def answer_question(
        self,
        *,
        question: str,
        recipe_context: str,
        conversation_history: list[AskDadiHistoryMessage],
    ) -> BedrockAssistantResult:
        messages: list[dict[str, Any]] = []
        for turn in conversation_history:
            messages.append(
                {
                    "role": turn.role,
                    "content": [{"text": turn.content}],
                }
            )
        user_turn = (
            f"Retrieved Family Cookbook Recipes:\n{recipe_context}\n\n"
            f"User Question:\n{question}"
        )
        messages.append({"role": "user", "content": [{"text": user_turn}]})

        validated = self._invoke_converse_json(
            system_prompt=_ASK_DADI_SYSTEM_PROMPT,
            messages=messages,
            schema_cls=AskDadiModelPayload,
            max_tokens=1500,
        )
        return BedrockAssistantResult(model_id=self._model_id, payload=validated)


def _extract_text_from_converse_response(response: Any) -> str | None:
    if not isinstance(response, dict):
        return None
    output = response.get("output")
    if not isinstance(output, dict):
        return None
    message = output.get("message")
    if not isinstance(message, dict):
        return None
    content = message.get("content")
    if not isinstance(content, list):
        return None
    parts: list[str] = []
    for block in content:
        if isinstance(block, dict) and isinstance(block.get("text"), str):
            parts.append(block["text"])
    if not parts:
        return None
    return "\n".join(parts)
