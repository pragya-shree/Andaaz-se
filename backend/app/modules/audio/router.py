"""Audio upload, confirmation, and authorized playback endpoints under /api/v1/audio."""

import hmac
import json
import logging
from urllib.parse import urlparse

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, Query, Request, Response, UploadFile, status
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import get_db, utc_now
from app.core.exceptions import (
    DomainError,
    InvalidOperationError,
    NotFoundError,
    PayloadTooLargeError,
    PermissionDeniedError,
)
from app.core.http_errors import to_http_exception
from app.core.observability import emit_cloudwatch_emf_metric, log_structured_event
from app.core.rate_limit import enforce_rate_limit
from app.models.domain import TranscriptionJob, User
from app.models.enums import TranscriptionStatus
from app.modules.ai.service import RecipeExtractionService
from app.modules.audio.service import AudioService
from app.modules.audio.transcription_service import TranscriptionService
from app.modules.auth.dependencies import get_current_user
from app.repositories.sqlalchemy_repos import (
    SQLAlchemyAudioRepository,
    SQLAlchemyExtractionRepository,
    SQLAlchemyFamilyRepository,
    SQLAlchemyRecipeRepository,
    SQLAlchemyTranscriptionRepository,
)
from app.schemas.ai import (
    DirectAudioRecipeExtractionResponse,
    GeminiModelCheckResponse,
    RecipeExtractionJobResponse,
)
from app.schemas.audio import (
    AudioCleanupResponse,
    AudioConfirmRequest,
    AudioPlaybackUrlResponse,
    AudioRecordingResponse,
    AudioTranscribeRequest,
    AudioUploadUrlRequest,
    AudioUploadUrlResponse,
    TranscriptionJobResponse,
)
from app.services.bedrock_service import Boto3BedrockRecipeExtractor, RecipeExtractor
from app.services.gemini_service import DirectAudioExtractor, GeminiAudioExtractor
from app.services.s3_storage import Boto3S3AudioStorage, S3AudioStorage
from app.services.transcribe_service import AudioTranscriber, Boto3AudioTranscriber

router = APIRouter(prefix="/audio", tags=["audio"])


def get_s3_audio_storage(
    settings: Settings = Depends(get_settings),
) -> S3AudioStorage:
    try:
        return Boto3S3AudioStorage(settings)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


def _get_audio_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    storage: S3AudioStorage = Depends(get_s3_audio_storage),
) -> AudioService:
    return AudioService(
        families=SQLAlchemyFamilyRepository(db),
        recipes=SQLAlchemyRecipeRepository(db),
        audio_repo=SQLAlchemyAudioRepository(db),
        storage=storage,
        settings=settings,
        db=db,
    )


def get_audio_transcriber(
    settings: Settings = Depends(get_settings),
) -> AudioTranscriber:
    try:
        return Boto3AudioTranscriber(settings)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


def _get_transcription_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    transcriber: AudioTranscriber = Depends(get_audio_transcriber),
) -> TranscriptionService:
    return TranscriptionService(
        families=SQLAlchemyFamilyRepository(db),
        recipes=SQLAlchemyRecipeRepository(db),
        audio_repo=SQLAlchemyAudioRepository(db),
        transcriptions=SQLAlchemyTranscriptionRepository(db),
        transcriber=transcriber,
        settings=settings,
        db=db,
    )


def get_recipe_extractor(
    settings: Settings = Depends(get_settings),
) -> RecipeExtractor:
    try:
        return Boto3BedrockRecipeExtractor(settings)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


def _get_extraction_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    extractor: RecipeExtractor = Depends(get_recipe_extractor),
) -> RecipeExtractionService:
    return RecipeExtractionService(
        families=SQLAlchemyFamilyRepository(db),
        recipes=SQLAlchemyRecipeRepository(db),
        audio_repo=SQLAlchemyAudioRepository(db),
        transcriptions=SQLAlchemyTranscriptionRepository(db),
        extractions=SQLAlchemyExtractionRepository(db),
        extractor=extractor,
        settings=settings,
        db=db,
    )


