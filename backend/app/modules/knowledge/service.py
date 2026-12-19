"""Domain business logic for Missing Memory Detector adaptive Q&A."""

import hashlib
import re
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import utc_now
from app.core.exceptions import InvalidOperationError, NotFoundError
from app.models.domain import AudioRecording, KnowledgeQuestion, Recipe, User
from app.models.enums import KnowledgeProvenance, QuestionStatus
from app.repositories.interfaces import FamilyRepository, RecipeRepository
from app.schemas.knowledge import (
    KnowledgeAnalysisResponse,
    KnowledgeQuestionAnswerRequest,
    KnowledgeQuestionDeclineRequest,
    KnowledgeQuestionResponse,
    MissingKnowledgeQuestionDraft,
    MissingMemoryAnalysisPayload,
)
from app.services.bedrock_service import MissingMemoryAnalyzer

_VAGUE_PATTERNS: list[tuple[re.Pattern[str], str, str, str]] = [
    (
        re.compile(r"\b(mutthi|chutki|katori|spoon|andaaz se|andaz se|thoda sa|thodi si)\b", re.I),
        "quantity",
        "Approximately how much does '{phrase}' measure in your hand or utensil, and what happens if you add slightly more or less?",
        "Contains subjective personal measurement '{phrase}' without observed calibration.",
    ),
    (
        re.compile(r"\b(achha ho jaaye|accha ho jaye|pak jaaye|ready|done)\b", re.I),
        "sensory_cue",
        "How do you know it has reached '{phrase}' — what colour, aroma, or texture change do you look for?",
        "Ambiguous completion cue '{phrase}' lacks observable sensory markers.",
    ),
    (
        re.compile(r"\b(khushboo|aroma|bhuno|bhunna|tel chhod|ghee chhod)\b", re.I),
        "sensory_cue",
        "What colour and aroma signal that this step is ready, and what happens if you stop too early?",
        "Relies on sensory judgement ('{phrase}') that a new cook may not recognize.",
    ),
    (
        re.compile(r"\b(aadha rehne|thick|gaadha|naram|soft|consistency)\b", re.I),
        "technique",
        "What flame level and visual consistency indicate this step is complete without sticking or burning?",
        "Requires heat control and consistency judgement ('{phrase}').",
    ),
]


def normalize_question_hash(question: str) -> str:
    normalized = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", question.lower())).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _heuristic_analyze(recipe: Recipe) -> MissingMemoryAnalysisPayload:
    drafts: list[MissingKnowledgeQuestionDraft] = []
    suggested_calibrations: list[str] = []
    suggested_sensory: list[str] = []

    for ing in recipe.ingredients:
        phrase = f"{ing.original_phrase} {ing.quantity}".lower()
        if any(tok in phrase for tok in ("mutthi", "chutki", "katori", "thoda", "andaaz", "not specified")):
            drafts.append(
                MissingKnowledgeQuestionDraft(
                    question=f"For {ing.name} ('{ing.original_phrase}'), how much do you usually take in your own hand or spoon?",
                    reason_for_question=f"Ingredient '{ing.name}' uses a subjective or unspecified quantity ('{ing.original_phrase}').",
                    knowledge_category="quantity",
                    ambiguous_phrase=ing.original_phrase,
                )
            )
            suggested_calibrations.append(f"{ing.name}: {ing.original_phrase}")

    for step in recipe.instructions:
        for pattern, category, q_tmpl, r_tmpl in _VAGUE_PATTERNS:
            match = pattern.search(step.instruction)
            if match:
                phrase = match.group(0)
                drafts.append(
                    MissingKnowledgeQuestionDraft(
                        question=q_tmpl.format(phrase=phrase),
                        reason_for_question=r_tmpl.format(phrase=phrase),
                        knowledge_category=category,
                        instruction_step_number=step.step_number,
                        ambiguous_phrase=phrase,
                    )
                )
                if category == "sensory_cue":
                    suggested_sensory.append(f"Step {step.step_number}: {phrase}")
                break

    if not drafts and recipe.original_transcript:
        for pattern, category, q_tmpl, r_tmpl in _VAGUE_PATTERNS:
            match = pattern.search(recipe.original_transcript)
            if match:
                phrase = match.group(0)
                drafts.append(
                    MissingKnowledgeQuestionDraft(
                        question=q_tmpl.format(phrase=phrase),
                        reason_for_question=r_tmpl.format(phrase=phrase),
                        knowledge_category=category,
                        ambiguous_phrase=phrase,
                    )
                )

    return MissingMemoryAnalysisPayload(
        questions=drafts[:5],
        suggested_calibrations=list(dict.fromkeys(suggested_calibrations))[:5],
        suggested_sensory_cues=list(dict.fromkeys(suggested_sensory))[:5],
    )


