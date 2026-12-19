"""Domain business logic for Andaaz Calibration Engine, Sensory Observations, and Cooking Events."""

import json
from sqlalchemy.orm import Session

from app.core.exceptions import (
    InvalidOperationError,
    NotFoundError,
    PermissionDeniedError,
)
from app.models.domain import (
    AudioRecording,
    CookingEvent,
    MeasurementCalibration,
    Recipe,
    RecipeInstruction,
    SensoryObservation,
    User,
)
from app.models.enums import (
    FamilyRole,
    KnowledgeProvenance,
    VerificationStatus,
)
from app.repositories.interfaces import FamilyRepository, RecipeRepository
from app.schemas.calibration import (
    CalibrationCreateRequest,
    CalibrationResponse,
    CalibrationVerifyRequest,
    CookingEventCreateRequest,
    CookingEventResponse,
    MeasurementSampleAddRequest,
    SensoryObservationCreateRequest,
    SensoryObservationResponse,
)


def _compute_stats(samples: list[float]) -> tuple[float, float, float, int]:
    return (
        min(samples),
        max(samples),
        round(sum(samples) / len(samples), 4),
        len(samples),
    )


def _parse_samples(raw_json: str) -> list[float]:
    data = json.loads(raw_json)
    return [float(x) for x in data]