def _get_extraction_read_service(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RecipeExtractionService:
    return RecipeExtractionService(
        families=SQLAlchemyFamilyRepository(db),
        recipes=SQLAlchemyRecipeRepository(db),
        audio_repo=SQLAlchemyAudioRepository(db),
        transcriptions=SQLAlchemyTranscriptionRepository(db),
        extractions=SQLAlchemyExtractionRepository(db),
        extractor=None,
        settings=settings,
        db=db,
    )


def get_direct_audio_extractor(
    settings: Settings = Depends(get_settings),
) -> DirectAudioExtractor:
    try:
        return GeminiAudioExtractor(settings)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


def _enforce_gemini_rate_limit(
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> None:
    enforce_rate_limit(
        scope="gemini_extract",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.rate_limit_gemini_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    enforce_rate_limit(
        scope="gemini_daily",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.gemini_daily_quota_per_user,
        window_seconds=86400,
        settings=settings,
        db=db,
    )


def _enforce_upload_rate_limit(
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> None:
    enforce_rate_limit(
        scope="audio_upload_url",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.rate_limit_upload_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )


def _enforce_transcribe_rate_limit(
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> None:
    enforce_rate_limit(
        scope="audio_transcribe",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.rate_limit_transcribe_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    enforce_rate_limit(
        scope="audio_transcribe_daily",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.transcribe_daily_quota_per_user,
        window_seconds=86400,
        settings=settings,
        db=db,
    )


def _enforce_extraction_rate_limit(
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> None:
    enforce_rate_limit(
        scope="bedrock_extract",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.rate_limit_bedrock_per_minute,
        window_seconds=60,
        settings=settings,
        db=db,
    )
    enforce_rate_limit(
        scope="bedrock_daily",
        subject_key=f"user:{current_user.user_id}",
        limit=settings.bedrock_daily_quota_per_user,
        window_seconds=86400,
        settings=settings,
        db=db,
    )


@router.post(
    "/upload-url",
    response_model=AudioUploadUrlResponse,
    summary="Request a presigned S3 upload URL for a family recipe recording",
    description=(
        "Validates audio MIME type, maximum size, and active family membership, then generates "
        "a private family-scoped S3 object key and short-lived presigned PUT URL. "
        "Requires Amazon S3 configuration (S3_AUDIO_BUCKET)."
    ),
)
def request_audio_upload_url(
    payload: AudioUploadUrlRequest,
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(_enforce_upload_rate_limit),
    service: AudioService = Depends(_get_audio_service),
) -> AudioUploadUrlResponse:
    try:
        return service.create_upload_url(current_user, payload)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/confirm",
    response_model=AudioRecordingResponse,
    summary="Confirm an uploaded audio recording in S3",
    description=(
        "Checks via S3 HeadObject that the recording exists and matches size/MIME limits, "
        "marks it CONFIRMED, and optionally associates it with an authorized recipe."
    ),
)
def confirm_audio_upload(
    payload: AudioConfirmRequest,
    current_user: User = Depends(get_current_user),
    service: AudioService = Depends(_get_audio_service),
) -> AudioRecordingResponse:
    try:
        recording = service.confirm_upload(current_user, payload)
        return AudioRecordingResponse.model_validate(recording)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/{audio_id}/playback-url",
    response_model=AudioPlaybackUrlResponse,
    summary="Get a short-lived presigned playback URL for a confirmed audio recording",
    description=(
        "Verifies authentication, family membership, recipe visibility, and CONFIRMED upload status "
        "before issuing a short-lived presigned S3 GET URL."
    ),
)
def get_audio_playback_url(
    audio_id: str,
    current_user: User = Depends(get_current_user),
    service: AudioService = Depends(_get_audio_service),
) -> AudioPlaybackUrlResponse:
    try:
        return service.get_playback_url(audio_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/{audio_id}/transcribe",
    response_model=TranscriptionJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start an asynchronous Amazon Transcribe job for a confirmed audio recording",
    description=(
        "Requires confirmed S3 audio, active family membership, edit permissions on the recording "
        "or recipe draft, and an explicit supported Amazon Transcribe locale (hi-IN, en-IN, en-US, en-GB). "
        "Prevents duplicate active transcription jobs for the same recording."
    ),
)
def start_audio_transcription(
    audio_id: str,
    payload: AudioTranscribeRequest,
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(_enforce_transcribe_rate_limit),
    service: TranscriptionService = Depends(_get_transcription_service),
) -> TranscriptionJobResponse:
    try:
        job = service.start_transcription(audio_id, current_user, payload)
        return TranscriptionJobResponse.model_validate(job)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/{audio_id}/transcription",
    response_model=TranscriptionJobResponse,
    summary="Get transcription job status and preserved transcript for an audio recording",
    description=(
        "Polls Amazon Transcribe for active jobs, persists the exact completed transcript when ready, "
        "and enforces family membership and recipe draft visibility rules."
    ),
)
def get_audio_transcription(
    audio_id: str,
    current_user: User = Depends(get_current_user),
    service: TranscriptionService = Depends(_get_transcription_service),
) -> TranscriptionJobResponse:
    try:
        job = service.get_transcription(audio_id, current_user)
        return TranscriptionJobResponse.model_validate(job)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


def _run_background_extraction(
    extraction_id: str,
    db_bind,
    extractor: RecipeExtractor,
    settings: Settings,
) -> None:
    session_factory = sessionmaker(
        bind=db_bind,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    with session_factory() as bg_db:
        bg_service = RecipeExtractionService(
            families=SQLAlchemyFamilyRepository(bg_db),
            recipes=SQLAlchemyRecipeRepository(bg_db),
            audio_repo=SQLAlchemyAudioRepository(bg_db),
            transcriptions=SQLAlchemyTranscriptionRepository(bg_db),
            extractions=SQLAlchemyExtractionRepository(bg_db),
            extractor=extractor,
            settings=settings,
            db=bg_db,
        )
        bg_service.execute_extraction_job(extraction_id, raise_on_error=False)


@router.post(
    "/{audio_id}/extract-recipe",
    response_model=RecipeExtractionJobResponse,
    summary="Extract a structured recipe draft from a completed audio transcription via Amazon Bedrock",
    description=(
        "Requires a COMPLETED transcription job, active family membership, and draft edit permissions. "
        "Supports optional async_job=true to enqueue background execution and return HTTP 202 immediately "
        "for polling via GET /audio/{audio_id}/extraction without risking API Gateway timeouts."
    ),
)
def extract_recipe_from_audio(
    audio_id: str,
    background_tasks: BackgroundTasks,
    response: Response,
    async_job: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(_enforce_extraction_rate_limit),
    service: RecipeExtractionService = Depends(_get_extraction_service),
    extractor: RecipeExtractor = Depends(get_recipe_extractor),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> RecipeExtractionJobResponse:
    try:
        if async_job:
            queued = service.start_extraction_async(audio_id, current_user)
            response.status_code = status.HTTP_202_ACCEPTED
            background_tasks.add_task(
                _run_background_extraction,
                queued.extraction_id,
                db.get_bind(),
                extractor,
                settings,
            )
            return queued
        return service.extract_recipe(audio_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.delete(
    "/{audio_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an audio recording and clean up unreferenced S3 storage",
)
def delete_audio_recording(
    audio_id: str,
    current_user: User = Depends(get_current_user),
    service: AudioService = Depends(_get_audio_service),
) -> Response:
    try:
        service.delete_audio(audio_id, current_user)
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/cleanup-pending",
    response_model=AudioCleanupResponse,
    summary="Clean up abandoned expired PENDING audio uploads for a family (Owner only)",
)
def cleanup_pending_audio(
    family_id: str = Query(min_length=1),
    max_age_hours: int | None = Query(default=None, ge=0, le=720),
    current_user: User = Depends(get_current_user),
    service: AudioService = Depends(_get_audio_service),
) -> AudioCleanupResponse:
    try:
        return service.cleanup_expired_pending_uploads(
            family_id, current_user, max_age_hours=max_age_hours
        )
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/{audio_id}/extraction",
    response_model=RecipeExtractionJobResponse,
    summary="Get the latest Bedrock recipe extraction status and structured draft metadata",
    description=(
        "Returns the latest extraction status, structured output metadata, and human-review flag "
        "while enforcing family membership and recipe draft visibility."
    ),
)
def get_audio_recipe_extraction(
    audio_id: str,
    current_user: User = Depends(get_current_user),
    service: RecipeExtractionService = Depends(_get_extraction_read_service),
) -> RecipeExtractionJobResponse:
    try:
        return service.get_extraction(audio_id, current_user)
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.get(
    "/ai-model-check",
    response_model=GeminiModelCheckResponse,
    summary="Verify configured Gemini model availability without consuming generation tokens",
    description=(
        "Checks via Google Gen AI SDK metadata lookup whether the configured GEMINI_MODEL_ID "
        "is accessible on the project's API key and supports generateContent."
    ),
)
def check_gemini_model_availability(
    _current_user: User = Depends(get_current_user),
    extractor: DirectAudioExtractor = Depends(get_direct_audio_extractor),
) -> GeminiModelCheckResponse:
    try:
        return extractor.verify_model_availability()
    except DomainError as exc:
        raise to_http_exception(exc) from exc


@router.post(
    "/extract-direct",
    response_model=DirectAudioRecipeExtractionResponse,
    summary="Extract structured recipe draft directly from recorded audio using Gemini",
    description=(
        "Accepts an authenticated family member's recorded audio file directly via multipart/form-data "
        "and returns validated structured recipe details without persisting raw audio files."
    ),
)
async def extract_recipe_directly_from_audio(
    family_id: str = Form(..., min_length=1),
    language: str = Form(default="Hinglish", min_length=1, max_length=40),
    audio_file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    _rate_limit: None = Depends(_enforce_gemini_rate_limit),
    extractor: DirectAudioExtractor = Depends(get_direct_audio_extractor),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> DirectAudioRecipeExtractionResponse:
    try:
        families = SQLAlchemyFamilyRepository(db)
        if families.get_by_id(family_id) is None:
            raise NotFoundError("Family not found.")
        if families.get_membership(family_id, current_user.user_id) is None:
            raise PermissionDeniedError("You are not a member of this family.")

        normalized_mime = (audio_file.content_type or "").split(";")[0].strip().lower()
        allowed_mimes = {item.strip().lower() for item in settings.audio_allowed_mime_types}
        if not normalized_mime or normalized_mime not in allowed_mimes:
            raise InvalidOperationError(
                f"Unsupported audio MIME type '{normalized_mime or 'unknown'}'."
            )

        max_bytes = settings.gemini_max_audio_size_bytes
        chunks: list[bytes] = []
        total_read = 0
        while True:
            chunk = await audio_file.read(65_536)
            if not chunk:
                break
            total_read += len(chunk)
            if total_read > max_bytes:
                raise PayloadTooLargeError(
                    f"Audio recording exceeds maximum size of {max_bytes // (1024 * 1024)} MiB."
                )
            chunks.append(chunk)

        audio_bytes = b"".join(chunks)
        if not audio_bytes:
            raise InvalidOperationError("Uploaded audio recording is empty.")

        result = extractor.extract_from_audio(
            audio_bytes=audio_bytes,
            mime_type=normalized_mime,
            language_hint=language.strip() or "Hinglish",
        )
        return DirectAudioRecipeExtractionResponse(
            model_id=result.model_id,
            language_hint=language.strip() or "Hinglish",
            original_transcript=result.original_transcript,
            structured_recipe=result.payload,
            requires_human_review=True,
        )
    except DomainError as exc:
        raise to_http_exception(exc) from exc
    finally:
        await audio_file.close()


_sns_logger = logging.getLogger("andaaz_se.audio.sns")


def _is_valid_sns_cert_url(cert_url: str | None) -> bool:
    if not cert_url:
        return False
    parsed = urlparse(cert_url)
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and parsed.hostname.startswith("sns.")
        and parsed.hostname.endswith(".amazonaws.com")
    )


@router.post(
    "/sns/transcribe-complete",
    summary="Idempotent SNS/Lambda webhook for Amazon Transcribe job completion",
)
async def handle_transcribe_sns_notification(
    request: Request,
    x_andaaz_lambda_secret: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    try:
        body = await request.json()
    except Exception:
        raise to_http_exception(InvalidOperationError("Invalid SNS JSON payload."))

    if not isinstance(body, dict):
        raise to_http_exception(InvalidOperationError("SNS payload must be a JSON object."))

    secret_configured = bool(settings.lambda_webhook_secret and settings.lambda_webhook_secret.strip())
    topic_configured = bool(settings.sns_transcribe_topic_arn and settings.sns_transcribe_topic_arn.strip())

    secret_ok = (
        secret_configured
        and x_andaaz_lambda_secret is not None
        and hmac.compare_digest(x_andaaz_lambda_secret, settings.lambda_webhook_secret or "")
    )
    topic_ok = (
        topic_configured
        and body.get("TopicArn") == settings.sns_transcribe_topic_arn
        and _is_valid_sns_cert_url(body.get("SigningCertURL"))
    )

    if not secret_ok and not topic_ok:
        raise to_http_exception(
            PermissionDeniedError("Unauthenticated or unexpected SNS notification.")
        )

    msg_type = body.get("Type", "Notification")
    if msg_type == "SubscriptionConfirmation":
        log_structured_event(
            _sns_logger,
            "sns_subscription_confirmation_received",
            topic_arn=body.get("TopicArn"),
        )
        return {"status": "subscription_confirmation_acknowledged"}

    raw_msg = body.get("Message", "{}")
    try:
        message_data = json.loads(raw_msg) if isinstance(raw_msg, str) else raw_msg
    except json.JSONDecodeError:
        raise to_http_exception(InvalidOperationError("Malformed SNS Message JSON."))

    aws_job_name = message_data.get("TranscriptionJobName")
    job_status = str(message_data.get("TranscriptionJobStatus") or "").upper()
    if not aws_job_name:
        raise to_http_exception(InvalidOperationError("Missing TranscriptionJobName."))

    job = (
        db.query(TranscriptionJob)
        .filter(TranscriptionJob.aws_job_name == aws_job_name)
        .first()
    )
    if job is None:
        return {"status": "ignored_unknown_job"}

    if job.status in {TranscriptionStatus.COMPLETED, TranscriptionStatus.FAILED}:
        return {"status": "already_processed", "job_id": job.job_id}

    if job_status == "FAILED":
        job.status = TranscriptionStatus.FAILED
        job.error_message = str(
            message_data.get("FailureReason") or "Amazon Transcribe reported job failure."
        )
        job.completed_at = utc_now()
        db.commit()
        emit_cloudwatch_emf_metric(
            _sns_logger,
            metric_name="TranscribeJobFailed",
            value=1,
        )
        return {"status": "marked_failed", "job_id": job.job_id}

    if job_status == "COMPLETED":
        if settings.transcribe_is_configured:
            transcriber = Boto3AudioTranscriber(settings)
            snapshot = transcriber.get_job_status(
                job_name=job.aws_job_name,
                stored_output_location=job.transcript_location,
            )
            if snapshot.transcript_text:
                job.transcript_text = snapshot.transcript_text
            if snapshot.detected_language:
                job.detected_language = snapshot.detected_language
        elif isinstance(message_data.get("TranscriptText"), str):
            job.transcript_text = message_data["TranscriptText"]

        job.status = TranscriptionStatus.COMPLETED
        job.completed_at = utc_now()
        db.commit()
        emit_cloudwatch_emf_metric(
            _sns_logger,
            metric_name="TranscribeJobCompleted",
            value=1,
        )
        return {"status": "completed", "job_id": job.job_id}

    return {"status": "ignored_status", "job_id": job.job_id}
