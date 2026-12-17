"""Domain business logic for Amazon Bedrock recipe extraction from transcripts."""

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import utc_now
from app.core.exceptions import (
    ConflictError,
    DomainError,
    NotFoundError,
    PermissionDeniedError,
)
from app.models.domain import (
    Ingredient,
    Recipe,
    RecipeExtractionJob,
    RecipeInstruction,
    User,
)
from app.models.enums import (
    AudioUploadStatus,
    ExtractionStatus,
    FamilyRole,
    IngredientCertainty,
    RecipeStatus,
    TranscriptionStatus,
)
from app.repositories.interfaces import (
    AudioRepository,
    ExtractionRepository,
    FamilyRepository,
    RecipeRepository,
    TranscriptionRepository,
)
from app.schemas.ai import ExtractedRecipePayload, RecipeExtractionJobResponse
from app.services.bedrock_service import RecipeExtractor

_EDITABLE_RECIPE_STATUSES = frozenset(
    {RecipeStatus.UPLOADING, RecipeStatus.DRAFT, RecipeStatus.FAILED}
)
_MEMBER_VISIBLE_RECIPE_STATUSES = frozenset(
    {RecipeStatus.APPROVED, RecipeStatus.PUBLISHED}
)


def _format_persisted_quantity(
    quantity: str | None,
    certainty: IngredientCertainty,
) -> str:
    if quantity and quantity.strip():
        return quantity.strip()
    if certainty == IngredientCertainty.INFERRED:
        return "Inferred (not measured)"
    return "Not specified in transcript"


def _combine_timing(prep_time: str | None, cook_time: str | None) -> str | None:
    prep = prep_time.strip() if prep_time else None
    cook = cook_time.strip() if cook_time else None
    if prep and cook:
        return f"{prep} prep · {cook} cook"[:60]
    if prep:
        return prep[:60]
    if cook:
        return cook[:60]
    return None


def _to_extraction_response(job: RecipeExtractionJob) -> RecipeExtractionJobResponse:
    structured: ExtractedRecipePayload | None = None
    if job.structured_payload_json:
        structured = ExtractedRecipePayload.model_validate_json(job.structured_payload_json)
    return RecipeExtractionJobResponse(
        extraction_id=job.extraction_id,
        audio_id=job.audio_id,
        transcription_job_id=job.transcription_job_id,
        recipe_id=job.recipe_id,
        model_id=job.model_id,
        status=job.status,
        structured_recipe=structured,
        requires_human_review=True,
        error_message=job.error_message,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        updated_at=job.updated_at,
    )


