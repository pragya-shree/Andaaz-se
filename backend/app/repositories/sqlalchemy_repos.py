"""Concrete SQLAlchemy 2.x repository implementations."""

from datetime import datetime

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.domain import (
    AudioRecording,
    Family,
    FamilyMembership,
    Invitation,
    Recipe,
    RecipeExtractionJob,
    TranscriptionJob,
    User,
)
from app.models.enums import (
    AudioUploadStatus,
    ExtractionStatus,
    FamilyRole,
    InvitationStatus,
    RecipeStatus,
    TranscriptionStatus,
)


class SQLAlchemyUserRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, user_id: str) -> User | None:
        return self._db.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        return self._db.scalar(stmt)

    def get_by_cognito_sub(self, cognito_sub: str) -> User | None:
        stmt = select(User).where(User.cognito_sub == cognito_sub)
        return self._db.scalar(stmt)

    def add(self, user: User) -> User:
        self._db.add(user)
        self._db.flush()
        return user

    def update(self, user: User) -> User:
        self._db.add(user)
        self._db.flush()
        return user


class SQLAlchemyFamilyRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, family_id: str) -> Family | None:
        return self._db.get(Family, family_id)

    def list_for_user(self, user_id: str) -> list[Family]:
        stmt = (
            select(Family)
            .join(FamilyMembership, FamilyMembership.family_id == Family.family_id)
            .where(FamilyMembership.user_id == user_id)
            .order_by(Family.created_at.asc())
        )
        return list(self._db.scalars(stmt).all())

    def add(self, family: Family) -> Family:
        self._db.add(family)
        self._db.flush()
        return family

    def update(self, family: Family) -> Family:
        self._db.add(family)
        self._db.flush()
        return family

    def get_membership(self, family_id: str, user_id: str) -> FamilyMembership | None:
        stmt = select(FamilyMembership).where(
            FamilyMembership.family_id == family_id,
            FamilyMembership.user_id == user_id,
        )
        return self._db.scalar(stmt)

    def add_membership(self, membership: FamilyMembership) -> FamilyMembership:
        self._db.add(membership)
        self._db.flush()
        return membership

    def list_memberships(self, family_id: str) -> list[FamilyMembership]:
        stmt = (
            select(FamilyMembership)
            .options(joinedload(FamilyMembership.user))
            .where(FamilyMembership.family_id == family_id)
            .order_by(FamilyMembership.joined_at.asc())
        )
        return list(self._db.scalars(stmt).all())


class SQLAlchemyInvitationRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, invitation_id: str) -> Invitation | None:
        return self._db.get(Invitation, invitation_id)

    def get_by_code_hash(self, code_hash: str) -> Invitation | None:
        stmt = select(Invitation).where(Invitation.code_hash == code_hash)
        return self._db.scalar(stmt)

    def get_by_token_hash(self, token_hash: str) -> Invitation | None:
        stmt = select(Invitation).where(Invitation.token_hash == token_hash)
        return self._db.scalar(stmt)

    def list_for_family(self, family_id: str) -> list[Invitation]:
        stmt = (
            select(Invitation)
            .where(Invitation.family_id == family_id)
            .order_by(Invitation.created_at.desc())
        )
        return list(self._db.scalars(stmt).all())

    def add(self, invitation: Invitation) -> Invitation:
        self._db.add(invitation)
        self._db.flush()
        return invitation

    def save(self, invitation: Invitation) -> Invitation:
        self._db.add(invitation)
        self._db.flush()
        return invitation

    def update_status(
        self, invitation_id: str, status: InvitationStatus
    ) -> Invitation | None:
        invitation = self.get_by_id(invitation_id)
        if invitation is None:
            return None
        invitation.status = status
        self._db.flush()
        return invitation

    def consume_use_atomically(
        self,
        invitation_id: str,
        now: datetime,
        allowed_statuses: tuple[InvitationStatus, ...],
    ) -> bool:
        stmt = (
            update(Invitation)
            .where(
                Invitation.invitation_id == invitation_id,
                Invitation.uses_count < Invitation.max_uses,
                Invitation.expires_at > now,
                Invitation.status.in_(allowed_statuses),
            )
            .values(
                uses_count=Invitation.uses_count + 1,
                status=case(
                    (
                        Invitation.uses_count + 1 >= Invitation.max_uses,
                        InvitationStatus.ACCEPTED,
                    ),
                    else_=Invitation.status,
                ),
            )
        )
        result = self._db.execute(stmt)
        self._db.flush()
        return bool(result.rowcount and result.rowcount > 0)


class SQLAlchemyRecipeRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, recipe_id: str) -> Recipe | None:
        stmt = (
            select(Recipe)
            .options(
                joinedload(Recipe.contributor),
                selectinload(Recipe.ingredients),
                selectinload(Recipe.instructions),
            )
            .where(Recipe.recipe_id == recipe_id)
        )
        return self._db.scalar(stmt)

    def list_for_family(self, family_id: str) -> list[Recipe]:
        stmt = (
            select(Recipe)
            .where(Recipe.family_id == family_id)
            .order_by(Recipe.created_at.desc())
        )
        return list(self._db.scalars(stmt).all())

    def list_accessible(
        self,
        user_id: str,
        family_id: str | None = None,
        category: str | None = None,
        status: RecipeStatus | None = None,
        search: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Recipe], int]:
        visibility_filter = or_(
            Recipe.status.in_([RecipeStatus.PUBLISHED, RecipeStatus.APPROVED]),
            FamilyMembership.role == FamilyRole.OWNER,
            Recipe.contributor_id == user_id,
        )

        conditions = [
            FamilyMembership.user_id == user_id,
            visibility_filter,
        ]
        if family_id is not None:
            conditions.append(Recipe.family_id == family_id)
        if category is not None and category.strip():
            conditions.append(Recipe.category == category.strip())
        if status is not None:
            conditions.append(Recipe.status == status)
        if search is not None and search.strip():
            conditions.append(Recipe.title.ilike(f"%{search.strip()}%"))

        count_stmt = (
            select(func.count(Recipe.recipe_id))
            .join(FamilyMembership, FamilyMembership.family_id == Recipe.family_id)
            .where(*conditions)
        )
        total = int(self._db.scalar(count_stmt) or 0)

        items_stmt = (
            select(Recipe)
            .join(FamilyMembership, FamilyMembership.family_id == Recipe.family_id)
            .options(
                joinedload(Recipe.contributor),
                selectinload(Recipe.ingredients),
                selectinload(Recipe.instructions),
            )
            .where(*conditions)
            .order_by(Recipe.created_at.desc(), Recipe.recipe_id.asc())
            .limit(limit)
            .offset(offset)
        )
        items = list(self._db.scalars(items_stmt).all())
        return items, total

    def list_approved_or_published_for_user(
        self,
        user_id: str,
        limit: int = 100,
    ) -> list[Recipe]:
        stmt = (
            select(Recipe)
            .join(FamilyMembership, FamilyMembership.family_id == Recipe.family_id)
            .options(
                joinedload(Recipe.contributor),
                selectinload(Recipe.ingredients),
                selectinload(Recipe.instructions),
            )
            .where(
                FamilyMembership.user_id == user_id,
                Recipe.status.in_([RecipeStatus.APPROVED, RecipeStatus.PUBLISHED]),
            )
            .order_by(Recipe.created_at.desc(), Recipe.recipe_id.asc())
            .limit(limit)
        )
        return list(self._db.scalars(stmt).all())

    def count_audio_reference_uses(
        self, audio_reference: str, exclude_recipe_id: str | None = None
    ) -> int:
        conditions = [Recipe.audio_reference == audio_reference]
        if exclude_recipe_id is not None:
            conditions.append(Recipe.recipe_id != exclude_recipe_id)
        stmt = select(func.count(Recipe.recipe_id)).where(*conditions)
        return int(self._db.scalar(stmt) or 0)

    def add(self, recipe: Recipe) -> Recipe:
        self._db.add(recipe)
        self._db.flush()
        return recipe

    def update(self, recipe: Recipe) -> Recipe:
        self._db.add(recipe)
        self._db.flush()
        return recipe

    def delete(self, recipe_id: str) -> bool:
        recipe = self._db.get(Recipe, recipe_id)
        if recipe is None:
            return False
        self._db.delete(recipe)
        self._db.flush()
        return True


class SQLAlchemyAudioRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, audio_id: str) -> AudioRecording | None:
        return self._db.get(AudioRecording, audio_id)

    def list_by_recipe_id(self, recipe_id: str) -> list[AudioRecording]:
        stmt = select(AudioRecording).where(AudioRecording.recipe_id == recipe_id)
        return list(self._db.scalars(stmt).all())

    def list_expired_pending(
        self, family_id: str, cutoff: datetime
    ) -> list[AudioRecording]:
        stmt = select(AudioRecording).where(
            AudioRecording.family_id == family_id,
            AudioRecording.status == AudioUploadStatus.PENDING,
            AudioRecording.created_at < cutoff,
        )
        return list(self._db.scalars(stmt).all())

    def count_other_recordings_for_key(
        self, object_key: str, exclude_audio_id: str
    ) -> int:
        stmt = select(func.count(AudioRecording.audio_id)).where(
            AudioRecording.object_key == object_key,
            AudioRecording.audio_id != exclude_audio_id,
        )
        return int(self._db.scalar(stmt) or 0)

    def add(self, recording: AudioRecording) -> AudioRecording:
        self._db.add(recording)
        self._db.flush()
        return recording

    def save(self, recording: AudioRecording) -> AudioRecording:
        self._db.add(recording)
        self._db.flush()
        return recording

    def delete(self, audio_id: str) -> bool:
        recording = self._db.get(AudioRecording, audio_id)
        if recording is None:
            return False
        self._db.delete(recording)
        self._db.flush()
        return True


class SQLAlchemyTranscriptionRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, job_id: str) -> TranscriptionJob | None:
        return self._db.get(TranscriptionJob, job_id)

    def get_latest_by_audio_id(self, audio_id: str) -> TranscriptionJob | None:
        stmt = (
            select(TranscriptionJob)
            .where(TranscriptionJob.audio_id == audio_id)
            .order_by(TranscriptionJob.created_at.desc(), TranscriptionJob.job_id.desc())
            .limit(1)
        )
        return self._db.scalar(stmt)

    def get_active_by_audio_id(self, audio_id: str) -> TranscriptionJob | None:
        stmt = (
            select(TranscriptionJob)
            .where(
                TranscriptionJob.audio_id == audio_id,
                TranscriptionJob.status.in_(
                    [TranscriptionStatus.PENDING, TranscriptionStatus.IN_PROGRESS]
                ),
            )
            .order_by(TranscriptionJob.created_at.desc())
            .limit(1)
        )
        return self._db.scalar(stmt)

    def add(self, job: TranscriptionJob) -> TranscriptionJob:
        self._db.add(job)
        self._db.flush()
        return job

    def save(self, job: TranscriptionJob) -> TranscriptionJob:
        self._db.add(job)
        self._db.flush()
        return job


class SQLAlchemyExtractionRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, extraction_id: str) -> RecipeExtractionJob | None:
        return self._db.get(RecipeExtractionJob, extraction_id)

    def get_latest_by_audio_id(self, audio_id: str) -> RecipeExtractionJob | None:
        stmt = (
            select(RecipeExtractionJob)
            .where(RecipeExtractionJob.audio_id == audio_id)
            .order_by(
                RecipeExtractionJob.created_at.desc(),
                RecipeExtractionJob.extraction_id.desc(),
            )
            .limit(1)
        )
        return self._db.scalar(stmt)

    def get_active_by_audio_id(self, audio_id: str) -> RecipeExtractionJob | None:
        stmt = (
            select(RecipeExtractionJob)
            .where(
                RecipeExtractionJob.audio_id == audio_id,
                RecipeExtractionJob.status.in_(
                    [ExtractionStatus.PENDING, ExtractionStatus.IN_PROGRESS]
                ),
            )
            .order_by(RecipeExtractionJob.created_at.desc())
            .limit(1)
        )
        return self._db.scalar(stmt)

    def add(self, job: RecipeExtractionJob) -> RecipeExtractionJob:
        self._db.add(job)
        self._db.flush()
        return job

    def save(self, job: RecipeExtractionJob) -> RecipeExtractionJob:
        self._db.add(job)
        self._db.flush()
        return job