def _to_question_response(q: KnowledgeQuestion) -> KnowledgeQuestionResponse:
    return KnowledgeQuestionResponse(
        question_id=q.question_id,
        recipe_id=q.recipe_id,
        family_id=q.family_id,
        instruction_id=q.instruction_id,
        question=q.question,
        reason_for_question=q.reason_for_question,
        knowledge_category=q.knowledge_category,
        status=q.status,
        contributor_id=q.contributor_id,
        response_text=q.response_text,
        response_audio_reference=q.response_audio_reference,
        provenance=q.provenance,
        created_at=q.created_at,
        resolved_at=q.resolved_at,
    )


class KnowledgeService:
    def __init__(
        self,
        families: FamilyRepository,
        recipes: RecipeRepository,
        analyzer: MissingMemoryAnalyzer | None,
        settings: Settings,
        db: Session,
    ) -> None:
        self._families = families
        self._recipes = recipes
        self._analyzer = analyzer
        self._settings = settings
        self._db = db

    def _require_recipe_member(self, recipe_id: str, user: User) -> Recipe:
        recipe = self._recipes.get_by_id(recipe_id)
        if recipe is None:
            raise NotFoundError("Recipe not found.")
        if self._families.get_membership(recipe.family_id, user.user_id) is None:
            raise NotFoundError("Recipe not found.")
        return recipe

    def _build_recipe_context(self, recipe: Recipe) -> str:
        lines = [f"Title: {recipe.title}", f"Language: {recipe.original_language}"]
        if recipe.original_transcript:
            lines.append(f"Original Transcript: {recipe.original_transcript}")
        if recipe.ingredients:
            lines.append("Ingredients:")
            for ing in recipe.ingredients:
                lines.append(f"- {ing.name} | qty: {ing.quantity} | phrase: {ing.original_phrase}")
        if recipe.instructions:
            lines.append("Instructions:")
            for step in recipe.instructions:
                lines.append(f"Step {step.step_number}: {step.instruction}")
        return "\n".join(lines)

    def analyze_recipe(self, recipe_id: str, user: User) -> KnowledgeAnalysisResponse:
        recipe = self._require_recipe_member(recipe_id, user)
        existing_rows = (
            self._db.query(KnowledgeQuestion)
            .filter(KnowledgeQuestion.recipe_id == recipe_id)
            .all()
        )
        existing_hashes = {r.normalized_question_hash for r in existing_rows}
        existing_texts = [r.question for r in existing_rows]

        analysis_source = "heuristic_fallback"
        if self._analyzer is not None and self._settings.bedrock_is_configured:
            result = self._analyzer.analyze_recipe(
                recipe_context=self._build_recipe_context(recipe),
                existing_questions=existing_texts,
            )
            payload = result.payload
            analysis_source = "bedrock"
        else:
            payload = _heuristic_analyze(recipe)

        step_map = {step.step_number: step.instruction_id for step in recipe.instructions}
        created_count = 0
        skipped_count = 0

        for draft in payload.questions:
            q_hash = normalize_question_hash(draft.question)
            if q_hash in existing_hashes:
                skipped_count += 1
                continue
            existing_hashes.add(q_hash)
            instruction_id = (
                step_map.get(draft.instruction_step_number)
                if draft.instruction_step_number is not None
                else None
            )
            row = KnowledgeQuestion(
                recipe_id=recipe_id,
                family_id=recipe.family_id,
                instruction_id=instruction_id,
                question=draft.question.strip(),
                normalized_question_hash=q_hash,
                reason_for_question=draft.reason_for_question.strip(),
                knowledge_category=draft.knowledge_category.strip()[:60],
                status=QuestionStatus.PENDING,
                provenance=KnowledgeProvenance.AI_INFERENCE,
            )
            self._db.add(row)
            created_count += 1

        self._db.commit()
        all_questions = (
            self._db.query(KnowledgeQuestion)
            .filter(KnowledgeQuestion.recipe_id == recipe_id)
            .order_by(KnowledgeQuestion.created_at.asc())
            .all()
        )
        return KnowledgeAnalysisResponse(
            recipe_id=recipe_id,
            generated_count=created_count,
            skipped_duplicates_count=skipped_count,
            analysis_source=analysis_source,
            questions=[_to_question_response(q) for q in all_questions],
            suggested_calibrations=payload.suggested_calibrations,
            suggested_sensory_cues=payload.suggested_sensory_cues,
        )

    def list_questions(
        self, recipe_id: str, user: User
    ) -> list[KnowledgeQuestionResponse]:
        self._require_recipe_member(recipe_id, user)
        rows = (
            self._db.query(KnowledgeQuestion)
            .filter(KnowledgeQuestion.recipe_id == recipe_id)
            .order_by(KnowledgeQuestion.created_at.asc())
            .all()
        )
        return [_to_question_response(r) for r in rows]

    def answer_question(
        self,
        question_id: str,
        user: User,
        payload: KnowledgeQuestionAnswerRequest,
    ) -> KnowledgeQuestionResponse:
        q = (
            self._db.query(KnowledgeQuestion)
            .filter(KnowledgeQuestion.question_id == question_id)
            .first()
        )
        if q is None:
            raise NotFoundError("Knowledge question not found.")
        if self._families.get_membership(q.family_id, user.user_id) is None:
            raise NotFoundError("Knowledge question not found.")

        if payload.response_audio_reference and payload.response_audio_reference.startswith("audio://"):
            audio_id = payload.response_audio_reference[len("audio://") :].strip()
            rec = (
                self._db.query(AudioRecording)
                .filter(AudioRecording.audio_id == audio_id)
                .first()
            )
            if rec is None or rec.family_id != q.family_id:
                raise InvalidOperationError(
                    "Referenced audio recording does not belong to this family."
                )

        if not payload.mark_unknown and not (payload.response_text and payload.response_text.strip()) and not payload.response_audio_reference:
            raise InvalidOperationError(
                "Provide a text or audio response, or mark the question as unknown."
            )

        q.contributor_id = user.user_id
        q.response_text = payload.response_text.strip() if payload.response_text else None
        q.response_audio_reference = payload.response_audio_reference
        q.status = QuestionStatus.UNKNOWN if payload.mark_unknown else QuestionStatus.ANSWERED
        q.provenance = KnowledgeProvenance.CONTRIBUTOR_STATEMENT
        q.resolved_at = utc_now()
        self._db.commit()
        self._db.refresh(q)
        return _to_question_response(q)

    def decline_question(
        self,
        question_id: str,
        user: User,
        payload: KnowledgeQuestionDeclineRequest,
    ) -> KnowledgeQuestionResponse:
        q = (
            self._db.query(KnowledgeQuestion)
            .filter(KnowledgeQuestion.question_id == question_id)
            .first()
        )
        if q is None:
            raise NotFoundError("Knowledge question not found.")
        if self._families.get_membership(q.family_id, user.user_id) is None:
            raise NotFoundError("Knowledge question not found.")

        q.contributor_id = user.user_id
        if payload.reason:
            q.response_text = payload.reason.strip()
        q.status = QuestionStatus.DECLINED
        q.resolved_at = utc_now()
        self._db.commit()
        self._db.refresh(q)
        return _to_question_response(q)