class CalibrationService:
    def __init__(
        self,
        families: FamilyRepository,
        recipes: RecipeRepository,
        db: Session,
    ) -> None:
        self._families = families
        self._recipes = recipes
        self._db = db

    def _require_recipe_member(self, recipe_id: str, user: User) -> Recipe:
        recipe = self._recipes.get_by_id(recipe_id)
        if recipe is None:
            raise NotFoundError("Recipe not found.")
        membership = self._families.get_membership(recipe.family_id, user.user_id)
        if membership is None:
            raise NotFoundError("Recipe not found.")
        return recipe

    def _validate_instruction(self, recipe_id: str, instruction_id: str | None) -> None:
        if instruction_id is None:
            return
        step = (
            self._db.query(RecipeInstruction)
            .filter(
                RecipeInstruction.instruction_id == instruction_id,
                RecipeInstruction.recipe_id == recipe_id,
            )
            .first()
        )
        if step is None:
            raise InvalidOperationError("Instruction does not belong to this recipe.")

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

    def _to_calibration_response(self, cal: MeasurementCalibration) -> CalibrationResponse:
        return CalibrationResponse(
            calibration_id=cal.calibration_id,
            contributor_id=cal.contributor_id,
            contributor_name=self._user_name(cal.contributor_id),
            family_id=cal.family_id,
            recipe_id=cal.recipe_id,
            instruction_id=cal.instruction_id,
            measurement_name=cal.measurement_name,
            original_expression=cal.original_expression,
            unit=cal.unit,
            observed_measurements=_parse_samples(cal.observed_measurements_json),
            observed_minimum=cal.observed_minimum,
            observed_maximum=cal.observed_maximum,
            observed_average=cal.observed_average,
            sample_count=cal.sample_count,
            measurement_context=cal.measurement_context,
            evidence_reference=cal.evidence_reference,
            provenance=cal.provenance,
            verification_status=cal.verification_status,
            verified_by=cal.verified_by,
            created_at=cal.created_at,
            updated_at=cal.updated_at,
        )

    def create_calibration(
        self,
        recipe_id: str,
        user: User,
        payload: CalibrationCreateRequest,
    ) -> CalibrationResponse:
        recipe = self._require_recipe_member(recipe_id, user)
        if payload.recipe_id and payload.recipe_id != recipe_id:
            raise InvalidOperationError("Mismatched recipe_id in calibration payload.")
        self._validate_instruction(recipe_id, payload.instruction_id)
        self._validate_evidence_ref(recipe.family_id, payload.evidence_reference)

        samples = [float(payload.initial_measurement)]
        obs_min, obs_max, obs_avg, count = _compute_stats(samples)

        cal = MeasurementCalibration(
            contributor_id=user.user_id,
            family_id=recipe.family_id,
            recipe_id=recipe_id,
            instruction_id=payload.instruction_id,
            measurement_name=payload.measurement_name.strip(),
            original_expression=payload.original_expression.strip(),
            unit=payload.unit.strip(),
            observed_measurements_json=json.dumps(samples),
            observed_minimum=obs_min,
            observed_maximum=obs_max,
            observed_average=obs_avg,
            sample_count=count,
            measurement_context=payload.measurement_context,
            evidence_reference=payload.evidence_reference,
            provenance=KnowledgeProvenance.MEASURED_OBSERVATION,
            verification_status=VerificationStatus.UNREVIEWED,
        )
        self._db.add(cal)
        self._db.commit()
        self._db.refresh(cal)
        return self._to_calibration_response(cal)

    def list_recipe_calibrations(
        self, recipe_id: str, user: User
    ) -> list[CalibrationResponse]:
        self._require_recipe_member(recipe_id, user)
        rows = (
            self._db.query(MeasurementCalibration)
            .filter(MeasurementCalibration.recipe_id == recipe_id)
            .order_by(MeasurementCalibration.created_at.desc())
            .all()
        )
        return [self._to_calibration_response(r) for r in rows]

    def list_family_calibrations(
        self, family_id: str, user: User
    ) -> list[CalibrationResponse]:
        membership = self._families.get_membership(family_id, user.user_id)
        if membership is None:
            raise NotFoundError("Family not found.")
        rows = (
            self._db.query(MeasurementCalibration)
            .filter(MeasurementCalibration.family_id == family_id)
            .order_by(MeasurementCalibration.created_at.desc())
            .all()
        )
        return [self._to_calibration_response(r) for r in rows]

    def add_measurement_sample(
        self,
        calibration_id: str,
        user: User,
        payload: MeasurementSampleAddRequest,
    ) -> CalibrationResponse:
        cal = (
            self._db.query(MeasurementCalibration)
            .filter(MeasurementCalibration.calibration_id == calibration_id)
            .first()
        )
        if cal is None:
            raise NotFoundError("Calibration record not found.")
        membership = self._families.get_membership(cal.family_id, user.user_id)
        if membership is None:
            raise NotFoundError("Calibration record not found.")
        if membership.role != FamilyRole.OWNER and cal.contributor_id != user.user_id:
            raise PermissionDeniedError(
                "Only the contributor or family owner can add measurement samples."
            )
        self._validate_evidence_ref(cal.family_id, payload.evidence_reference)

        samples = _parse_samples(cal.observed_measurements_json)
        samples.append(float(payload.value))
        obs_min, obs_max, obs_avg, count = _compute_stats(samples)

        cal.observed_measurements_json = json.dumps(samples)
        cal.observed_minimum = obs_min
        cal.observed_maximum = obs_max
        cal.observed_average = obs_avg
        cal.sample_count = count
        if payload.measurement_context:
            cal.measurement_context = payload.measurement_context
        if payload.evidence_reference:
            cal.evidence_reference = payload.evidence_reference
        self._db.commit()
        self._db.refresh(cal)
        return self._to_calibration_response(cal)

    def verify_calibration(
        self,
        calibration_id: str,
        user: User,
        payload: CalibrationVerifyRequest,
    ) -> CalibrationResponse:
        cal = (
            self._db.query(MeasurementCalibration)
            .filter(MeasurementCalibration.calibration_id == calibration_id)
            .first()
        )
        if cal is None:
            raise NotFoundError("Calibration record not found.")
        membership = self._families.get_membership(cal.family_id, user.user_id)
        if membership is None:
            raise NotFoundError("Calibration record not found.")
        if membership.role != FamilyRole.OWNER and cal.contributor_id != user.user_id:
            raise PermissionDeniedError(
                "Only the family owner or original contributor can verify this calibration."
            )
        cal.verification_status = payload.verification_status
        cal.verified_by = user.user_id
        if payload.verification_status == VerificationStatus.CONFIRMED:
            cal.provenance = KnowledgeProvenance.FAMILY_CONFIRMED
        self._db.commit()
        self._db.refresh(cal)
        return self._to_calibration_response(cal)

    def create_sensory_observation(
        self,
        recipe_id: str,
        user: User,
        payload: SensoryObservationCreateRequest,
    ) -> SensoryObservationResponse:
        recipe = self._require_recipe_member(recipe_id, user)
        self._validate_instruction(recipe_id, payload.instruction_id)
        self._validate_evidence_ref(recipe.family_id, payload.audio_reference)

        obs = SensoryObservation(
            recipe_id=recipe_id,
            family_id=recipe.family_id,
            instruction_id=payload.instruction_id,
            contributor_id=user.user_id,
            sensory_type=payload.sensory_type,
            original_expression=payload.original_expression.strip(),
            contributor_explanation=payload.contributor_explanation,
            observable_description=payload.observable_description,
            audio_reference=payload.audio_reference,
            provenance=KnowledgeProvenance.CONTRIBUTOR_STATEMENT,
            verification_status=VerificationStatus.CONFIRMED,
        )
        self._db.add(obs)
        self._db.commit()
        self._db.refresh(obs)
        return SensoryObservationResponse(
            observation_id=obs.observation_id,
            recipe_id=obs.recipe_id,
            family_id=obs.family_id,
            instruction_id=obs.instruction_id,
            contributor_id=obs.contributor_id,
            contributor_name=user.name,
            sensory_type=obs.sensory_type,
            original_expression=obs.original_expression,
            contributor_explanation=obs.contributor_explanation,
            observable_description=obs.observable_description,
            audio_reference=obs.audio_reference,
            provenance=obs.provenance,
            verification_status=obs.verification_status,
            created_at=obs.created_at,
        )

    def list_sensory_observations(
        self, recipe_id: str, user: User
    ) -> list[SensoryObservationResponse]:
        self._require_recipe_member(recipe_id, user)
        rows = (
            self._db.query(SensoryObservation)
            .filter(SensoryObservation.recipe_id == recipe_id)
            .order_by(SensoryObservation.created_at.desc())
            .all()
        )
        return [
            SensoryObservationResponse(
                observation_id=r.observation_id,
                recipe_id=r.recipe_id,
                family_id=r.family_id,
                instruction_id=r.instruction_id,
                contributor_id=r.contributor_id,
                contributor_name=self._user_name(r.contributor_id),
                sensory_type=r.sensory_type,
                original_expression=r.original_expression,
                contributor_explanation=r.contributor_explanation,
                observable_description=r.observable_description,
                audio_reference=r.audio_reference,
                provenance=r.provenance,
                verification_status=r.verification_status,
                created_at=r.created_at,
            )
            for r in rows
        ]

    def create_cooking_event(
        self,
        recipe_id: str,
        user: User,
        payload: CookingEventCreateRequest,
    ) -> CookingEventResponse:
        recipe = self._require_recipe_member(recipe_id, user)
        self._validate_instruction(recipe_id, payload.instruction_id)
        self._validate_evidence_ref(recipe.family_id, payload.audio_reference)

        ev = CookingEvent(
            recipe_id=recipe_id,
            family_id=recipe.family_id,
            instruction_id=payload.instruction_id,
            contributor_id=user.user_id,
            event_type=payload.event_type,
            description=payload.description.strip(),
            original_statement=payload.original_statement,
            audio_reference=payload.audio_reference,
            audio_start_seconds=payload.audio_start_seconds,
            audio_end_seconds=payload.audio_end_seconds,
            source_type=KnowledgeProvenance.CONTRIBUTOR_STATEMENT,
            verification_status=VerificationStatus.CONFIRMED,
        )
        self._db.add(ev)
        self._db.commit()
        self._db.refresh(ev)
        return CookingEventResponse(
            event_id=ev.event_id,
            recipe_id=ev.recipe_id,
            family_id=ev.family_id,
            instruction_id=ev.instruction_id,
            contributor_id=ev.contributor_id,
            contributor_name=user.name,
            event_type=ev.event_type,
            description=ev.description,
            original_statement=ev.original_statement,
            audio_reference=ev.audio_reference,
            audio_start_seconds=ev.audio_start_seconds,
            audio_end_seconds=ev.audio_end_seconds,
            source_type=ev.source_type,
            verification_status=ev.verification_status,
            created_at=ev.created_at,
        )

    def list_cooking_events(
        self, recipe_id: str, user: User
    ) -> list[CookingEventResponse]:
        self._require_recipe_member(recipe_id, user)
        rows = (
            self._db.query(CookingEvent)
            .filter(CookingEvent.recipe_id == recipe_id)
            .order_by(CookingEvent.created_at.desc())
            .all()
        )
        return [
            CookingEventResponse(
                event_id=r.event_id,
                recipe_id=r.recipe_id,
                family_id=r.family_id,
                instruction_id=r.instruction_id,
                contributor_id=r.contributor_id,
                contributor_name=self._user_name(r.contributor_id),
                event_type=r.event_type,
                description=r.description,
                original_statement=r.original_statement,
                audio_reference=r.audio_reference,
                audio_start_seconds=r.audio_start_seconds,
                audio_end_seconds=r.audio_end_seconds,
                source_type=r.source_type,
                verification_status=r.verification_status,
                created_at=r.created_at,
            )
            for r in rows
        ]
