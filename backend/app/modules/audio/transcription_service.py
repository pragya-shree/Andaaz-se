"""Domain business logic for asynchronous Amazon Transcribe jobs."""

import uuid

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import utc_now
from app.core.exceptions import (
    ConflictError,
    InvalidOperationError,
    NotFoundError,
    PermissionDeniedError,
)
from app.models.domain import TranscriptionJob, User
from app.models.enums import (
    AudioUploadStatus,
    FamilyRole,
    RecipeStatus,
    TranscriptionStatus,
)
from app.repositories.interfaces import (
    AudioRepository,
    FamilyRepository,
    RecipeRepository,
    TranscriptionRepository,
)
from app.schemas.audio import AudioTranscribeRequest
from app.services.transcribe_service import (
    AudioTranscriber,
    resolve_transcribe_media_format,
)

_EDITABLE_RECIPE_STATUSES = frozenset(
    {RecipeStatus.UPLOADING, RecipeStatus.DRAFT, RecipeStatus.FAILED}
)
_MEMBER_VISIBLE_RECIPE_STATUSES = frozenset(
    {RecipeStatus.APPROVED, RecipeStatus.PUBLISHED}
)


class TranscriptionService:
    def __init__(
        self,
        families: FamilyRepository,
        recipes: RecipeRepository,
        audio_repo: AudioRepository,
        transcriptions: TranscriptionRepository,
        transcriber: AudioTranscriber,
        settings: Settings,
        db: Session,
    ) -> None:
        self._families = families
        self._recipes = recipes
        self._audio = audio_repo
        self._transcriptions = transcriptions
        self._transcriber = transcriber
        self._settings = settings
        self._db = db

    def start_transcription(
        self,
        audio_id: str,
        user: User,
        payload: AudioTranscribeRequest,
    ) -> TranscriptionJob:
        recording = self._audio.get_by_id(audio_id)
        if recording is None:
            raise NotFoundError("Audio recording not found.")

        membership = self._families.get_membership(recording.family_id, user.user_id)
        if membership is None:
            raise NotFoundError("Audio recording not found.")

        if recording.status != AudioUploadStatus.CONFIRMED:
            raise ConflictError(
                "Transcription is only available after the audio upload is confirmed."
            )

        if recording.recipe_id is not None:
            recipe = self._recipes.get_by_id(recording.recipe_id)
            if recipe is None or recipe.family_id != recording.family_id:
                raise NotFoundError("Linked recipe not found in this family.")
            if membership.role != FamilyRole.OWNER:
                if recipe.contributor_id != user.user_id:
                    raise PermissionDeniedError(
                        "You can only transcribe audio for your own recipe drafts."
                    )
                if recipe.status not in _EDITABLE_RECIPE_STATUSES:
                    raise PermissionDeniedError(
                        "Contributors can only transcribe audio on UPLOADING, DRAFT, or FAILED recipes."
                    )
        elif (
            membership.role != FamilyRole.OWNER
            and recording.uploader_id != user.user_id
        ):
            raise PermissionDeniedError(
                "Only the uploader or family owner can transcribe unattached audio."
            )

        allowed_languages = set(self._settings.transcribe_allowed_languages)
        if payload.language_code not in allowed_languages:
            supported_str = ", ".join(sorted(allowed_languages))
            raise InvalidOperationError(
                f"Unsupported transcription language '{payload.language_code}'. "
                f"Select an explicit Amazon Transcribe locale: {supported_str}."
            )

        active_job = self._transcriptions.get_active_by_audio_id(recording.audio_id)
        if active_job is not None:
            raise ConflictError(
                "A transcription job is already active for this audio recording."
            )

        media_format = resolve_transcribe_media_format(recording.content_type)
        if media_format is None:
            raise InvalidOperationError(
                f"Audio content type '{recording.content_type}' is not supported by Amazon Transcribe."
            )

        aws_job_name = f"andaaz-{recording.audio_id[:8]}-{uuid.uuid4().hex[:12]}"
        prefix = (self._settings.transcribe_output_prefix or "transcriptions").strip("/")
        output_key = (
            f"{prefix}/{recording.family_id}/{recording.audio_id}/{aws_job_name}.json"
            if prefix
            else f"{recording.family_id}/{recording.audio_id}/{aws_job_name}.json"
        )

        submission = self._transcriber.start_job(
            job_name=aws_job_name,
            media_object_key=recording.object_key,
            media_format=media_format,
            language_code=payload.language_code,
            output_key=output_key,
        )

        job = TranscriptionJob(
            audio_id=recording.audio_id,
            family_id=recording.family_id,
            recipe_id=recording.recipe_id,
            requested_by=user.user_id,
            aws_job_name=submission.aws_job_name,
            language_code=submission.language_code,
            status=submission.status,
            transcript_location=submission.output_location,
            started_at=utc_now(),
        )
        self._transcriptions.add(job)
        self._db.commit()
        self._db.refresh(job)
        return job

    def get_transcription(self, audio_id: str, user: User) -> TranscriptionJob:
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
                    "You do not have permission to view transcription for this unpublished recipe."
                )
        elif (
            membership.role != FamilyRole.OWNER
            and recording.uploader_id != user.user_id
        ):
            raise PermissionDeniedError(
                "Only the uploader or family owner can view transcription for unattached draft audio."
            )

        job = self._transcriptions.get_latest_by_audio_id(recording.audio_id)
        if job is None:
            raise NotFoundError("No transcription job found for this audio recording.")

        if job.status in {TranscriptionStatus.PENDING, TranscriptionStatus.IN_PROGRESS}:
            snapshot = self._transcriber.get_job_status(
                job_name=job.aws_job_name,
                stored_output_location=job.transcript_location,
            )
            if snapshot.status == TranscriptionStatus.COMPLETED:
                if snapshot.transcript_text is None:
                    job.status = TranscriptionStatus.FAILED
                    job.error_message = (
                        "Completed transcription job returned no transcript text."
                    )
                    job.completed_at = utc_now()
                else:
                    job.status = TranscriptionStatus.COMPLETED
                    job.transcript_text = snapshot.transcript_text
                    job.detected_language = snapshot.detected_language or job.language_code
                    if snapshot.transcript_location:
                        job.transcript_location = snapshot.transcript_location
                    job.error_message = None
                    job.completed_at = utc_now()

                    if recording.recipe_id is not None:
                        linked_recipe = self._recipes.get_by_id(recording.recipe_id)
                        if (
                            linked_recipe is not None
                            and linked_recipe.status in _EDITABLE_RECIPE_STATUSES
                        ):
                            linked_recipe.original_transcript = snapshot.transcript_text
                            self._recipes.update(linked_recipe)
            elif snapshot.status == TranscriptionStatus.FAILED:
                job.status = TranscriptionStatus.FAILED
                job.error_message = (
                    snapshot.failure_reason or "Amazon Transcribe job failed."
                )
                job.completed_at = utc_now()
            else:
                job.status = snapshot.status

            self._transcriptions.save(job)
            self._db.commit()
            self._db.refresh(job)

        return job
