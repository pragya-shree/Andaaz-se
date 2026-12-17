"""Domain business logic for secure S3 audio upload, confirmation, and playback."""

from datetime import timedelta
from pathlib import PurePosixPath
import re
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
from app.models.domain import AudioRecording, Recipe, User
from app.models.enums import AudioUploadStatus, FamilyRole, RecipeStatus
from app.repositories.interfaces import (
    AudioRepository,
    FamilyRepository,
    RecipeRepository,
)
from app.schemas.audio import (
    AudioCleanupResponse,
    AudioConfirmRequest,
    AudioPlaybackUrlResponse,
    AudioUploadUrlRequest,
    AudioUploadUrlResponse,
)
from app.services.s3_storage import S3AudioStorage

_SAFE_EXT_RE = re.compile(r"^\.[a-z0-9]{1,10}$")
_EDITABLE_RECIPE_STATUSES = frozenset(
    {RecipeStatus.UPLOADING, RecipeStatus.DRAFT, RecipeStatus.FAILED}
)
_MEMBER_VISIBLE_RECIPE_STATUSES = frozenset(
    {RecipeStatus.APPROVED, RecipeStatus.PUBLISHED}
)


def _extract_safe_extension(filename: str) -> str:
    ext = PurePosixPath(filename.strip()).suffix.lower()
    if ext and _SAFE_EXT_RE.match(ext):
        return ext
    return ".bin"


