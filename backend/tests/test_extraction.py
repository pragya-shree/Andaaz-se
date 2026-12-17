from collections.abc import Generator
import json
from pathlib import Path
from unittest.mock import MagicMock

from botocore.exceptions import BotoCoreError, ClientError
from fastapi.testclient import TestClient
import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import create_engine_from_url, get_db, init_db
from app.core.exceptions import InvalidOperationError, ServiceUnavailableError
from app.main import create_app
from app.models import (
    AudioRecording,
    AudioUploadStatus,
    ExtractionStatus,
    Family,
    FamilyMembership,
    FamilyRole,
    IngredientCertainty,
    Recipe,
    RecipeExtractionJob,
    RecipeStatus,
    TranscriptionJob,
    TranscriptionStatus,
    User,
)
from app.modules.audio.router import get_recipe_extractor
from app.schemas.ai import ExtractedRecipePayload
from app.services.bedrock_service import (
    BedrockExtractionResult,
    Boto3BedrockRecipeExtractor,
)


class FakeRecipeExtractor:
    """In-memory test double for RecipeExtractor."""

    def __init__(self) -> None:
        self.calls: list[dict[str, str | None]] = []
        self.outcomes: list[BedrockExtractionResult | Exception] = []

    def extract_recipe(
        self,
        *,
        transcript_text: str,
        language_code: str,
        title_hint: str | None = None,
    ) -> BedrockExtractionResult:
        self.calls.append(
            {
                "transcript_text": transcript_text,
                "language_code": language_code,
                "title_hint": title_hint,
            }
        )
        if not self.outcomes:
            raise AssertionError("No fake Bedrock outcome queued")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture()
def extraction_env(
    tmp_path: Path,
) -> Generator[
    tuple[
        TestClient,
        sessionmaker[Session],
        FakeRecipeExtractor,
        dict[str, User],
        dict[str, Family],
        dict[str, Recipe],
        dict[str, AudioRecording],
        dict[str, TranscriptionJob],
    ],
    None,
    None,
]:
    db_file = tmp_path / "extraction_test.db"
    test_engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(test_engine)
    testing_session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    transcript_text = (
        "Dadi kehti hain kali dal mein thoda sa haldi, ek katori urad dal, "
        "aur andaaz se namak daalke dheemi aanch par pakao."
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
            title="Untitled Spoken Recipe",
            original_language="Hindi",
            original_transcript=transcript_text,
            status=RecipeStatus.DRAFT,
        )
        published_recipe = Recipe(
            family_id=mehta.family_id,
            contributor_id=owner.user_id,
            title="Published Dal",
            original_language="Hindi",
            original_transcript=transcript_text,
            status=RecipeStatus.PUBLISHED,
        )
        db.add_all([owner_draft, published_recipe])
        db.flush()

        ready_audio = AudioRecording(
            family_id=mehta.family_id,
            uploader_id=owner.user_id,
            recipe_id=owner_draft.recipe_id,
            object_key=f"families/{mehta.family_id}/audio/ready-dal.webm",
            original_filename="kali_dal.webm",
            content_type="audio/webm",
            declared_size_bytes=4096,
            verified_size_bytes=4096,
            status=AudioUploadStatus.CONFIRMED,
        )
        pending_transcript_audio = AudioRecording(
            family_id=mehta.family_id,
            uploader_id=owner.user_id,
            recipe_id=owner_draft.recipe_id,
            object_key=f"families/{mehta.family_id}/audio/pending-transcribe.webm",
            original_filename="pending_transcribe.webm",
            content_type="audio/webm",
            declared_size_bytes=2048,
            verified_size_bytes=2048,
            status=AudioUploadStatus.CONFIRMED,
        )
        published_audio = AudioRecording(
            family_id=mehta.family_id,
            uploader_id=owner.user_id,
            recipe_id=published_recipe.recipe_id,
            object_key=f"families/{mehta.family_id}/audio/pub-dal.webm",
            original_filename="pub_dal.webm",
            content_type="audio/webm",
            declared_size_bytes=2048,
            verified_size_bytes=2048,
            status=AudioUploadStatus.CONFIRMED,
        )
        db.add_all([ready_audio, pending_transcript_audio, published_audio])
        db.flush()
        owner_draft.audio_reference = f"audio://{ready_audio.audio_id}"

        completed_job = TranscriptionJob(
            audio_id=ready_audio.audio_id,
            family_id=mehta.family_id,
            recipe_id=owner_draft.recipe_id,
            requested_by=owner.user_id,
            aws_job_name="andaaz-ready-job-1",
            language_code="hi-IN",
            detected_language="hi-IN",
            status=TranscriptionStatus.COMPLETED,
            transcript_text=transcript_text,
        )
        in_progress_job = TranscriptionJob(
            audio_id=pending_transcript_audio.audio_id,
            family_id=mehta.family_id,
            recipe_id=owner_draft.recipe_id,
            requested_by=owner.user_id,
            aws_job_name="andaaz-pending-job-1",
            language_code="hi-IN",
            status=TranscriptionStatus.IN_PROGRESS,
        )
        published_job = TranscriptionJob(
            audio_id=published_audio.audio_id,
            family_id=mehta.family_id,
            recipe_id=published_recipe.recipe_id,
            requested_by=owner.user_id,
            aws_job_name="andaaz-pub-job-1",
            language_code="hi-IN",
            detected_language="hi-IN",
            status=TranscriptionStatus.COMPLETED,
            transcript_text=transcript_text,
        )
        db.add_all([completed_job, in_progress_job, published_job])
        db.commit()

    fake_extractor = FakeRecipeExtractor()
    app = create_app()
    test_settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        aws_region="us-east-1",
        bedrock_enabled=True,
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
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
    app.dependency_overrides[get_recipe_extractor] = lambda: fake_extractor

    with TestClient(app) as client:
        yield (
            client,
            testing_session_local,
            fake_extractor,
            {"owner": owner, "member": member, "outsider": outsider},
            {"mehta": mehta},
            {"owner_draft": owner_draft, "published": published_recipe},
            {
                "ready": ready_audio,
                "pending_transcript": pending_transcript_audio,
                "published": published_audio,
            },
            {
                "completed": completed_job,
                "in_progress": in_progress_job,
            },
        )