class RecipeExtractionService:
    def __init__(
        self,
        families: FamilyRepository,
        recipes: RecipeRepository,
        audio_repo: AudioRepository,
        transcriptions: TranscriptionRepository,
        extractions: ExtractionRepository,
        extractor: RecipeExtractor | None,
        settings: Settings,
        db: Session,
    ) -> None:
        self._families = families
        self._recipes = recipes
        self._audio = audio_repo
        self._transcriptions = transcriptions
        self._extractions = extractions
        self._extractor = extractor
        self._settings = settings
        self._db = db

    def prepare_extraction_job(
        self,
        audio_id: str,
        user: User,
    ) -> RecipeExtractionJob:
        recording = self._audio.get_by_id(audio_id)
        if recording is None:
            raise NotFoundError("Audio recording not found.")

        membership = self._families.get_membership(recording.family_id, user.user_id)
        if membership is None:
            raise NotFoundError("Audio recording not found.")

        if recording.status != AudioUploadStatus.CONFIRMED:
            raise ConflictError(
                "Recipe extraction is only available after the audio upload is confirmed."
            )

        linked_recipe: Recipe | None = None
        if recording.recipe_id is not None:
            linked_recipe = self._recipes.get_by_id(recording.recipe_id)
            if linked_recipe is None or linked_recipe.family_id != recording.family_id:
                raise NotFoundError("Linked recipe not found in this family.")
            if linked_recipe.status not in _EDITABLE_RECIPE_STATUSES:
                raise ConflictError(
                    "Recipe extraction can only populate UPLOADING, DRAFT, or FAILED recipes so approved/published dishes are never overwritten."
                )
            if (
                membership.role != FamilyRole.OWNER
                and linked_recipe.contributor_id != user.user_id
            ):
                raise PermissionDeniedError(
                    "You can only extract recipes into your own recipe drafts."
                )
        elif (
            membership.role != FamilyRole.OWNER
            and recording.uploader_id != user.user_id
        ):
            raise PermissionDeniedError(
                "Only the uploader or family owner can extract recipes from unattached draft audio."
            )

        transcription = self._transcriptions.get_latest_by_audio_id(recording.audio_id)
        if (
            transcription is None
            or transcription.status != TranscriptionStatus.COMPLETED
            or transcription.transcript_text is None
            or not transcription.transcript_text.strip()
        ):
            raise ConflictError(
                "A completed transcription with transcript text is required before extracting a recipe."
            )

        active_extraction = self._extractions.get_active_by_audio_id(recording.audio_id)
        if active_extraction is not None:
            raise ConflictError(
                "A recipe extraction job is already active for this audio recording."
            )

        if self._extractor is None:
            raise ConflictError("Recipe extractor dependency is unavailable.")

        configured_model_id = (self._settings.bedrock_model_id or "bedrock-unconfigured").strip()
        job = RecipeExtractionJob(
            audio_id=recording.audio_id,
            transcription_job_id=transcription.job_id,
            family_id=recording.family_id,
            recipe_id=linked_recipe.recipe_id if linked_recipe else None,
            requested_by=user.user_id,
            model_id=configured_model_id,
            status=ExtractionStatus.IN_PROGRESS,
            started_at=utc_now(),
        )
        self._extractions.add(job)
        self._db.commit()
        self._db.refresh(job)
        return job

    def execute_extraction_job(
        self,
        extraction_id: str,
        *,
        raise_on_error: bool = True,
    ) -> RecipeExtractionJobResponse:
        job = self._extractions.get_by_id(extraction_id)
        if job is None:
            raise NotFoundError("Extraction job not found.")

        recording = self._audio.get_by_id(job.audio_id)
        transcription = self._transcriptions.get_by_id(job.transcription_job_id)
        if (
            recording is None
            or transcription is None
            or transcription.transcript_text is None
            or self._extractor is None
        ):
            job.status = ExtractionStatus.FAILED
            job.error_message = "Required recording or transcription is unavailable."
            job.completed_at = utc_now()
            self._extractions.save(job)
            self._db.commit()
            if raise_on_error:
                raise ConflictError(job.error_message)
            return _to_extraction_response(job)

        linked_recipe = (
            self._recipes.get_by_id(recording.recipe_id)
            if recording.recipe_id is not None
            else None
        )
        title_hint = (
            linked_recipe.title
            if linked_recipe and not linked_recipe.title.lower().startswith("untitled")
            else None
        )

        try:
            result = self._extractor.extract_recipe(
                transcript_text=transcription.transcript_text,
                language_code=transcription.detected_language or transcription.language_code,
                title_hint=title_hint,
            )
        except DomainError as exc:
            job.status = ExtractionStatus.FAILED
            job.error_message = str(exc)
            job.completed_at = utc_now()
            self._extractions.save(job)
            self._db.commit()
            if raise_on_error:
                raise
            return _to_extraction_response(job)
        except Exception as exc:
            job.status = ExtractionStatus.FAILED
            job.error_message = "Unexpected error during recipe extraction."
            job.completed_at = utc_now()
            self._extractions.save(job)
            self._db.commit()
            if raise_on_error:
                raise ConflictError("Unexpected error during recipe extraction.") from exc
            return _to_extraction_response(job)

        extracted = result.payload
        combined_timing = _combine_timing(extracted.preparation_time, extracted.cooking_time)

        try:
            if linked_recipe is None:
                target_recipe = Recipe(
                    family_id=recording.family_id,
                    contributor_id=job.requested_by,
                    title=extracted.title,
                    description=extracted.description,
                    category=extracted.category,
                    preparation_time=combined_timing,
                    servings=extracted.servings,
                    original_language=(
                        "Hindi"
                        if transcription.language_code.startswith("hi")
                        else "English"
                    ),
                    original_transcript=transcription.transcript_text,
                    audio_reference=f"audio://{recording.audio_id}",
                    family_story=extracted.family_story,
                    status=RecipeStatus.DRAFT,
                    ingredients=[
                        Ingredient(
                            name=item.name,
                            quantity=_format_persisted_quantity(
                                item.quantity, item.certainty
                            ),
                            original_phrase=item.original_phrase,
                            certainty=item.certainty,
                            display_order=idx,
                        )
                        for idx, item in enumerate(extracted.ingredients)
                    ],
                    instructions=[
                        RecipeInstruction(
                            step_number=step.step_number,
                            instruction=step.instruction,
                        )
                        for step in extracted.instructions
                    ],
                )
                self._recipes.add(target_recipe)
                recording.recipe_id = target_recipe.recipe_id
                self._audio.save(recording)
            else:
                target_recipe = linked_recipe
                # Server-owned fields remain untouched: family_id, contributor_id, audio_reference, original_transcript.
                target_recipe.title = extracted.title
                target_recipe.description = extracted.description
                if extracted.category is not None:
                    target_recipe.category = extracted.category
                target_recipe.preparation_time = combined_timing
                target_recipe.servings = extracted.servings
                if not target_recipe.original_transcript:
                    target_recipe.original_transcript = transcription.transcript_text
                if not target_recipe.audio_reference:
                    target_recipe.audio_reference = f"audio://{recording.audio_id}"
                target_recipe.family_story = extracted.family_story
                # Always keep AI-generated output in DRAFT pending human review & approval.
                target_recipe.status = RecipeStatus.DRAFT

                target_recipe.ingredients.clear()
                self._db.flush()
                for idx, item in enumerate(extracted.ingredients):
                    target_recipe.ingredients.append(
                        Ingredient(
                            name=item.name,
                            quantity=_format_persisted_quantity(
                                item.quantity, item.certainty
                            ),
                            original_phrase=item.original_phrase,
                            certainty=item.certainty,
                            display_order=idx,
                        )
                    )

                target_recipe.instructions.clear()
                self._db.flush()
                for step in extracted.instructions:
                    target_recipe.instructions.append(
                        RecipeInstruction(
                            step_number=step.step_number,
                            instruction=step.instruction,
                        )
                    )
                self._recipes.update(target_recipe)

            job.recipe_id = target_recipe.recipe_id
            job.model_id = result.model_id
            job.status = ExtractionStatus.COMPLETED
            job.structured_payload_json = extracted.model_dump_json()
            job.error_message = None
            job.completed_at = utc_now()
            self._extractions.save(job)
            self._db.commit()
            self._db.refresh(job)
        except Exception as exc:
            self._db.rollback()
            job.status = ExtractionStatus.FAILED
            job.error_message = "Failed to persist extracted recipe draft."
            job.completed_at = utc_now()
            self._extractions.save(job)
            self._db.commit()
            if raise_on_error:
                raise ConflictError("Failed to persist extracted recipe draft.") from exc
            return _to_extraction_response(job)

        return _to_extraction_response(job)

    def extract_recipe(
        self,
        audio_id: str,
        user: User,
    ) -> RecipeExtractionJobResponse:
        job = self.prepare_extraction_job(audio_id, user)
        return self.execute_extraction_job(job.extraction_id, raise_on_error=True)

    def start_extraction_async(
        self,
        audio_id: str,
        user: User,
    ) -> RecipeExtractionJobResponse:
        job = self.prepare_extraction_job(audio_id, user)
        return _to_extraction_response(job)

    def get_extraction(
        self, audio_id: str, user: User
    ) -> RecipeExtractionJobResponse:
        recording = self._audio.get_by_id(audio_id)
        if recording is None:
            raise NotFoundError("Audio recording not found.")

        membership = self._families.get_membership(recording.family_id, user.user_id)
        if membership is None:
            raise NotFoundError("Audio recording not found.")

        if recording.recipe_id is not None:
            recipe = self._recipes.get_by_id(recording.recipe_id)
            if (
                recipe is not None
                and recipe.status not in _MEMBER_VISIBLE_RECIPE_STATUSES
                and membership.role != FamilyRole.OWNER
                and recipe.contributor_id != user.user_id
            ):
                raise PermissionDeniedError(
                    "You do not have permission to view extraction details for this unpublished recipe."
                )
        elif (
            membership.role != FamilyRole.OWNER
            and recording.uploader_id != user.user_id
        ):
            raise PermissionDeniedError(
                "Only the uploader or family owner can view extraction details for unattached draft audio."
            )

        job = self._extractions.get_latest_by_audio_id(recording.audio_id)
        if job is None:
            raise NotFoundError("No recipe extraction found for this audio recording.")

        return _to_extraction_response(job)
