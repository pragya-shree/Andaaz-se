from collections.abc import Generator
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from google.genai import errors as genai_errors
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings, validate_production_settings
from app.core.database import create_engine_from_url, get_db, init_db
from app.core.exceptions import (
    GatewayTimeoutError,
    InvalidOperationError,
    QuotaExceededError,
    ServiceUnavailableError,
)
from app.core.rate_limit import clear_rate_limits
from app.main import create_app
from app.models import Family, FamilyMembership, FamilyRole, User
from app.services.gemini_service import GeminiAudioExtractor


def _build_env(
    tmp_path: Path,
    *,
    gemini_enabled: bool = True,
    gemini_api_key: str | None = "test-gemini-key",
    gemini_model_id: str = "gemini-3.8-flash",
    gemini_max_audio_size_bytes: int = 15_728_640,
    rate_limit_gemini_per_minute: int = 6,
) -> tuple[
    TestClient,
    Settings,
    sessionmaker[Session],
    dict[str, User],
    Family,
]:
    clear_rate_limits()
    db_file = tmp_path / "gemini_test.db"
    test_engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(test_engine)
    session_factory = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )

    with session_factory() as db:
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
        db.commit()

        users = {"owner": owner, "member": member, "outsider": outsider}

    settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        database_url=f"sqlite:///{db_file}",
        gemini_enabled=gemini_enabled,
        gemini_api_key=gemini_api_key,
        gemini_model_id=gemini_model_id,
        gemini_max_audio_size_bytes=gemini_max_audio_size_bytes,
        rate_limit_gemini_per_minute=rate_limit_gemini_per_minute,
        rate_limit_backend="memory",
    )
    app = create_app(settings)

    def _override_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(app)
    return client, settings, session_factory, users, mehta


def _fake_genai_client(response_text: str | Exception) -> MagicMock:
    mock_client = MagicMock()
    if isinstance(response_text, Exception):
        mock_client.models.generate_content.side_effect = response_text
    else:
        mock_client.models.generate_content.return_value = SimpleNamespace(text=response_text)
    return mock_client


def test_gemini_disabled_returns_503_and_health_reports_disabled(tmp_path: Path) -> None:
    client, settings, _, users, family = _build_env(
        tmp_path,
        gemini_enabled=False,
        gemini_api_key="test-key",
    )

    health = client.get("/api/v1/health").json()
    assert health["ai_extraction_enabled"] is False
    assert health["ai_provider"] is None

    with pytest.raises(ServiceUnavailableError, match="not turned on"):
        GeminiAudioExtractor(settings)

    response = client.post(
        "/api/v1/audio/extract-direct",
        headers={"X-Dev-User-Id": users["member"].user_id},
        data={"family_id": family.family_id, "language": "Hinglish"},
        files={"audio_file": ("recipe.webm", b"webm-bytes", "audio/webm")},
    )
    assert response.status_code == 503


def test_gemini_missing_api_key_returns_503(tmp_path: Path) -> None:
    client, settings, _, users, family = _build_env(
        tmp_path,
        gemini_enabled=True,
        gemini_api_key="   ",
    )

    health = client.get("/api/v1/health").json()
    assert health["ai_extraction_enabled"] is False

    with pytest.raises(ServiceUnavailableError, match="API key"):
        GeminiAudioExtractor(settings)

    response = client.post(
        "/api/v1/audio/extract-direct",
        headers={"X-Dev-User-Id": users["member"].user_id},
        data={"family_id": family.family_id, "language": "Hindi"},
        files={"audio_file": ("recipe.webm", b"webm-bytes", "audio/webm")},
    )
    assert response.status_code == 503