def test_extraction_endpoints_require_authentication(extraction_env) -> None:
    client, _, _, _, _, _, audios, _ = extraction_env
    audio_id = audios["ready"].audio_id

    post_resp = client.post(f"/api/v1/audio/{audio_id}/extract-recipe")
    get_resp = client.get(f"/api/v1/audio/{audio_id}/extraction")

    assert post_resp.status_code == 401
    assert get_resp.status_code == 401


def test_missing_bedrock_configuration_returns_clear_503(tmp_path: Path) -> None:
    db_file = tmp_path / "unconfigured_bedrock.db"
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
        bedrock_enabled=True,
        bedrock_model_id=None,
    )

    def override_get_db() -> Generator[Session, None, None]:
        with session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: unconfigured_settings

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/audio/aud-123/extract-recipe",
            headers={"X-Dev-User-Id": user.user_id},
        )
        assert resp.status_code == 503
        assert "Amazon Bedrock recipe extraction is not configured" in resp.json()["detail"]


def test_completed_transcription_required_and_published_recipe_protected(
    extraction_env,
) -> None:
    client, _, fake_extractor, users, _, _, audios, _ = extraction_env
    owner_headers = {"X-Dev-User-Id": users["owner"].user_id}

    incomplete_resp = client.post(
        f"/api/v1/audio/{audios['pending_transcript'].audio_id}/extract-recipe",
        headers=owner_headers,
    )
    assert incomplete_resp.status_code == 409
    assert "completed transcription" in incomplete_resp.json()["detail"].lower()

    published_resp = client.post(
        f"/api/v1/audio/{audios['published'].audio_id}/extract-recipe",
        headers=owner_headers,
    )
    assert published_resp.status_code == 409
    assert len(fake_extractor.calls) == 0


