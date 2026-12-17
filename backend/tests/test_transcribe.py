from collections.abc import Generator
import io
import json
from pathlib import Path
from unittest.mock import MagicMock

from botocore.exceptions import BotoCoreError, ClientError
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import create_engine_from_url, get_db, init_db
from app.main import create_app
from app.models import (
    AudioRecording,
    AudioUploadStatus,
    Family,
    FamilyMembership,
    FamilyRole,
    Recipe,
    RecipeStatus,
    TranscriptionJob,
    TranscriptionStatus,
    User,
)
from app.modules.audio.router import get_audio_transcriber
from app.services.transcribe_service import (
    Boto3AudioTranscriber,
    TranscribeJobSnapshot,
    TranscribeJobSubmission,
)


class FakeTranscriber:
    """In-memory test double for AudioTranscriber."""

    def __init__(self) -> None:
        self.started_calls: list[dict[str, str]] = []
        self.snapshots: dict[str, list[TranscribeJobSnapshot]] = {}

    def start_job(
        self,
        *,
        job_name: str,
        media_object_key: str,
        media_format: str,
        language_code: str,
        output_key: str,
    ) -> TranscribeJobSubmission:
        self.started_calls.append(
            {
                "job_name": job_name,
                "media_object_key": media_object_key,
                "media_format": media_format,
                "language_code": language_code,
                "output_key": output_key,
            }
        )
        return TranscribeJobSubmission(
            aws_job_name=job_name,
            status=TranscriptionStatus.IN_PROGRESS,
            language_code=language_code,
            output_location=f"s3://andaaz-audio-bucket/{output_key}",
        )

    def get_job_status(
        self,
        *,
        job_name: str,
        stored_output_location: str | None = None,
    ) -> TranscribeJobSnapshot:
        queue = self.snapshots.get(job_name)
        if queue and len(queue) > 0:
            return queue.pop(0)
        return TranscribeJobSnapshot(
            aws_job_name=job_name,
            status=TranscriptionStatus.IN_PROGRESS,
            language_code=None,
            transcript_location=stored_output_location,
        )


@pytest.fixture()
def transcribe_env(
    tmp_path: Path,
) -> Generator[
    tuple[
        TestClient,
        sessionmaker[Session],
        FakeTranscriber,
        dict[str, User],
        dict[str, Family],
        dict[str, Recipe],
        dict[str, AudioRecording],
    ],
    None,
    None,
]:
    db_file = tmp_path / "transcribe_test.db"
    test_engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(test_engine)
    testing_session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    with testing_session_local() as db:
        owner = User(name="Kamla Mehta", email="kamla@example.com")
        member = User(name="Ananya Mehta", email="ananya@example.com")
        outsider = User(name="Vikram Rao", email="vikram@example.com")
        db.add_all([owner, member, outsider])
        db.flush()

        mehta = Family(family_name="Mehta Parivaar Kitchen", owner_id=owner.user_id)
        db.add(mehta)
        db.flush()

        db.add_all(
            [
                FamilyMembership(
                    family_id=mehta.family_id,
                    user_id=owner.user_id,
                    role=FamilyRole.OWNER,
                ),
                FamilyMembership(
                    family_id=mehta.family_id,
                    user_id=member.user_id,
                    role=FamilyRole.MEMBER,
                ),
            ]
        )

        owner_draft = Recipe(
            family_id=mehta.family_id,
            contributor_id=owner.user_id,
            title="Dadi Kali Dal",
            original_language="Hindi",
            status=RecipeStatus.DRAFT,
        )
        member_draft = Recipe(
            family_id=mehta.family_id,
            contributor_id=member.user_id,
            title="Ananya Sabzi",
            original_language="Hinglish",
            status=RecipeStatus.DRAFT,
        )
        db.add_all([owner_draft, member_draft])
        db.flush()

        confirmed_audio = AudioRecording(
            family_id=mehta.family_id,
            uploader_id=owner.user_id,
            recipe_id=owner_draft.recipe_id,
            object_key=f"families/{mehta.family_id}/audio/confirmed-dal.webm",
            original_filename="kali_dal.webm",
            content_type="audio/webm",
            declared_size_bytes=4096,
            verified_size_bytes=4096,
            status=AudioUploadStatus.CONFIRMED,
        )
        pending_audio = AudioRecording(
            family_id=mehta.family_id,
            uploader_id=owner.user_id,
            recipe_id=owner_draft.recipe_id,
            object_key=f"families/{mehta.family_id}/audio/pending-dal.mp3",
            original_filename="pending.mp3",
            content_type="audio/mpeg",
            declared_size_bytes=2048,
            status=AudioUploadStatus.PENDING,
        )
        member_audio = AudioRecording(
            family_id=mehta.family_id,
            uploader_id=member.user_id,
            recipe_id=member_draft.recipe_id,
            object_key=f"families/{mehta.family_id}/audio/member-sabzi.mp3",
            original_filename="sabzi.mp3",
            content_type="audio/mpeg",
            declared_size_bytes=2048,
            verified_size_bytes=2048,
            status=AudioUploadStatus.CONFIRMED,
        )
        db.add_all([confirmed_audio, pending_audio, member_audio])
        db.commit()

    fake_transcriber = FakeTranscriber()
    app = create_app()
    test_settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        aws_region="us-east-1",
        s3_audio_bucket="andaaz-audio-bucket",
        transcribe_enabled=True,
    )

    def override_get_db() -> Generator[Session, None, None]:
        with testing_session_local() as session:
            try:
                yield session
            except Exception:
                session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_audio_transcriber] = lambda: fake_transcriber

    with TestClient(app) as client:
        yield (
            client,
            testing_session_local,
            fake_transcriber,
            {"owner": owner, "member": member, "outsider": outsider},
            {"mehta": mehta},
            {"owner_draft": owner_draft, "member_draft": member_draft},
            {
                "confirmed": confirmed_audio,
                "pending": pending_audio,
                "member_audio": member_audio,
            },
        )


