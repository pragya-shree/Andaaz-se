"""Domain business logic for Recipe Debugger, Cookback Attempts, and Context Adaptations."""

import json
import re
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    InvalidOperationError,
    NotFoundError,
    PermissionDeniedError,
)
from app.models.domain import (
    AdaptationRecord,
    AudioRecording,
    CookbackAttempt,
    CookingEvent,
    DebuggingFinding,
    MeasurementCalibration,
    Recipe,
    SensoryObservation,
    User,
)
from app.models.enums import (
    FamilyRole,
    KnowledgeProvenance,
    ReviewStatus,
    VerificationStatus,
)
from app.repositories.interfaces import FamilyRepository, RecipeRepository
from app.schemas.cookback import (
    AdaptationCreateRequest,
    AdaptationResponse,
    CookbackAttemptCreateRequest,
    CookbackAttemptResponse,
    CookbackReviewRequest,
    DebuggingFindingDraft,
    DebuggingFindingResponse,
    RecipeDebugModelPayload,
)
from app.services.bedrock_service import Boto3AdaptationGenerator, RecipeDebuggerAI

_WORD_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097F]{3,}")


def _safe_json_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return [str(x) for x in data] if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def _safe_json_dict(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        return {}


def _deterministic_debug(
    recipe: Recipe,
    attempt: CookbackAttempt,
    events: list[CookingEvent],
    sensory: list[SensoryObservation],
    calibrations: list[MeasurementCalibration],
) -> RecipeDebugModelPayload:
    actual_steps = _safe_json_list(attempt.actual_steps_json)
    actual_quantities = _safe_json_dict(attempt.actual_quantities_json)
    outcome_text = f"{attempt.observed_outcome} {attempt.difficulty_notes or ''}".lower()
    attempt_tokens = set(_WORD_RE.findall(f"{outcome_text} {' '.join(actual_steps).lower()}"))

    has_sufficient = bool(actual_steps or actual_quantities or attempt.equipment_context)
    follow_ups: list[str] = []
    if not actual_steps:
        follow_ups.append("Which steps or timings did you follow differently from the original method?")
    if not attempt.equipment_context:
        follow_ups.append("What cookware and heat source (gas, induction, heavy-bottom pan) did you use?")
    if not actual_quantities:
        follow_ups.append("What approximate quantities did you use for the main ingredients?")

    findings: list[DebuggingFindingDraft] = []

    # Match against recorded family cooking events first
    for ev in events:
        ev_tokens = set(
            _WORD_RE.findall(f"{ev.description} {ev.original_statement or ''}".lower())
        )
        overlap = attempt_tokens & ev_tokens
        if len(overlap) >= 2 or (
            any(k in outcome_text for k in ("sticky", "chipak", "thick", "burnt", "jal", "salt", "namak", "thin", "patla"))
            and len(overlap) >= 1
        ):
            findings.append(
                DebuggingFindingDraft(
                    deviation_type="family_evidence_match",
                    expected_instruction=ev.original_statement or ev.description,
                    reported_action=attempt.observed_outcome,
                    possible_explanation=(
                        f"Your reported outcome matches a family-recorded {ev.event_type.value}: {ev.description}"
                    ),
                    supporting_event_id=ev.event_id,
                    evidence_level="family_confirmed"
                    if ev.verification_status == VerificationStatus.CONFIRMED
                    else "recipe_instruction",
                )
            )

    # Check step count / sequence differences
    if actual_steps and recipe.instructions and len(actual_steps) < len(recipe.instructions):
        findings.append(
            DebuggingFindingDraft(
                deviation_type="step_sequence_or_omission",
                expected_instruction=f"Original recipe has {len(recipe.instructions)} documented steps.",
                reported_action=f"Attempt recorded {len(actual_steps)} steps.",
                possible_explanation=(
                    "Fewer steps were reported than in the original recipe; an intermediate heat or resting step may have been skipped."
                ),
                evidence_level="recipe_instruction",
            )
        )

    # Check uncalibrated subjective quantities
    if calibrations and actual_quantities:
        for cal in calibrations:
            for k, v in actual_quantities.items():
                if cal.measurement_name.lower() in v.lower() or cal.original_expression.lower() in v.lower():
                    findings.append(
                        DebuggingFindingDraft(
                            deviation_type="measurement_variance",
                            expected_instruction=(
                                f"Contributor's '{cal.original_expression}' ranged {cal.observed_minimum}-{cal.observed_maximum} {cal.unit} (n={cal.sample_count})."
                            ),
                            reported_action=f"{k}: {v}",
                            possible_explanation=(
                                "Personal hand/utensil measurements vary across cooks; compare your portion against the contributor's observed range."
                            ),
                            evidence_level="recipe_instruction",
                        )
                    )

    if not findings:
        if sensory:
            cue = sensory[0]
            findings.append(
                DebuggingFindingDraft(
                    deviation_type="sensory_cue_check",
                    expected_instruction=f"{cue.sensory_type.value}: '{cue.original_expression}' — {cue.contributor_explanation or cue.observable_description or ''}",
                    reported_action=attempt.observed_outcome,
                    possible_explanation=(
                        "No exact family failure record matched this outcome. Check whether the sensory cue above was reached before moving to the next step."
                    ),
                    evidence_level="general_hypothesis",
                )
            )
        else:
            findings.append(
                DebuggingFindingDraft(
                    deviation_type="insufficient_family_evidence",
                    reported_action=attempt.observed_outcome,
                    possible_explanation=(
                        "There is not enough family correction evidence yet to pinpoint a confirmed cause. Ask the original cook to review this attempt."
                    ),
                    evidence_level="insufficient_evidence",
                )
            )
            has_sufficient = False

    summary = (
        f"Compared attempt against {len(recipe.instructions)} recipe steps and {len(events)} family cooking events. "
        + (
            "Found matching family evidence to review."
            if any(f.supporting_event_id for f in findings)
            else "Evidence is partial; treat findings as hypotheses pending family review."
        )
    )
    return RecipeDebugModelPayload(
        summary=summary,
        has_sufficient_evidence=has_sufficient,
        follow_up_questions=follow_ups[:3],
        findings=findings[:5],
    )


class CookbackService:
    def __init__(
        self,
        families: FamilyRepository,
        recipes: RecipeRepository,
        debugger: RecipeDebuggerAI | None,
        adaptation_ai: Boto3AdaptationGenerator | None,
        settings: Settings,
        db: Session,
    ) -> None:
        self._families = families
        self._recipes = recipes
        self._debugger = debugger
        self._adaptation_ai = adaptation_ai
        self._settings = settings
        self._db = db

    def _require_recipe_member(self, recipe_id: str, user: User) -> Recipe:
        recipe = self._recipes.get_by_id(recipe_id)
        if recipe is None:
            raise NotFoundError("Recipe not found.")
        if self._families.get_membership(recipe.family_id, user.user_id) is None:
            raise NotFoundError("Recipe not found.")
        return recipe

    def _validate_evidence_ref(self, family_id: str, ref: str | None) -> None:
        if not ref or not ref.startswith("audio://"):
            return
        audio_id = ref[len("audio://") :].strip()
        rec = self._db.query(AudioRecording).filter(AudioRecording.audio_id == audio_id).first()
        if rec is None or rec.family_id != family_id:
            raise InvalidOperationError(
                "Referenced audio recording does not belong to this family."
            )

    def _user_name(self, user_id: str | None) -> str | None:
        if not user_id:
            return None
        user = self._db.query(User).filter(User.user_id == user_id).first()
        return user.name if user else None

    def _to_attempt_response(self, attempt: CookbackAttempt) -> CookbackAttemptResponse:
        debug_meta: dict = {}
        if attempt.debugging_result_json:
            try:
                debug_meta = json.loads(attempt.debugging_result_json)
            except json.JSONDecodeError:
                debug_meta = {}

        finding_responses: list[DebuggingFindingResponse] = []
        for f in attempt.findings:
            ev = (
                self._db.query(CookingEvent)
                .filter(CookingEvent.event_id == f.supporting_event_id)
                .first()
                if f.supporting_event_id
                else None
            )
            finding_responses.append(
                DebuggingFindingResponse(
                    finding_id=f.finding_id,
                    cookback_attempt_id=f.cookback_attempt_id,
                    instruction_id=f.instruction_id,
                    deviation_type=f.deviation_type,
                    expected_instruction=f.expected_instruction,
                    reported_action=f.reported_action,
                    possible_explanation=f.possible_explanation,
                    supporting_event_id=f.supporting_event_id,
                    supporting_event_audio_reference=ev.audio_reference if ev else None,
                    supporting_event_statement=ev.original_statement or ev.description if ev else None,
                    evidence_level=f.evidence_level,
                    verification_status=f.verification_status,
                    created_at=f.created_at,
                )
            )

        return CookbackAttemptResponse(
            attempt_id=attempt.attempt_id,
            recipe_id=attempt.recipe_id,
            cook_id=attempt.cook_id,
            cook_name=self._user_name(attempt.cook_id),
            family_id=attempt.family_id,
            equipment_context=attempt.equipment_context,
            ingredients_used=_safe_json_list(attempt.ingredients_used_json),
            actual_quantities=_safe_json_dict(attempt.actual_quantities_json),
            actual_steps=_safe_json_list(attempt.actual_steps_json),
            observed_outcome=attempt.observed_outcome,
            difficulty_notes=attempt.difficulty_notes,
            evidence_reference=attempt.evidence_reference,
            debugging_summary=debug_meta.get("summary"),
            has_sufficient_evidence=bool(debug_meta.get("has_sufficient_evidence", True)),
            follow_up_questions=list(debug_meta.get("follow_up_questions", [])),
            debug_source=debug_meta.get("debug_source"),
            findings=finding_responses,
            reviewer_id=attempt.reviewer_id,
            reviewer_name=self._user_name(attempt.reviewer_id),
            review_status=attempt.review_status,
            review_notes=attempt.review_notes,
            created_at=attempt.created_at,
            updated_at=attempt.updated_at,
        )

    def create_attempt(
        self,
        recipe_id: str,
        user: User,
        payload: CookbackAttemptCreateRequest,
    ) -> CookbackAttemptResponse:
        recipe = self._require_recipe_member(recipe_id, user)
        self._validate_evidence_ref(recipe.family_id, payload.evidence_reference)

        attempt = CookbackAttempt(
            recipe_id=recipe_id,
            cook_id=user.user_id,
            family_id=recipe.family_id,
            equipment_context=payload.equipment_context,
            ingredients_used_json=json.dumps(payload.ingredients_used),
            actual_quantities_json=json.dumps(payload.actual_quantities),
            actual_steps_json=json.dumps(payload.actual_steps),
            observed_outcome=payload.observed_outcome.strip(),
            difficulty_notes=payload.difficulty_notes,
            evidence_reference=payload.evidence_reference,
            review_status=ReviewStatus.PENDING,
        )
        self._db.add(attempt)
        self._db.commit()
        self._db.refresh(attempt)
        return self._to_attempt_response(attempt)

    def list_attempts(
        self, recipe_id: str, user: User
    ) -> list[CookbackAttemptResponse]:
        self._require_recipe_member(recipe_id, user)
        rows = (
            self._db.query(CookbackAttempt)
            .filter(CookbackAttempt.recipe_id == recipe_id)
            .order_by(CookbackAttempt.created_at.desc())
            .all()
        )
        return [self._to_attempt_response(r) for r in rows]

    def debug_attempt(
        self, attempt_id: str, user: User
    ) -> CookbackAttemptResponse:
        attempt = (
            self._db.query(CookbackAttempt)
            .filter(CookbackAttempt.attempt_id == attempt_id)
            .first()
        )
        if attempt is None:
            raise NotFoundError("Cookback attempt not found.")
        if self._families.get_membership(attempt.family_id, user.user_id) is None:
            raise NotFoundError("Cookback attempt not found.")

        recipe = self._recipes.get_by_id(attempt.recipe_id)
        if recipe is None:
            raise NotFoundError("Recipe not found.")

        events = (
            self._db.query(CookingEvent)
            .filter(CookingEvent.recipe_id == recipe.recipe_id)
            .all()
        )
        sensory = (
            self._db.query(SensoryObservation)
            .filter(SensoryObservation.recipe_id == recipe.recipe_id)
            .all()
        )
        calibrations = (
            self._db.query(MeasurementCalibration)
            .filter(MeasurementCalibration.recipe_id == recipe.recipe_id)
            .all()
        )

        debug_source = "evidence_comparison_fallback"
        if self._debugger is not None and self._settings.bedrock_is_configured:
            evidence_lines = [f"Recipe: {recipe.title}"]
            for step in recipe.instructions:
                evidence_lines.append(f"Step {step.step_number}: {step.instruction}")
            if sensory:
                evidence_lines.append("Sensory Cues:")
                for s in sensory:
                    evidence_lines.append(f"- {s.sensory_type.value}: {s.original_expression} -> {s.contributor_explanation or ''}")
            if events:
                evidence_lines.append("Family Cooking Events:")
                for ev in events:
                    evidence_lines.append(f"- event_id={ev.event_id} ({ev.event_type.value}): {ev.description} | quote={ev.original_statement or ''}")
            attempt_lines = [
                f"Equipment: {attempt.equipment_context or 'Not specified'}",
                f"Quantities: {attempt.actual_quantities_json or '{}'}",
                f"Steps: {attempt.actual_steps_json or '[]'}",
                f"Observed outcome: {attempt.observed_outcome}",
                f"Difficulty notes: {attempt.difficulty_notes or ''}",
            ]
            res = self._debugger.debug_attempt(
                recipe_evidence_context="\n".join(evidence_lines),
                attempt_context="\n".join(attempt_lines),
            )
            payload = res.payload
            debug_source = "bedrock"
        else:
            payload = _deterministic_debug(recipe, attempt, events, sensory, calibrations)

        # Replace prior findings for this attempt cleanly
        self._db.query(DebuggingFinding).filter(
            DebuggingFinding.cookback_attempt_id == attempt.attempt_id
        ).delete()

        valid_event_ids = {ev.event_id for ev in events}
        step_map = {step.step_number: step.instruction_id for step in recipe.instructions}

        for draft in payload.findings:
            supporting_id = (
                draft.supporting_event_id
                if draft.supporting_event_id in valid_event_ids
                else None
            )
            instruction_id = (
                step_map.get(draft.instruction_step_number)
                if draft.instruction_step_number is not None
                else None
            )
            self._db.add(
                DebuggingFinding(
                    cookback_attempt_id=attempt.attempt_id,
                    instruction_id=instruction_id,
                    deviation_type=draft.deviation_type,
                    expected_instruction=draft.expected_instruction,
                    reported_action=draft.reported_action,
                    possible_explanation=draft.possible_explanation,
                    supporting_event_id=supporting_id,
                    evidence_level=draft.evidence_level,
                    verification_status=VerificationStatus.UNREVIEWED,
                )
            )

        attempt.debugging_result_json = json.dumps(
            {
                "summary": payload.summary,
                "has_sufficient_evidence": payload.has_sufficient_evidence,
                "follow_up_questions": payload.follow_up_questions,
                "debug_source": debug_source,
            }
        )
        self._db.commit()
        self._db.refresh(attempt)
        return self._to_attempt_response(attempt)

    def review_attempt(
        self,
        attempt_id: str,
        user: User,
        payload: CookbackReviewRequest,
    ) -> CookbackAttemptResponse:
        attempt = (
            self._db.query(CookbackAttempt)
            .filter(CookbackAttempt.attempt_id == attempt_id)
            .first()
        )
        if attempt is None:
            raise NotFoundError("Cookback attempt not found.")
        membership = self._families.get_membership(attempt.family_id, user.user_id)
        if membership is None:
            raise NotFoundError("Cookback attempt not found.")

        recipe = self._recipes.get_by_id(attempt.recipe_id)
        if recipe is None:
            raise NotFoundError("Recipe not found.")

        is_eligible = (
            membership.role == FamilyRole.OWNER
            or recipe.contributor_id == user.user_id
        )
        if not is_eligible:
            raise PermissionDeniedError(
                "Only the family owner or original recipe contributor can review cookback attempts."
            )
        if attempt.cook_id == user.user_id and membership.role != FamilyRole.OWNER:
            raise PermissionDeniedError(
                "You cannot self-approve your own cookback attempt."
            )

        attempt.review_status = payload.review_status
        attempt.reviewer_id = user.user_id
        attempt.review_notes = payload.review_notes.strip() if payload.review_notes else None
        self._db.commit()
        self._db.refresh(attempt)
        return self._to_attempt_response(attempt)

    def create_adaptation(
        self,
        recipe_id: str,
        user: User,
        payload: AdaptationCreateRequest,
    ) -> AdaptationResponse:
        recipe = self._require_recipe_member(recipe_id, user)
        sensory = (
            self._db.query(SensoryObservation)
            .filter(SensoryObservation.recipe_id == recipe_id)
            .all()
        )
        preserved_cues = list(payload.preserved_sensory_cues)
        if not preserved_cues and sensory:
            preserved_cues = [
                f"{s.sensory_type.value}: {s.original_expression}" for s in sensory[:5]
            ]

        source_type = KnowledgeProvenance.MANUALLY_ENTERED
        instructions_text = (payload.adaptation_instructions or "").strip()

        if payload.use_ai and self._adaptation_ai is not None and self._settings.bedrock_is_configured:
            recipe_ctx = "\n".join(
                [f"Title: {recipe.title}"]
                + [f"Step {s.step_number}: {s.instruction}" for s in recipe.instructions]
            )
            res = self._adaptation_ai.generate_adaptation(
                recipe_context=recipe_ctx,
                source_context=payload.source_context,
                target_context=payload.target_context,
            )
            instructions_text = res.payload.adaptation_instructions
            if res.payload.preserved_sensory_cues:
                preserved_cues = res.payload.preserved_sensory_cues
            source_type = KnowledgeProvenance.AI_INFERENCE
        elif not instructions_text:
            instructions_text = (
                f"Adapted from {payload.source_context} to {payload.target_context}. "
                "Follow the original sensory cues rather than fixed clock timings."
            )
            if payload.use_ai:
                source_type = KnowledgeProvenance.AI_INFERENCE

        rec = AdaptationRecord(
            recipe_id=recipe_id,
            family_id=recipe.family_id,
            source_context=payload.source_context.strip(),
            target_context=payload.target_context.strip(),
            adaptation_instructions=instructions_text,
            preserved_sensory_cues_json=json.dumps(preserved_cues),
            source_type=source_type,
            verification_status=VerificationStatus.UNREVIEWED,
            created_by=user.user_id,
        )
        self._db.add(rec)
        self._db.commit()
        self._db.refresh(rec)
        return AdaptationResponse(
            adaptation_id=rec.adaptation_id,
            recipe_id=rec.recipe_id,
            family_id=rec.family_id,
            source_context=rec.source_context,
            target_context=rec.target_context,
            adaptation_instructions=rec.adaptation_instructions,
            preserved_sensory_cues=_safe_json_list(rec.preserved_sensory_cues_json),
            source_type=rec.source_type,
            verification_status=rec.verification_status,
            created_by=rec.created_by,
            created_at=rec.created_at,
        )

    def list_adaptations(
        self, recipe_id: str, user: User
    ) -> list[AdaptationResponse]:
        self._require_recipe_member(recipe_id, user)
        rows = (
            self._db.query(AdaptationRecord)
            .filter(AdaptationRecord.recipe_id == recipe_id)
            .order_by(AdaptationRecord.created_at.desc())
            .all()
        )
        return [
            AdaptationResponse(
                adaptation_id=r.adaptation_id,
                recipe_id=r.recipe_id,
                family_id=r.family_id,
                source_context=r.source_context,
                target_context=r.target_context,
                adaptation_instructions=r.adaptation_instructions,
                preserved_sensory_cues=_safe_json_list(r.preserved_sensory_cues_json),
                source_type=r.source_type,
                verification_status=r.verification_status,
                created_by=r.created_by,
                created_at=r.created_at,
            )
            for r in rows
        ]