def test_successful_extraction_preserves_vague_phrases_certainty_and_draft_status(
    extraction_env,
) -> None:
    client, session_local, fake_extractor, users, _, recipes, audios, _ = extraction_env
    owner_headers = {"X-Dev-User-Id": users["owner"].user_id}
    audio_id = audios["ready"].audio_id

    payload = ExtractedRecipePayload.model_validate(
        {
            "title": "Dadi's Kali Dal",
            "description": "Slow-simmered urad dal preserved from Dadi's kitchen.",
            "family_story": None,
            "category": "Curries & Dal",
            "preparation_time": None,
            "cooking_time": None,
            "servings": None,
            "ingredients": [
                {
                    "name": "Black Urad Dal",
                    "quantity": "1 katori",
                    "original_phrase": "ek katori urad dal",
                    "certainty": "EXPLICIT",
                },
                {
                    "name": "Turmeric (Haldi)",
                    "quantity": "thoda sa",
                    "original_phrase": "thoda sa haldi",
                    "certainty": "INFERRED",
                },
                {
                    "name": "Salt",
                    "quantity": None,
                    "original_phrase": "andaaz se namak",
                    "certainty": "UNKNOWN",
                },
            ],
            "instructions": [
                {
                    "step_number": 1,
                    "instruction": "Simmer the dal slowly with turmeric and salt as needed.",
                }
            ],
            "cooking_tips": ["Cook on low flame (dheemi aanch) for traditional texture."],
        }
    )
    fake_extractor.outcomes.append(
        BedrockExtractionResult(
            model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
            payload=payload,
        )
    )

    resp = client.post(
        f"/api/v1/audio/{audio_id}/extract-recipe",
        headers=owner_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "COMPLETED"
    assert body["requires_human_review"] is True
    assert body["recipe_id"] == recipes["owner_draft"].recipe_id
    assert body["structured_recipe"]["title"] == "Dadi's Kali Dal"
    assert body["structured_recipe"]["servings"] is None
    assert body["structured_recipe"]["ingredients"][1]["quantity"] == "thoda sa"
    assert body["structured_recipe"]["ingredients"][1]["certainty"] == "INFERRED"
    assert body["structured_recipe"]["ingredients"][2]["certainty"] == "UNKNOWN"
    assert body["structured_recipe"]["ingredients"][2]["quantity"] is None

    # Verify DB state: remains DRAFT, contributor/family/transcript/audio_reference preserved
    with session_local() as db:
        draft = db.get(Recipe, recipes["owner_draft"].recipe_id)
        assert draft is not None
        assert draft.status == RecipeStatus.DRAFT
        assert draft.contributor_id == users["owner"].user_id
        assert draft.audio_reference == f"audio://{audio_id}"
        assert "andaaz se namak" in (draft.original_transcript or "")
        assert [ing.certainty for ing in draft.ingredients] == [
            IngredientCertainty.EXPLICIT,
            IngredientCertainty.INFERRED,
            IngredientCertainty.UNKNOWN,
        ]
        assert draft.ingredients[1].original_phrase == "thoda sa haldi"
        assert draft.ingredients[2].original_phrase == "andaaz se namak"

    # GET /extraction returns persisted structured draft metadata
    get_resp = client.get(f"/api/v1/audio/{audio_id}/extraction", headers=owner_headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["extraction_id"] == body["extraction_id"]
    assert len(get_resp.json()["structured_recipe"]["cooking_tips"]) == 1


def test_duplicate_active_extraction_rejected_and_failed_job_allows_retry(
    extraction_env,
) -> None:
    client, session_local, fake_extractor, users, families, recipes, audios, jobs = extraction_env
    owner_headers = {"X-Dev-User-Id": users["owner"].user_id}
    audio_id = audios["ready"].audio_id

    # Seed an IN_PROGRESS job -> duplicate POST is rejected with 409
    with session_local() as db:
        active_job = RecipeExtractionJob(
            audio_id=audio_id,
            transcription_job_id=jobs["completed"].job_id,
            family_id=families["mehta"].family_id,
            recipe_id=recipes["owner_draft"].recipe_id,
            requested_by=users["owner"].user_id,
            model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
            status=ExtractionStatus.IN_PROGRESS,
        )
        db.add(active_job)
        db.commit()

    duplicate_resp = client.post(
        f"/api/v1/audio/{audio_id}/extract-recipe",
        headers=owner_headers,
    )
    assert duplicate_resp.status_code == 409
    assert len(fake_extractor.calls) == 0

    # Mark that job FAILED so retry is permitted; fail once from Bedrock, then succeed on retry
    with session_local() as db:
        stored = db.get(RecipeExtractionJob, active_job.extraction_id)
        assert stored is not None
        stored.status = ExtractionStatus.FAILED
        db.commit()

    fake_extractor.outcomes.append(
        ServiceUnavailableError("Amazon Bedrock extraction unavailable (ThrottlingException).")
    )
    failed_resp = client.post(
        f"/api/v1/audio/{audio_id}/extract-recipe",
        headers=owner_headers,
    )
    assert failed_resp.status_code == 503

    failed_get = client.get(f"/api/v1/audio/{audio_id}/extraction", headers=owner_headers)
    assert failed_get.status_code == 200
    assert failed_get.json()["status"] == "FAILED"
    assert "ThrottlingException" in (failed_get.json()["error_message"] or "")

    # Retry now succeeds cleanly
    fake_extractor.outcomes.append(
        BedrockExtractionResult(
            model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
            payload=ExtractedRecipePayload.model_validate(
                {
                    "title": "Recovered Kali Dal",
                    "ingredients": [],
                    "instructions": [{"step_number": 1, "instruction": "Simmer slowly."}],
                }
            ),
        )
    )
    retry_resp = client.post(
        f"/api/v1/audio/{audio_id}/extract-recipe",
        headers=owner_headers,
    )
    assert retry_resp.status_code == 200
    assert retry_resp.json()["status"] == "COMPLETED"
    assert retry_resp.json()["structured_recipe"]["title"] == "Recovered Kali Dal"


def test_cross_family_and_draft_permissions_on_extraction(extraction_env) -> None:
    client, _, fake_extractor, users, _, _, audios, _ = extraction_env
    member_headers = {"X-Dev-User-Id": users["member"].user_id}
    outsider_headers = {"X-Dev-User-Id": users["outsider"].user_id}
    audio_id = audios["ready"].audio_id

    member_post = client.post(
        f"/api/v1/audio/{audio_id}/extract-recipe", headers=member_headers
    )
    outsider_post = client.post(
        f"/api/v1/audio/{audio_id}/extract-recipe", headers=outsider_headers
    )

    assert member_post.status_code == 403
    assert outsider_post.status_code == 404
    assert len(fake_extractor.calls) == 0


def test_strict_schema_rejects_invented_quantities_and_forbidden_fields() -> None:
    # Converting vague "thoda sa" into "50 g" must be rejected
    with pytest.raises(ValidationError) as vague_exc:
        ExtractedRecipePayload.model_validate(
            {
                "title": "Halwa",
                "ingredients": [
                    {
                        "name": "Ghee",
                        "quantity": "50 g",
                        "original_phrase": "thoda sa ghee",
                        "certainty": "EXPLICIT",
                    }
                ],
                "instructions": [],
            }
        )
    assert "fabricated numeric measurement" in str(vague_exc.value).lower()

    # Forbidden governance fields (status, family_id) must be rejected
    with pytest.raises(ValidationError):
        ExtractedRecipePayload.model_validate(
            {
                "title": "Halwa",
                "status": "PUBLISHED",
                "family_id": "fam-hijack",
                "ingredients": [],
                "instructions": [],
            }
        )


def test_boto3_bedrock_extractor_unit() -> None:
    settings = Settings(
        aws_region="us-east-1",
        bedrock_enabled=True,
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
    )
    mock_client = MagicMock()
    extractor = Boto3BedrockRecipeExtractor(settings, bedrock_client=mock_client)

    valid_json = {
        "title": "Dadi's Besan Ladoo",
        "description": "Roasted gram flour sweets.",
        "family_story": None,
        "category": "Sweets & Desserts",
        "preparation_time": None,
        "cooking_time": "25 mins",
        "servings": None,
        "ingredients": [
            {
                "name": "Besan",
                "quantity": "andaaz se",
                "original_phrase": "andaaz se besan",
                "certainty": "EXPLICIT",
            }
        ],
        "instructions": [{"step_number": 1, "instruction": "Roast besan on low flame."}],
        "cooking_tips": [],
    }
    mock_client.converse.return_value = {
        "output": {
            "message": {
                "content": [{"text": f"```json\n{json.dumps(valid_json)}\n```"}]
            }
        }
    }

    res = extractor.extract_recipe(
        transcript_text="Andaaz se besan 25 minute bhuno.",
        language_code="hi-IN",
    )
    assert res.payload.title == "Dadi's Besan Ladoo"
    assert res.payload.ingredients[0].quantity == "andaaz se"

    # Malformed non-JSON model output fails explicitly
    mock_client.converse.return_value = {
        "output": {"message": {"content": [{"text": "Sorry, here is some plain prose"}]}}
    }
    with pytest.raises(InvalidOperationError):
        extractor.extract_recipe(transcript_text="abc", language_code="hi-IN")

    # Bedrock fabricated numeric quantity fails schema validation
    fabricated_json = {
        "title": "Bad Ladoo",
        "ingredients": [
            {
                "name": "Sugar",
                "quantity": "150 g",
                "original_phrase": "ek mutthi cheeni",
                "certainty": "INFERRED",
            }
        ],
        "instructions": [],
    }
    mock_client.converse.return_value = {
        "output": {"message": {"content": [{"text": json.dumps(fabricated_json)}]}}
    }
    with pytest.raises(InvalidOperationError):
        extractor.extract_recipe(transcript_text="ek mutthi cheeni", language_code="hi-IN")

    # ThrottlingException maps cleanly to ServiceUnavailableError
    mock_client.converse.side_effect = ClientError(
        {"Error": {"Code": "ThrottlingException", "Message": "Rate exceeded"}},
        "Converse",
    )
    with pytest.raises(ServiceUnavailableError):
        extractor.extract_recipe(transcript_text="abc", language_code="hi-IN")

    # BotoCoreError timeout maps cleanly to ServiceUnavailableError
    mock_client.converse.side_effect = BotoCoreError()
    with pytest.raises(ServiceUnavailableError):
        extractor.extract_recipe(transcript_text="abc", language_code="hi-IN")