def test_transcribe_endpoints_require_authentication(transcribe_env) -> None:
    client, _, _, _, _, _, audios = transcribe_env
    audio_id = audios["confirmed"].audio_id

    start_resp = client.post(
        f"/api/v1/audio/{audio_id}/transcribe",
        json={"language_code": "hi-IN"},
    )
    poll_resp = client.get(f"/api/v1/audio/{audio_id}/transcription")

    assert start_resp.status_code == 401
    assert poll_resp.status_code == 401


def test_missing_aws_configuration_returns_clear_503_for_transcribe(tmp_path: Path) -> None:
    db_file = tmp_path / "unconfigured_transcribe.db"
    test_engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(test_engine)
    session_local = sessionmaker(bind=test_engine, expire_on_commit=False, class_=Session)

    with session_local() as db:
        user = User(name="Dev Owner", email="dev@example.com")
        db.add(user)
        db.commit()

    app = create_app()
    unconfigured_settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        s3_audio_bucket=None,
        transcribe_enabled=True,
    )

    def override_get_db() -> Generator[Session, None, None]:
        with session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: unconfigured_settings

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/audio/aud-missing/transcribe",
            headers={"X-Dev-User-Id": user.user_id},
            json={"language_code": "hi-IN"},
        )
        assert resp.status_code == 503
        assert "Amazon Transcribe is not configured" in resp.json()["detail"]


def test_unconfirmed_audio_and_unsupported_language_rejected(transcribe_env) -> None:
    client, _, fake_transcriber, users, _, _, audios = transcribe_env
    owner_headers = {"X-Dev-User-Id": users["owner"].user_id}

    unconfirmed_resp = client.post(
        f"/api/v1/audio/{audios['pending'].audio_id}/transcribe",
        headers=owner_headers,
        json={"language_code": "hi-IN"},
    )
    assert unconfirmed_resp.status_code == 409

    bad_lang_resp = client.post(
        f"/api/v1/audio/{audios['confirmed'].audio_id}/transcribe",
        headers=owner_headers,
        json={"language_code": "hinglish"},
    )
    assert bad_lang_resp.status_code == 400
    assert "Unsupported transcription language" in bad_lang_resp.json()["detail"]
    assert len(fake_transcriber.started_calls) == 0


