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
from app.schemas.cookback import AdaptationModelPayload, RecipeDebugModelPayload
from app.schemas.knowledge import MissingMemoryAnalysisPayload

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


@dataclass(frozen=True)
class BedrockMissingMemoryResult:
    model_id: str
    payload: MissingMemoryAnalysisPayload


@dataclass(frozen=True)
class BedrockDebugResult:
    model_id: str
    payload: RecipeDebugModelPayload


@dataclass(frozen=True)
class BedrockAdaptationResult:
    model_id: str
    payload: AdaptationModelPayload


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


_MISSING_MEMORY_SYSTEM_PROMPT = """You are the Missing Memory Detector for Andaaz Se, an AI that discovers undocumented cooking knowledge in Indian family recipes.
Analyze the recipe transcript, ingredients, instructions, and existing answered/declined questions.

Return ONLY valid JSON matching this exact structure (no markdown commentary):
{
  "questions": [
    {
      "question": string,
      "reason_for_question": string,
      "knowledge_category": "quantity" | "sensory_cue" | "technique" | "timing" | "equipment" | "other",
      "instruction_step_number": integer | null,
      "ambiguous_phrase": string | null
    }
  ],
  "suggested_calibrations": [string],
  "suggested_sensory_cues": [string]
}

RULES:
1. Identify vague phrases ("thoda sa", "achha ho jaaye", "andaaz se", "ek mutthi", "dheemi aanch", "jab tak khushboo aaye") or missing quantities/techniques/failure cues.
2. NEVER repeat or re-ask questions that are already listed under Existing Questions (pending, answered, declined, unknown, or dismissed).
3. Ask warm, respectful, practical questions aimed at the original cook (max 5 questions).
4. Never invent measurements or claim facts not in the recipe."""

_RECIPE_DEBUGGER_SYSTEM_PROMPT = """You are the Recipe Debugger for Andaaz Se.
Compare a family member's cook-back attempt against the original family recipe, sensory observations, personal calibrations, and recorded family cooking events.

Return ONLY valid JSON matching this exact structure (no markdown commentary):
{
  "summary": string,
  "has_sufficient_evidence": boolean,
  "follow_up_questions": [string],
  "findings": [
    {
      "deviation_type": string,
      "instruction_step_number": integer | null,
      "expected_instruction": string | null,
      "reported_action": string | null,
      "possible_explanation": string,
      "supporting_event_id": string | null,
      "evidence_level": "family_confirmed" | "recipe_instruction" | "general_hypothesis" | "insufficient_evidence"
    }
  ]
}

CRITICAL INTEGRITY RULES:
1. NEVER diagnose a cause with certainty when information is missing. If the attempt lacks key details, set "has_sufficient_evidence": false and ask clarifying questions in "follow_up_questions".
2. Only set "supporting_event_id" to an exact event_id that appeared verbatim in the provided Family Cooking Events list. Otherwise set it to null.
3. Clearly distinguish confirmed family corrections ("family_confirmed") from general hypotheses ("general_hypothesis").
4. Never fabricate timestamps, audio references, or contributor statements."""

_ADAPTATION_SYSTEM_PROMPT = """You are the Context Adaptation assistant for Andaaz Se.
Help adapt an Indian family recipe from one cooking context (e.g., gas stove / earthen pot) to another (e.g., induction / Instant Pot) while preserving the original sensory cues.

Return ONLY valid JSON matching this exact structure:
{
  "adaptation_instructions": string,
  "preserved_sensory_cues": [string]
}

RULES:
1. Preserve all original sensory cues (aroma, colour, consistency, texture) verbatim.
2. Keep the adaptation practical and concise. Never alter or overwrite the original recipe."""


class MissingMemoryAnalyzer(Protocol):
    def analyze_recipe(
        self,
        *,
        recipe_context: str,
        existing_questions: list[str],
    ) -> BedrockMissingMemoryResult: ...


class RecipeDebuggerAI(Protocol):
    def debug_attempt(
        self,
        *,
        recipe_evidence_context: str,
        attempt_context: str,
    ) -> BedrockDebugResult: ...


class Boto3MissingMemoryAnalyzer(_Boto3BedrockClientBase):
    """Amazon Bedrock Runtime adapter for Missing Memory Detector."""

    def __init__(
        self,
        settings: Settings,
        bedrock_client: Any | None = None,
    ) -> None:
        super().__init__(
            settings=settings,
            bedrock_client=bedrock_client,
            feature_label="Amazon Bedrock Missing Memory Detector",
        )

    def analyze_recipe(
        self,
        *,
        recipe_context: str,
        existing_questions: list[str],
    ) -> BedrockMissingMemoryResult:
        existing_block = (
            "\n".join(f"- {q}" for q in existing_questions)
            if existing_questions
            else "(None)"
        )
        user_prompt = (
            f"Recipe & Captured Knowledge:\n{recipe_context}\n\n"
            f"Existing Questions (DO NOT REPEAT):\n{existing_block}"
        )
        validated = self._invoke_converse_json(
            system_prompt=_MISSING_MEMORY_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": [{"text": user_prompt}]}],
            schema_cls=MissingMemoryAnalysisPayload,
            max_tokens=1800,
        )
        return BedrockMissingMemoryResult(model_id=self._model_id, payload=validated)


class Boto3RecipeDebugger(_Boto3BedrockClientBase):
    """Amazon Bedrock Runtime adapter for Recipe Debugger."""

    def __init__(
        self,
        settings: Settings,
        bedrock_client: Any | None = None,
    ) -> None:
        super().__init__(
            settings=settings,
            bedrock_client=bedrock_client,
            feature_label="Amazon Bedrock Recipe Debugger",
        )

    def debug_attempt(
        self,
        *,
        recipe_evidence_context: str,
        attempt_context: str,
    ) -> BedrockDebugResult:
        user_prompt = (
            f"Original Family Recipe & Evidence:\n{recipe_evidence_context}\n\n"
            f"Cook-Back Attempt:\n{attempt_context}"
        )
        validated = self._invoke_converse_json(
            system_prompt=_RECIPE_DEBUGGER_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": [{"text": user_prompt}]}],
            schema_cls=RecipeDebugModelPayload,
            max_tokens=2048,
        )
        return BedrockDebugResult(model_id=self._model_id, payload=validated)


class Boto3AdaptationGenerator(_Boto3BedrockClientBase):
    """Amazon Bedrock Runtime adapter for unverified context adaptations."""

    def __init__(
        self,
        settings: Settings,
        bedrock_client: Any | None = None,
    ) -> None:
        super().__init__(
            settings=settings,
            bedrock_client=bedrock_client,
            feature_label="Amazon Bedrock Context Adaptation",
        )

    def generate_adaptation(
        self,
        *,
        recipe_context: str,
        source_context: str,
        target_context: str,
    ) -> BedrockAdaptationResult:
        user_prompt = (
            f"Original Recipe:\n{recipe_context}\n\n"
            f"Source Context: {source_context}\n"
            f"Target Context: {target_context}"
        )
        validated = self._invoke_converse_json(
            system_prompt=_ADAPTATION_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": [{"text": user_prompt}]}],
            schema_cls=AdaptationModelPayload,
            max_tokens=1500,
        )
        return BedrockAdaptationResult(model_id=self._model_id, payload=validated)