class AudioService:
    def __init__(
        self,
        families: FamilyRepository,
        recipes: RecipeRepository,
        audio_repo: AudioRepository,
        storage: S3AudioStorage,
        settings: Settings,
        db: Session,
    ) -> None:
        self._families = families
        self._recipes = recipes
        self._audio = audio_repo
        self._storage = storage
        self._settings = settings
        self._db = db

    def _require_family_membership(self, family_id: str, user: User) -> FamilyRole:
        family = self._families.get_by_id(family_id)
        if family is None:
            raise NotFoundError("Family not found.")
        membership = self._families.get_membership(family_id, user.user_id)
        if membership is None:
            raise PermissionDeniedError("You are not a member of this family.")
        return membership.role

    def _require_editable_recipe(
        self, recipe_id: str, family_id: str, user: User, role: FamilyRole
    ) -> Recipe:
        recipe = self._recipes.get_by_id(recipe_id)
        if recipe is None or recipe.family_id != family_id:
            raise NotFoundError("Recipe not found in this family.")
        if role != FamilyRole.OWNER:
            if recipe.contributor_id != user.user_id:
                raise PermissionDeniedError(
                    "You can only attach audio to your own recipe drafts."
                )
            if recipe.status not in _EDITABLE_RECIPE_STATUSES:
                raise PermissionDeniedError(
                    "Contributors can only attach audio to UPLOADING, DRAFT, or FAILED recipes."
                )
        return recipe

    def create_upload_url(
        self, user: User, payload: AudioUploadUrlRequest
    ) -> AudioUploadUrlResponse:
        allowed_types = {
            item.strip().lower() for item in self._settings.audio_allowed_mime_types
        }
        if payload.content_type not in allowed_types:
            raise InvalidOperationError(
                f"Unsupported audio content type '{payload.content_type}'."
            )

        if payload.size_bytes > self._settings.audio_max_size_bytes:
            raise InvalidOperationError(
                f"Audio file exceeds maximum allowed size of {self._settings.audio_max_size_bytes} bytes."
            )

        role = self._require_family_membership(payload.family_id, user)

        if payload.recipe_id is not None:
            self._require_editable_recipe(
                payload.recipe_id, payload.family_id, user, role
            )

        audio_id = str(uuid.uuid4())
        ext = _extract_safe_extension(payload.filename)
        object_key = f"families/{payload.family_id}/audio/{audio_id}{ext}"

        presigned = self._storage.create_presigned_upload(
            object_key=object_key,
            content_type=payload.content_type,
            expires_in_seconds=self._settings.s3_presigned_url_expiry_seconds,
        )

        recording = AudioRecording(
            audio_id=audio_id,
            family_id=payload.family_id,
            uploader_id=user.user_id,
            recipe_id=payload.recipe_id,
            object_key=object_key,
            original_filename=PurePosixPath(payload.filename).name[:255] or f"audio{ext}",
            content_type=payload.content_type,
            declared_size_bytes=payload.size_bytes,
            status=AudioUploadStatus.PENDING,
        )
        self._audio.add(recording)
        self._db.commit()

        return AudioUploadUrlResponse(
            audio_id=recording.audio_id,
            upload_url=presigned.upload_url,
            method=presigned.method,
            required_headers=presigned.required_headers,
            expires_in_seconds=presigned.expires_in_seconds,
            status=recording.status,
        )

    def confirm_upload(
        self, user: User, payload: AudioConfirmRequest
    ) -> AudioRecording:
        recording = self._audio.get_by_id(payload.audio_id)
        if recording is None:
            raise NotFoundError("Audio recording not found.")

        membership = self._families.get_membership(recording.family_id, user.user_id)
        if membership is None:
            # Return 404 to prevent leaking cross-family audio existence.
            raise NotFoundError("Audio recording not found.")

        if (
            membership.role != FamilyRole.OWNER
            and recording.uploader_id != user.user_id
        ):
            raise PermissionDeniedError(
                "Only the uploader or family owner can confirm this audio upload."
            )

        if recording.status == AudioUploadStatus.CONFIRMED:
            raise ConflictError("Audio upload has already been confirmed.")

        target_recipe_id = payload.recipe_id or recording.recipe_id
        target_recipe: Recipe | None = None
        if target_recipe_id is not None:
            target_recipe = self._require_editable_recipe(
                target_recipe_id, recording.family_id, user, membership.role
            )

        metadata = self._storage.head_object(recording.object_key)
        if metadata is None:
            recording.status = AudioUploadStatus.FAILED
            self._audio.save(recording)
            self._db.commit()
            raise InvalidOperationError(
                "Uploaded audio object was not found in S3 storage."
            )

        if (
            metadata.content_length <= 0
            or metadata.content_length > self._settings.audio_max_size_bytes
        ):
            recording.status = AudioUploadStatus.FAILED
            self._audio.save(recording)
            self._db.commit()
            raise InvalidOperationError(
                "Uploaded audio object size is invalid or exceeds allowed limits."
            )

        if metadata.content_type:
            normalized_meta_type = metadata.content_type.split(";")[0].strip().lower()
            allowed_types = {
                item.strip().lower() for item in self._settings.audio_allowed_mime_types
            }
            if (
                normalized_meta_type != "binary/octet-stream"
                and normalized_meta_type not in allowed_types
            ):
                recording.status = AudioUploadStatus.FAILED
                self._audio.save(recording)
                self._db.commit()
                raise InvalidOperationError(
                    f"Uploaded object content type '{normalized_meta_type}' is not allowed."
                )

        recording.status = AudioUploadStatus.CONFIRMED
        recording.verified_size_bytes = metadata.content_length
        recording.confirmed_at = utc_now()
        if target_recipe is not None:
            recording.recipe_id = target_recipe.recipe_id
            target_recipe.audio_reference = f"audio://{recording.audio_id}"
            self._recipes.update(target_recipe)

        self._audio.save(recording)
        self._db.commit()
        self._db.refresh(recording)
        return recording

    def get_playback_url(self, audio_id: str, user: User) -> AudioPlaybackUrlResponse:
        recording = self._audio.get_by_id(audio_id)
        if recording is None:
            raise NotFoundError("Audio recording not found.")

        membership = self._families.get_membership(recording.family_id, user.user_id)
        if membership is None:
            raise NotFoundError("Audio recording not found.")

        if recording.status != AudioUploadStatus.CONFIRMED:
            raise ConflictError(
                "Audio playback is only available after the upload is confirmed."
            )

        if recording.recipe_id is not None:
            recipe = self._recipes.get_by_id(recording.recipe_id)
            if (
                recipe is not None
                and recipe.status not in _MEMBER_VISIBLE_RECIPE_STATUSES
                and membership.role != FamilyRole.OWNER
                and recipe.contributor_id != user.user_id
            ):
                raise PermissionDeniedError(
                    "You do not have permission to play audio for this unpublished recipe."
                )
        elif (
            membership.role != FamilyRole.OWNER
            and recording.uploader_id != user.user_id
        ):
            raise PermissionDeniedError(
                "Only the uploader or family owner can play unattached draft audio."
            )

        playback_url = self._storage.create_presigned_playback_url(
            object_key=recording.object_key,
            expires_in_seconds=self._settings.s3_presigned_url_expiry_seconds,
        )

        return AudioPlaybackUrlResponse(
            audio_id=recording.audio_id,
            playback_url=playback_url,
            expires_in_seconds=self._settings.s3_presigned_url_expiry_seconds,
            content_type=recording.content_type,
        )

    def delete_audio(self, audio_id: str, user: User) -> None:
        recording = self._audio.get_by_id(audio_id)
        if recording is None:
            raise NotFoundError("Audio recording not found.")

        membership = self._families.get_membership(recording.family_id, user.user_id)
        if membership is None:
            raise NotFoundError("Audio recording not found.")

        if (
            membership.role != FamilyRole.OWNER
            and recording.uploader_id != user.user_id
        ):
            raise PermissionDeniedError(
                "Only the uploader or family owner can delete this audio recording."
            )

        audio_ref = f"audio://{recording.audio_id}"
        if recording.recipe_id is not None:
            recipe = self._recipes.get_by_id(recording.recipe_id)
            if recipe is not None and recipe.status not in _EDITABLE_RECIPE_STATUSES:
                raise ConflictError(
                    "Cannot delete audio linked to an approved or published recipe."
                )
            if recipe is not None and recipe.audio_reference == audio_ref:
                recipe.audio_reference = None
                self._recipes.update(recipe)

        other_recipe_uses = self._recipes.count_audio_reference_uses(
            audio_ref,
            exclude_recipe_id=recording.recipe_id,
        )
        if other_recipe_uses > 0:
            raise ConflictError(
                "Audio recording is still referenced by another recipe and cannot be deleted."
            )

        other_recordings = self._audio.count_other_recordings_for_key(
            recording.object_key, recording.audio_id
        )
        if other_recordings == 0 and recording.status == AudioUploadStatus.CONFIRMED:
            self._storage.delete_object(recording.object_key)
        elif other_recordings == 0 and recording.status == AudioUploadStatus.PENDING:
            # Clean up any partial/abandoned upload in S3 if present; ignores 404.
            self._storage.delete_object(recording.object_key)

        self._audio.delete(recording.audio_id)
        self._db.commit()

    def cleanup_expired_pending_uploads(
        self,
        family_id: str,
        user: User,
        max_age_hours: int | None = None,
    ) -> AudioCleanupResponse:
        role = self._require_family_membership(family_id, user)
        if role != FamilyRole.OWNER:
            raise PermissionDeniedError(
                "Only the family owner can run pending audio cleanup."
            )

        age_hours = (
            max_age_hours
            if max_age_hours is not None
            else self._settings.pending_audio_cleanup_hours
        )
        cutoff = utc_now() - timedelta(hours=max(0, age_hours))
        expired = self._audio.list_expired_pending(family_id, cutoff)

        deleted_count = 0
        s3_deleted = 0
        for recording in expired:
            audio_ref = f"audio://{recording.audio_id}"
            if self._recipes.count_audio_reference_uses(audio_ref) > 0:
                continue
            other_recordings = self._audio.count_other_recordings_for_key(
                recording.object_key, recording.audio_id
            )
            if other_recordings == 0:
                self._storage.delete_object(recording.object_key)
                s3_deleted += 1
            if self._audio.delete(recording.audio_id):
                deleted_count += 1

        self._db.commit()
        return AudioCleanupResponse(
            deleted_count=deleted_count,
            s3_objects_deleted=s3_deleted,
        )