@pytest.mark.parametrize(
    ("language", "sample_json"),
    [
        (
            "Hinglish",
            {
                "title": "Dadi's Masala Chai",
                "description": None,
                "family_story": "Monsoon shaam ki khaas chai.",
                "category": "Beverages",
                "preparation_time": None,
                "cooking_time": None,
                "servings": None,
                "original_transcript": "Ek cup paani ubaal ke thoda sa adrak aur andaaz se chai patti daalein.",
                "ingredients": [
                    {
                        "name": "Paani",
                        "quantity": "1 cup",
                        "original_phrase": "Ek cup paani",
                        "certainty": "EXPLICIT",
                    },
                    {
                        "name": "Adrak",
                        "quantity": "thoda sa",
                        "original_phrase": "thoda sa adrak",
                        "certainty": "INFERRED",
                    },
                    {
                        "name": "Chai patti",
                        "quantity": None,
                        "original_phrase": "andaaz se chai patti",
                        "certainty": "UNKNOWN",
                    },
                ],
                "instructions": [
                    {"step_number": 1, "instruction": "Boil water with crushed ginger."},
                    {"step_number": 2, "instruction": "Add tea leaves and simmer."},
                ],
                "cooking_tips": ["Crush ginger freshly before boiling."],
            },
        ),
        (
            "Hindi",
            {
                "title": "अदरक वाली दाल",
                "description": None,
                "family_story": None,
                "category": None,
                "preparation_time": None,
                "cooking_time": None,
                "servings": None,
                "original_transcript": "थोड़ा सा नमक और हल्दी डालें।",
                "ingredients": [
                    {
                        "name": "नमक",
                        "quantity": None,
                        "original_phrase": "थोड़ा सा नमक",
                        "certainty": "UNKNOWN",
                    }
                ],
                "instructions": [{"step_number": 1, "instruction": "धीमी आंच पर पकाएं।"}],
                "cooking_tips": [],
            },
        ),
        (
            "English",
            {
                "title": "Quick Lemon Rice",
                "description": None,
                "family_story": None,
                "category": None,
                "preparation_time": None,
                "cooking_time": None,
                "servings": None,
                "original_transcript": "Cook rice and squeeze half a lemon after turning off the stove.",
                "ingredients": [],
                "instructions": [],
                "cooking_tips": [],
            },
        ),
    ],
)
def test_successful_structured_extraction_multilingual_and_missing_quantities(
    tmp_path: Path,
    language: str,
    sample_json: dict,
) -> None:
    client, settings, _, users, family = _build_env(tmp_path)
    health = client.get("/api/v1/health").json()
    assert health["ai_extraction_enabled"] is True
    assert health["ai_provider"] == "gemini"

    from app.modules.audio.router import get_direct_audio_extractor

    fake_client = _fake_genai_client(json.dumps(sample_json))
    extractor = GeminiAudioExtractor(settings, genai_client=fake_client)
    client.app.dependency_overrides[get_direct_audio_extractor] = lambda: extractor

    response = client.post(
        "/api/v1/audio/extract-direct",
        headers={"X-Dev-User-Id": users["member"].user_id},
        data={"family_id": family.family_id, "language": language},
        files={"audio_file": ("voice.webm", b"fake-audio-bytes", "audio/webm;codecs=opus")},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["model_id"] == "gemini-3.8-flash"
    assert payload["language_hint"] == language
    assert payload["requires_human_review"] is True
    assert payload["structured_recipe"]["title"] == sample_json["title"]
    assert payload["original_transcript"] == sample_json["original_transcript"]
    assert len(payload["structured_recipe"]["ingredients"]) == len(sample_json["ingredients"])
    fake_client.models.generate_content.assert_called_once()
    call_kwargs = fake_client.models.generate_content.call_args.kwargs
    gen_config = call_kwargs["config"]
    assert gen_config.response_mime_type == "application/json"
    assert gen_config.response_schema is None
    assert gen_config.response_json_schema is not None
    assert gen_config.response_json_schema["title"] == "GeminiExtractedRecipeModelPayload"


@pytest.mark.parametrize(
    "bad_output",
    [
        "",
        "not valid json at all",
        json.dumps(
            {
                "title": "Dal",
                "ingredients": [
                    {
                        "name": "Turmeric",
                        "quantity": "25 grams",
                        "original_phrase": "thoda sa haldi",
                        "certainty": "INFERRED",
                    }
                ],
                "instructions": [],
                "cooking_tips": [],
            }
        ),
        json.dumps(
            {
                "title": "Dal",
                "ingredients": [],
                "instructions": [{"step_number": 2, "instruction": "Skipped step 1"}],
                "cooking_tips": [],
            }
        ),
    ],
)
def test_invalid_or_malformed_gemini_output_is_rejected(
    tmp_path: Path,
    bad_output: str,
) -> None:
    _, settings, _, _, _ = _build_env(tmp_path)
    extractor = GeminiAudioExtractor(settings, genai_client=_fake_genai_client(bad_output))

    with pytest.raises(InvalidOperationError):
        extractor.extract_from_audio(
            audio_bytes=b"abc",
            mime_type="audio/webm",
            language_hint="Hinglish",
        )


def test_unsupported_mime_empty_audio_and_oversized_audio(tmp_path: Path) -> None:
    client, settings, _, users, family = _build_env(
        tmp_path,
        gemini_max_audio_size_bytes=64,
    )
    from app.modules.audio.router import get_direct_audio_extractor

    extractor = GeminiAudioExtractor(settings, genai_client=_fake_genai_client("{}"))
    client.app.dependency_overrides[get_direct_audio_extractor] = lambda: extractor

    bad_mime = client.post(
        "/api/v1/audio/extract-direct",
        headers={"X-Dev-User-Id": users["member"].user_id},
        data={"family_id": family.family_id, "language": "English"},
        files={"audio_file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_mime.status_code == 400

    empty_audio = client.post(
        "/api/v1/audio/extract-direct",
        headers={"X-Dev-User-Id": users["member"].user_id},
        data={"family_id": family.family_id, "language": "English"},
        files={"audio_file": ("empty.webm", b"", "audio/webm")},
    )
    assert empty_audio.status_code == 400

    oversized = client.post(
        "/api/v1/audio/extract-direct",
        headers={"X-Dev-User-Id": users["member"].user_id},
        data={"family_id": family.family_id, "language": "English"},
        files={"audio_file": ("big.webm", b"x" * 128, "audio/webm")},
    )
    assert oversized.status_code == 413


def test_other_json_routes_keep_1mib_request_size_limit(tmp_path: Path) -> None:
    client, settings, _, users, family = _build_env(
        tmp_path,
        gemini_max_audio_size_bytes=15_728_640,
    )
    huge_json = json.dumps({"family_id": family.family_id, "title": "A" * (1_100_000)})
    response = client.post(
        "/api/v1/recipes",
        headers={
            "X-Dev-User-Id": users["member"].user_id,
            "Content-Type": "application/json",
        },
        content=huge_json,
    )
    assert response.status_code == 413


def test_unauthorized_and_non_member_access_rejected(tmp_path: Path) -> None:
    client, settings, _, users, family = _build_env(tmp_path)
    from app.modules.audio.router import get_direct_audio_extractor

    extractor = GeminiAudioExtractor(settings, genai_client=_fake_genai_client("{}"))
    client.app.dependency_overrides[get_direct_audio_extractor] = lambda: extractor

    unauth = client.post(
        "/api/v1/audio/extract-direct",
        data={"family_id": family.family_id, "language": "Hinglish"},
        files={"audio_file": ("recipe.webm", b"abc", "audio/webm")},
    )
    assert unauth.status_code == 401

    outsider = client.post(
        "/api/v1/audio/extract-direct",
        headers={"X-Dev-User-Id": users["outsider"].user_id},
        data={"family_id": family.family_id, "language": "Hinglish"},
        files={"audio_file": ("recipe.webm", b"abc", "audio/webm")},
    )
    assert outsider.status_code == 403

    missing_family = client.post(
        "/api/v1/audio/extract-direct",
        headers={"X-Dev-User-Id": users["member"].user_id},
        data={"family_id": "fam-does-not-exist", "language": "Hinglish"},
        files={"audio_file": ("recipe.webm", b"abc", "audio/webm")},
    )
    assert missing_family.status_code == 404


def test_gemini_quota_and_rate_limit_errors_mapped_to_429(tmp_path: Path) -> None:
    client, settings, _, users, family = _build_env(
        tmp_path,
        rate_limit_gemini_per_minute=2,
    )
    api_429 = genai_errors.APIError(
        429,
        {"error": {"code": 429, "message": "Quota exceeded", "status": "RESOURCE_EXHAUSTED"}},
    )
    extractor_429 = GeminiAudioExtractor(settings, genai_client=_fake_genai_client(api_429))

    with pytest.raises(QuotaExceededError):
        extractor_429.extract_from_audio(
            audio_bytes=b"abc",
            mime_type="audio/webm",
            language_hint="Hinglish",
        )

    from app.modules.audio.router import get_direct_audio_extractor

    valid_json = json.dumps(
        {
            "title": "Simple Khichdi",
            "ingredients": [],
            "instructions": [],
            "cooking_tips": [],
        }
    )
    ok_extractor = GeminiAudioExtractor(settings, genai_client=_fake_genai_client(valid_json))
    client.app.dependency_overrides[get_direct_audio_extractor] = lambda: ok_extractor

    for _ in range(2):
        ok_resp = client.post(
            "/api/v1/audio/extract-direct",
            headers={"X-Dev-User-Id": users["member"].user_id},
            data={"family_id": family.family_id, "language": "Hinglish"},
            files={"audio_file": ("recipe.webm", b"abc", "audio/webm")},
        )
        assert ok_resp.status_code == 200

    throttled = client.post(
        "/api/v1/audio/extract-direct",
        headers={"X-Dev-User-Id": users["member"].user_id},
        data={"family_id": family.family_id, "language": "Hinglish"},
        files={"audio_file": ("recipe.webm", b"abc", "audio/webm")},
    )
    assert throttled.status_code == 429


def test_manual_recipe_creation_works_when_gemini_disabled(tmp_path: Path) -> None:
    client, _, _, users, family = _build_env(
        tmp_path,
        gemini_enabled=False,
        gemini_api_key=None,
    )
    response = client.post(
        "/api/v1/recipes",
        headers={"X-Dev-User-Id": users["member"].user_id},
        json={
            "family_id": family.family_id,
            "title": "Besan Chilla",
            "original_language": "Hinglish",
            "ingredients": [
                {
                    "name": "Besan",
                    "quantity": "1 cup",
                    "original_phrase": "1 cup besan",
                    "certainty": "EXPLICIT",
                    "display_order": 0,
                }
            ],
            "instructions": [{"step_number": 1, "instruction": "Whisk batter and cook on tawa."}],
        },
    )
    assert response.status_code == 201
    assert response.json()["status"] == "DRAFT"


def test_deprecated_model_and_placeholder_key_rejected(tmp_path: Path) -> None:
    client, settings, _, users, family = _build_env(
        tmp_path,
        gemini_enabled=True,
        gemini_api_key="test-key",
        gemini_model_id="gemini-2.5-flash",
    )
    health = client.get("/api/v1/health").json()
    assert health["ai_extraction_enabled"] is False
    assert health["ai_provider"] is None

    with pytest.raises(ServiceUnavailableError, match="deprecated"):
        GeminiAudioExtractor(settings)

    prod_bad_model = Settings(
        app_env="production",
        enable_dev_auth=False,
        database_url="postgresql+psycopg://user:pass@localhost/db",
        jwt_secret_key="a-very-strong-random-jwt-secret-of-over-32-chars",
        cors_origins=["https://example.pages.dev"],
        gemini_enabled=True,
        gemini_api_key="test-real-looking-key",
        gemini_model_id="gemini-2.5-flash",
    )
    with pytest.raises(RuntimeError, match="deprecated"):
        validate_production_settings(prod_bad_model)

    prod_placeholder_key = Settings(
        app_env="production",
        enable_dev_auth=False,
        database_url="postgresql+psycopg://user:pass@localhost/db",
        jwt_secret_key="a-very-strong-random-jwt-secret-of-over-32-chars",
        cors_origins=["https://example.pages.dev"],
        gemini_enabled=True,
        gemini_api_key="your-gemini-api-key",
        gemini_model_id="gemini-3.8-flash",
    )
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        validate_production_settings(prod_placeholder_key)

    resp = client.post(
        "/api/v1/audio/extract-direct",
        headers={"X-Dev-User-Id": users["member"].user_id},
        data={"family_id": family.family_id, "language": "Hinglish"},
        files={"audio_file": ("recipe.webm", b"abc", "audio/webm")},
    )
    assert resp.status_code == 503


def test_ai_model_check_endpoint_and_unavailable_model_errors(tmp_path: Path) -> None:
    client, settings, _, users, _ = _build_env(tmp_path)
    from app.modules.audio.router import get_direct_audio_extractor

    ok_client = MagicMock()
    ok_client.models.get.return_value = SimpleNamespace(
        name="models/gemini-3.8-flash",
        supported_actions=["generateContent", "countTokens"],
    )
    ok_extractor = GeminiAudioExtractor(settings, genai_client=ok_client)
    client.app.dependency_overrides[get_direct_audio_extractor] = lambda: ok_extractor

    unauth = client.get("/api/v1/audio/ai-model-check")
    assert unauth.status_code == 401

    ok_resp = client.get(
        "/api/v1/audio/ai-model-check",
        headers={"X-Dev-User-Id": users["member"].user_id},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json() == {
        "configured": True,
        "available": True,
        "model_id": "gemini-3.8-flash",
        "supports_generate_content": True,
        "detail": "Model 'gemini-3.8-flash' is reachable and supports generateContent.",
    }
    ok_client.models.get.assert_called_once_with(model="gemini-3.8-flash")

    not_found_client = MagicMock()
    not_found_client.models.get.side_effect = genai_errors.APIError(
        404,
        {"error": {"code": 404, "message": "Model not found", "status": "NOT_FOUND"}},
    )
    nf_extractor = GeminiAudioExtractor(settings, genai_client=not_found_client)
    client.app.dependency_overrides[get_direct_audio_extractor] = lambda: nf_extractor
    nf_resp = client.get(
        "/api/v1/audio/ai-model-check",
        headers={"X-Dev-User-Id": users["member"].user_id},
    )
    assert nf_resp.status_code == 503
    assert "unavailable or not found" in nf_resp.json()["detail"]

    unsupported_action_client = MagicMock()
    unsupported_action_client.models.get.return_value = SimpleNamespace(
        name="models/gemini-3.8-flash",
        supported_actions=["embedContent"],
    )
    ua_extractor = GeminiAudioExtractor(settings, genai_client=unsupported_action_client)
    client.app.dependency_overrides[get_direct_audio_extractor] = lambda: ua_extractor
    ua_resp = client.get(
        "/api/v1/audio/ai-model-check",
        headers={"X-Dev-User-Id": users["member"].user_id},
    )
    assert ua_resp.status_code == 503
    assert "does not support generateContent" in ua_resp.json()["detail"]


def test_gemini_400_logging_includes_sanitized_status_without_leaking_keys(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, settings, _, _, _ = _build_env(tmp_path)
    api_400 = genai_errors.APIError(
        400,
        {
            "error": {
                "code": 400,
                "status": "INVALID_ARGUMENT",
                "message": "Invalid schema for key=AIzaFakeSecretKey1234567890",
            }
        },
    )
    extractor = GeminiAudioExtractor(settings, genai_client=_fake_genai_client(api_400))

    with caplog.at_level("WARNING", logger="app.services.gemini_service"):
        with pytest.raises(InvalidOperationError):
            extractor.extract_from_audio(
                audio_bytes=b"abc",
                mime_type="audio/webm",
                language_hint="Hinglish",
            )

    assert "INVALID_ARGUMENT" in caplog.text
    assert "[REDACTED]" in caplog.text
    assert "AIzaFakeSecretKey1234567890" not in caplog.text
    assert "test-gemini-key" not in caplog.text


def test_gemini_timeout_configuration_bounds() -> None:
    defaults = Settings()
    assert defaults.gemini_timeout_seconds == 90.0
    assert defaults.gemini_retry_backoff_seconds == 1.5

    with pytest.raises(Exception):
        Settings(gemini_timeout_seconds=1.0)
    with pytest.raises(Exception):
        Settings(gemini_timeout_seconds=600.0)


def test_transient_504_retries_once_and_logs_sanitized_telemetry(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, settings, _, _, _ = _build_env(tmp_path)
    fast_settings = settings.model_copy(update={"gemini_retry_backoff_seconds": 0.0})

    err_504 = genai_errors.APIError(
        504,
        {
            "error": {
                "code": 504,
                "status": "DEADLINE_EXCEEDED",
                "message": "Deadline expired before operation could complete.",
            }
        },
    )
    valid_json = json.dumps(
        {
            "title": "Dadi's Khichdi",
            "original_transcript": "Moong dal aur chawal paka lo.",
            "ingredients": [],
            "instructions": [{"step_number": 1, "instruction": "Cook dal and rice together."}],
            "cooking_tips": [],
        }
    )
    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = [
        err_504,
        SimpleNamespace(text=valid_json),
    ]

    extractor = GeminiAudioExtractor(fast_settings, genai_client=fake_client)
    with caplog.at_level("INFO", logger="app.services.gemini_service"):
        result = extractor.extract_from_audio(
            audio_bytes=b"12345678",
            mime_type="audio/webm",
            language_hint="Hinglish",
        )

    assert fake_client.models.generate_content.call_count == 2
    assert result.payload.title == "Dadi's Khichdi"
    assert "DEADLINE_EXCEEDED" in caplog.text
    assert "audio_size_bytes=8" in caplog.text
    assert "mime_type=audio/webm" in caplog.text
    assert "model=gemini-3.8-flash" in caplog.text
    assert "duration_seconds=" in caplog.text
    assert "Moong dal aur chawal" not in caplog.text
    assert "test-gemini-key" not in caplog.text


def test_persistent_504_stops_after_one_retry_and_returns_http_504(tmp_path: Path) -> None:
    client, settings, _, users, family = _build_env(tmp_path)
    fast_settings = settings.model_copy(update={"gemini_retry_backoff_seconds": 0.0})
    from app.modules.audio.router import get_direct_audio_extractor

    err_504 = genai_errors.APIError(
        504,
        {
            "error": {
                "code": 504,
                "status": "DEADLINE_EXCEEDED",
                "message": "Deadline expired before operation could complete.",
            }
        },
    )
    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = [err_504, err_504, err_504]

    extractor = GeminiAudioExtractor(fast_settings, genai_client=fake_client)
    client.app.dependency_overrides[get_direct_audio_extractor] = lambda: extractor

    resp = client.post(
        "/api/v1/audio/extract-direct",
        headers={"X-Dev-User-Id": users["member"].user_id},
        data={"family_id": family.family_id, "language": "Hinglish"},
        files={"audio_file": ("recipe.webm", b"webm-bytes", "audio/webm")},
    )
    assert resp.status_code == 504
    assert "took too long" in resp.json()["detail"]
    assert fake_client.models.generate_content.call_count == 2


@pytest.mark.parametrize("non_retryable_code", [400, 401, 403, 404, 429, 503])
def test_non_retryable_gemini_errors_never_retry(
    tmp_path: Path,
    non_retryable_code: int,
) -> None:
    _, settings, _, _, _ = _build_env(tmp_path)
    fast_settings = settings.model_copy(update={"gemini_retry_backoff_seconds": 0.0})

    err = genai_errors.APIError(
        non_retryable_code,
        {"error": {"code": non_retryable_code, "message": "Failure", "status": "ERR"}},
    )
    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = [err, SimpleNamespace(text="{}")]
    extractor = GeminiAudioExtractor(fast_settings, genai_client=fake_client)

    with pytest.raises((InvalidOperationError, QuotaExceededError, ServiceUnavailableError, GatewayTimeoutError)):
        extractor.extract_from_audio(
            audio_bytes=b"abc",
            mime_type="audio/webm",
            language_hint="Hinglish",
        )

    assert fake_client.models.generate_content.call_count == 1