def test_transcribe_job_lifecycle_persistence_and_duplicate_prevention(transcribe_env) -> None:
    client, session_local, fake_transcriber, users, _, recipes, audios = transcribe_env
    owner_headers = {"X-Dev-User-Id": users["owner"].user_id}
    audio_id = audios["confirmed"].audio_id

    # Before starting, GET returns 404
    missing_poll = client.get(f"/api/v1/audio/{audio_id}/transcription", headers=owner_headers)
    assert missing_poll.status_code == 404

    start_resp = client.post(
        f"/api/v1/audio/{audio_id}/transcribe",
        headers=owner_headers,
        json={"language_code": "hi-IN"},
    )
    assert start_resp.status_code == 202
    started = start_resp.json()
    assert started["status"] == "IN_PROGRESS"
    assert started["language_code"] == "hi-IN"
    assert started["transcript_text"] is None
    assert len(fake_transcriber.started_calls) == 1
    aws_job_name = fake_transcriber.started_calls[0]["job_name"]

    # Duplicate active job prevented cleanly
    duplicate_resp = client.post(
        f"/api/v1/audio/{audio_id}/transcribe",
        headers=owner_headers,
        json={"language_code": "hi-IN"},
    )
    assert duplicate_resp.status_code == 409
    assert len(fake_transcriber.started_calls) == 1

    # Queue IN_PROGRESS then COMPLETED snapshots
    exact_transcript = "Thoda sa haldi aur andaaz se namak daalna."
    fake_transcriber.snapshots[aws_job_name] = [
        TranscribeJobSnapshot(
            aws_job_name=aws_job_name,
            status=TranscriptionStatus.IN_PROGRESS,
            language_code="hi-IN",
        ),
        TranscribeJobSnapshot(
            aws_job_name=aws_job_name,
            status=TranscriptionStatus.COMPLETED,
            language_code="hi-IN",
            detected_language="hi-IN",
            transcript_text=exact_transcript,
            transcript_location=f"s3://andaaz-audio-bucket/transcriptions/{aws_job_name}.json",
        ),
    ]

    poll_in_progress = client.get(
        f"/api/v1/audio/{audio_id}/transcription", headers=owner_headers
    )
    assert poll_in_progress.status_code == 200
    assert poll_in_progress.json()["status"] == "IN_PROGRESS"
    assert poll_in_progress.json()["transcript_text"] is None

    poll_completed = client.get(
        f"/api/v1/audio/{audio_id}/transcription", headers=owner_headers
    )
    assert poll_completed.status_code == 200
    completed_body = poll_completed.json()
    assert completed_body["status"] == "COMPLETED"
    assert completed_body["detected_language"] == "hi-IN"
    assert completed_body["transcript_text"] == exact_transcript
    assert completed_body["completed_at"] is not None

    # Verify persistence in DB and recipe draft original_transcript update without touching audio_reference
    with session_local() as db:
        stored_job = db.get(TranscriptionJob, started["job_id"])
        assert stored_job is not None
        assert stored_job.status == TranscriptionStatus.COMPLETED
        assert stored_job.transcript_text == exact_transcript
        assert stored_job.aws_job_name == aws_job_name

        updated_recipe = db.get(Recipe, recipes["owner_draft"].recipe_id)
        assert updated_recipe is not None
        assert updated_recipe.original_transcript == exact_transcript


def test_failed_job_records_error_and_allows_retry(transcribe_env) -> None:
    client, _, fake_transcriber, users, _, _, audios = transcribe_env
    owner_headers = {"X-Dev-User-Id": users["owner"].user_id}
    audio_id = audios["confirmed"].audio_id

    first = client.post(
        f"/api/v1/audio/{audio_id}/transcribe",
        headers=owner_headers,
        json={"language_code": "en-IN"},
    )
    assert first.status_code == 202
    first_job_name = fake_transcriber.started_calls[0]["job_name"]
    fake_transcriber.snapshots[first_job_name] = [
        TranscribeJobSnapshot(
            aws_job_name=first_job_name,
            status=TranscriptionStatus.FAILED,
            language_code="en-IN",
            failure_reason="Audio stream unreadable",
        )
    ]

    failed_poll = client.get(
        f"/api/v1/audio/{audio_id}/transcription", headers=owner_headers
    )
    assert failed_poll.status_code == 200
    assert failed_poll.json()["status"] == "FAILED"
    assert failed_poll.json()["error_message"] == "Audio stream unreadable"
    assert failed_poll.json()["transcript_text"] is None

    # Retry succeeds with a new unique job name
    retry = client.post(
        f"/api/v1/audio/{audio_id}/transcribe",
        headers=owner_headers,
        json={"language_code": "en-IN"},
    )
    assert retry.status_code == 202
    assert len(fake_transcriber.started_calls) == 2
    assert (
        fake_transcriber.started_calls[0]["job_name"]
        != fake_transcriber.started_calls[1]["job_name"]
    )


def test_cross_family_and_draft_authorization_on_transcription(transcribe_env) -> None:
    client, _, fake_transcriber, users, _, _, audios = transcribe_env
    owner_headers = {"X-Dev-User-Id": users["owner"].user_id}
    member_headers = {"X-Dev-User-Id": users["member"].user_id}
    outsider_headers = {"X-Dev-User-Id": users["outsider"].user_id}

    # Member cannot transcribe owner's recipe draft
    forbidden_member = client.post(
        f"/api/v1/audio/{audios['confirmed'].audio_id}/transcribe",
        headers=member_headers,
        json={"language_code": "hi-IN"},
    )
    assert forbidden_member.status_code == 403

    # Outsider gets 404 anti-enumeration
    outsider_start = client.post(
        f"/api/v1/audio/{audios['confirmed'].audio_id}/transcribe",
        headers=outsider_headers,
        json={"language_code": "hi-IN"},
    )
    assert outsider_start.status_code == 404

    # Owner starts transcription on confirmed audio, then member & outsider try to poll unpublished draft
    client.post(
        f"/api/v1/audio/{audios['confirmed'].audio_id}/transcribe",
        headers=owner_headers,
        json={"language_code": "hi-IN"},
    )
    member_poll = client.get(
        f"/api/v1/audio/{audios['confirmed'].audio_id}/transcription",
        headers=member_headers,
    )
    outsider_poll = client.get(
        f"/api/v1/audio/{audios['confirmed'].audio_id}/transcription",
        headers=outsider_headers,
    )
    assert member_poll.status_code == 403
    assert outsider_poll.status_code == 404
    assert len(fake_transcriber.started_calls) == 1


def test_boto3_transcriber_adapter_unit() -> None:
    settings = Settings(
        aws_region="us-east-1",
        s3_audio_bucket="family-audio-bucket",
        transcribe_enabled=True,
    )
    mock_transcribe = MagicMock()
    mock_s3 = MagicMock()

    mock_transcribe.start_transcription_job.return_value = {
        "TranscriptionJob": {
            "TranscriptionJobName": "andaaz-job-1",
            "TranscriptionJobStatus": "IN_PROGRESS",
            "LanguageCode": "hi-IN",
        }
    }
    adapter = Boto3AudioTranscriber(
        settings, transcribe_client=mock_transcribe, s3_client=mock_s3
    )

    started = adapter.start_job(
        job_name="andaaz-job-1",
        media_object_key="families/fam-1/audio/rec.webm",
        media_format="webm",
        language_code="hi-IN",
        output_key="transcriptions/fam-1/aud-1/andaaz-job-1.json",
    )
    assert started.status == TranscriptionStatus.IN_PROGRESS
    assert (
        started.output_location
        == "s3://family-audio-bucket/transcriptions/fam-1/aud-1/andaaz-job-1.json"
    )

    # Completed job reads transcript from S3 and preserves exact text
    transcript_json = {
        "results": {
            "language_code": "hi-IN",
            "transcripts": [{"transcript": "Andaaz se ghee daaliye."}],
        }
    }
    mock_transcribe.get_transcription_job.return_value = {
        "TranscriptionJob": {
            "TranscriptionJobName": "andaaz-job-1",
            "TranscriptionJobStatus": "COMPLETED",
            "LanguageCode": "hi-IN",
            "Transcript": {
                "TranscriptFileUri": "https://s3.us-east-1.amazonaws.com/family-audio-bucket/transcriptions/fam-1/aud-1/andaaz-job-1.json"
            },
        }
    }
    mock_s3.get_object.return_value = {
        "Body": io.BytesIO(json.dumps(transcript_json).encode("utf-8"))
    }
    completed = adapter.get_job_status(job_name="andaaz-job-1")
    assert completed.status == TranscriptionStatus.COMPLETED
    assert completed.transcript_text == "Andaaz se ghee daaliye."
    assert completed.detected_language == "hi-IN"

    # Malformed S3 transcript payload yields FAILED instead of raising or faking text
    mock_s3.get_object.return_value = {"Body": io.BytesIO(b"{not-valid-json")}
    malformed = adapter.get_job_status(job_name="andaaz-job-1")
    assert malformed.status == TranscriptionStatus.FAILED
    assert malformed.transcript_text is None

    # Timeout/BotoCoreError maps to ServiceUnavailableError
    mock_transcribe.get_transcription_job.side_effect = BotoCoreError()
    with pytest.raises(Exception) as exc_info:
        adapter.get_job_status(job_name="andaaz-job-1")
    assert "Timed out or lost connection" in str(exc_info.value)

    # ConflictException from start_transcription_job raises ConflictError
    mock_transcribe.start_transcription_job.side_effect = ClientError(
        {"Error": {"Code": "ConflictException", "Message": "Already exists"}},
        "StartTranscriptionJob",
    )
    with pytest.raises(Exception) as conflict_info:
        adapter.start_job(
            job_name="andaaz-job-1",
            media_object_key="k",
            media_format="mp3",
            language_code="hi-IN",
            output_key="o.json",
        )
    assert "already exists" in str(conflict_info.value)
