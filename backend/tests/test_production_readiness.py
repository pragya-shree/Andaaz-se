from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings, validate_production_settings
from app.core.database import create_engine_from_url, get_db, init_db, utc_now
from app.main import create_app
from app.models import (
    AudioRecording,
    AudioUploadStatus,
    Family,
    FamilyMembership,
    FamilyRole,
    Invitation,
    Recipe,
    RecipeStatus,
    User,
)
from app.modules.audio.router import get_s3_audio_storage
from app.modules.recipes.router import get_optional_s3_storage
from app.services.bedrock_service import BedrockExtractionResult
from app.schemas.ai import ExtractedRecipePayload
from app.modules.audio.router import get_recipe_extractor
from app.services.s3_storage import S3ObjectMetadata
from tests.test_audio import FakeS3Storage
from tests.test_extraction import FakeRecipeExtractor


def test_alembic_upgrade_and_downgrade_migrations(tmp_path: Path) -> None:
    db_file = tmp_path / "alembic_check.db"
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")

    command.upgrade(alembic_cfg, "head")

    engine = create_engine_from_url(f"sqlite:///{db_file}")
    tables = set(inspect(engine).get_table_names())
    assert {
        "users",
        "families",
        "family_memberships",
        "invitations",
        "recipes",
        "ingredients",
        "recipe_instructions",
        "audio_recordings",
        "transcription_jobs",
        "recipe_extraction_jobs",
        "rate_limit_buckets",
        "alembic_version",
    }.issubset(tables)
    engine.dispose()

    command.downgrade(alembic_cfg, "base")
    engine_after_down = create_engine_from_url(f"sqlite:///{db_file}")
    tables_after_down = set(inspect(engine_after_down).get_table_names())
    assert "users" not in tables_after_down
    assert "rate_limit_buckets" not in tables_after_down
    engine_after_down.dispose()

    command.upgrade(alembic_cfg, "head")


@pytest.mark.skipif(
    not os.getenv("TEST_POSTGRES_DATABASE_URL"),
    reason="TEST_POSTGRES_DATABASE_URL is not configured in this environment.",
)
def test_postgresql_migrations_and_roundtrip() -> None:
    pg_url = os.environ["TEST_POSTGRES_DATABASE_URL"]
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", pg_url)

    command.upgrade(alembic_cfg, "head")
    engine = create_engine_from_url(pg_url)
    assert "users" in set(inspect(engine).get_table_names())
    engine.dispose()


def test_production_config_validation_and_hardened_startup() -> None:
    # Missing production safeguards must fail fast on startup
    with pytest.raises(RuntimeError):
        validate_production_settings(
            Settings(
                app_env="production",
                debug=True,
                enable_dev_auth=False,
                database_url="postgresql+psycopg://user:pass@localhost/db",
                cognito_user_pool_id="us-east-1_Pool",
                cognito_app_client_id="client123",
                cors_origins=["https://app.andaazse.com"],
            )
        )

    with pytest.raises(RuntimeError):
        validate_production_settings(
            Settings(
                app_env="production",
                debug=False,
                enable_dev_auth=False,
                database_url="sqlite:///./prod.db",
                cognito_user_pool_id="us-east-1_Pool",
                cognito_app_client_id="client123",
                cors_origins=["https://app.andaazse.com"],
            )
        )

    with pytest.raises(RuntimeError):
        validate_production_settings(
            Settings(
                app_env="production",
                debug=False,
                enable_dev_auth=False,
                database_url="postgresql+psycopg://user:pass@localhost/db",
                cognito_user_pool_id="us-east-1_Pool",
                cognito_app_client_id="client123",
                cors_origins=["*"],
            )
        )

    # AI services stay disabled by default
    defaults = Settings()
    assert defaults.debug is False
    assert defaults.transcribe_enabled is False
    assert defaults.bedrock_enabled is False

    # Valid production configuration disables /docs, adds security headers, and enforces body limits
    prod_settings = Settings(
        app_env="production",
        debug=False,
        enable_dev_auth=False,
        database_url="postgresql+psycopg://user:pass@localhost/andaaz_se",
        cognito_user_pool_id="us-east-1_Pool",
        cognito_app_client_id="client123",
        cors_origins=["https://app.andaazse.com"],
        max_request_body_bytes=256,
    )
    prod_app = create_app(prod_settings)
    with TestClient(prod_app) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404

        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.headers["X-Content-Type-Options"] == "nosniff"
        assert health.headers["X-Frame-Options"] == "DENY"
        assert "Strict-Transport-Security" in health.headers

        oversized = client.post(
            "/api/v1/auth/dev-bootstrap",
            content="x" * 512,
            headers={"Content-Type": "application/json"},
        )
        assert oversized.status_code == 413

    # Staged deployment (APP_ENV=staging) permits AWS integrations disabled initially
    # while still enforcing PostgreSQL, explicit CORS, DEBUG=false, and ENABLE_DEV_AUTH=false.
    staging_settings = Settings(
        app_env="staging",
        debug=False,
        enable_dev_auth=False,
        database_url="postgresql://neondb_owner:secret@ep-demo-pooler.us-east-1.aws.neon.tech/neondb?sslmode=require",
        cors_origins=["https://andaaz-se.pages.dev"],
        transcribe_enabled=False,
        bedrock_enabled=False,
    )
    staging_app = create_app(staging_settings)
    staging_app.dependency_overrides[get_settings] = lambda: staging_settings
    with TestClient(staging_app) as staging_client:
        assert staging_client.get("/docs").status_code == 404
        assert staging_client.post("/api/v1/auth/dev-bootstrap").status_code == 403
        st_health = staging_client.get("/api/v1/health")
        assert st_health.status_code == 200
        assert st_health.json()["environment"] == "staging"
        assert st_health.json()["aws_mode"] == "local-foundation"

    # Reject SQLite in staging
    with pytest.raises(RuntimeError):
        validate_production_settings(
            Settings(
                app_env="staging",
                debug=False,
                enable_dev_auth=False,
                database_url="sqlite:///./staging.db",
                cors_origins=["https://andaaz-se.pages.dev"],
            )
        )


def test_readiness_endpoint_reports_database_state() -> None:
    app = create_app()
    with TestClient(app) as client:
        ready = client.get("/api/v1/health/ready")
        assert ready.status_code == 200
        assert ready.json() == {"status": "ready", "database": "connected"}


def test_recipe_patch_forbids_overwriting_audio_reference_or_transcript(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "immutable_fields.db"
    engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(engine)
    session_local = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)

    with session_local() as db:
        owner = User(name="Owner", email="owner@example.com")
        db.add(owner)
        db.flush()
        fam = Family(family_name="Kitchen", owner_id=owner.user_id)
        db.add(fam)
        db.flush()
        db.add(
            FamilyMembership(
                family_id=fam.family_id, user_id=owner.user_id, role=FamilyRole.OWNER
            )
        )
        recipe = Recipe(
            family_id=fam.family_id,
            contributor_id=owner.user_id,
            title="Dal",
            original_transcript="Asli transcript",
            audio_reference="audio://aud-immutable",
            status=RecipeStatus.DRAFT,
        )
        db.add(recipe)
        db.commit()

    app = create_app()
    app.dependency_overrides[get_db] = lambda: session_local()
    with TestClient(app) as client:
        headers = {"X-Dev-User-Id": owner.user_id}
        for payload in (
            {"audio_reference": "https://evil.example/audio.mp3"},
            {"original_transcript": "Fabricated transcript"},
        ):
            res = client.patch(
                f"/api/v1/recipes/{recipe.recipe_id}",
                json=payload,
                headers=headers,
            )
            assert res.status_code == 422


def test_audio_deletion_s3_cleanup_and_orphan_prevention(tmp_path: Path) -> None:
    db_file = tmp_path / "s3_cleanup.db"
    engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(engine)
    session_local = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)

    with session_local() as db:
        owner = User(name="Owner", email="owner@example.com")
        db.add(owner)
        db.flush()
        fam = Family(family_name="Kitchen", owner_id=owner.user_id)
        db.add(fam)
        db.flush()
        db.add(
            FamilyMembership(
                family_id=fam.family_id, user_id=owner.user_id, role=FamilyRole.OWNER
            )
        )
        draft_recipe = Recipe(
            family_id=fam.family_id,
            contributor_id=owner.user_id,
            title="Draft With Audio",
            status=RecipeStatus.DRAFT,
        )
        shared_recipe = Recipe(
            family_id=fam.family_id,
            contributor_id=owner.user_id,
            title="Second Recipe Referencing Same Audio",
            status=RecipeStatus.PUBLISHED,
        )
        db.add_all([draft_recipe, shared_recipe])
        db.flush()

        rec_deletable = AudioRecording(
            family_id=fam.family_id,
            uploader_id=owner.user_id,
            recipe_id=draft_recipe.recipe_id,
            object_key=f"families/{fam.family_id}/audio/deletable.mp3",
            original_filename="deletable.mp3",
            content_type="audio/mpeg",
            declared_size_bytes=1024,
            verified_size_bytes=1024,
            status=AudioUploadStatus.CONFIRMED,
        )
        rec_shared = AudioRecording(
            family_id=fam.family_id,
            uploader_id=owner.user_id,
            recipe_id=draft_recipe.recipe_id,
            object_key=f"families/{fam.family_id}/audio/shared.mp3",
            original_filename="shared.mp3",
            content_type="audio/mpeg",
            declared_size_bytes=1024,
            verified_size_bytes=1024,
            status=AudioUploadStatus.CONFIRMED,
        )
        rec_expired_pending = AudioRecording(
            family_id=fam.family_id,
            uploader_id=owner.user_id,
            object_key=f"families/{fam.family_id}/audio/abandoned.mp3",
            original_filename="abandoned.mp3",
            content_type="audio/mpeg",
            declared_size_bytes=1024,
            status=AudioUploadStatus.PENDING,
            created_at=utc_now() - timedelta(hours=48),
        )
        db.add_all([rec_deletable, rec_shared, rec_expired_pending])
        db.flush()
        shared_recipe.audio_reference = f"audio://{rec_shared.audio_id}"
        db.commit()

    fake_storage = FakeS3Storage()
    fake_storage.objects[rec_deletable.object_key] = S3ObjectMetadata(1024, "audio/mpeg")
    fake_storage.objects[rec_shared.object_key] = S3ObjectMetadata(1024, "audio/mpeg")
    fake_storage.objects[rec_expired_pending.object_key] = S3ObjectMetadata(1024, "audio/mpeg")

    app = create_app()
    test_settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        s3_audio_bucket="test-bucket",
    )

    def override_get_db() -> Generator[Session, None, None]:
        with session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_s3_audio_storage] = lambda: fake_storage
    app.dependency_overrides[get_optional_s3_storage] = lambda: fake_storage

    with TestClient(app) as client:
        headers = {"X-Dev-User-Id": owner.user_id}

        # Shared audio referenced by another recipe must NOT be deleted
        refused = client.delete(f"/api/v1/audio/{rec_shared.audio_id}", headers=headers)
        assert refused.status_code == 409
        assert rec_shared.object_key in fake_storage.objects

        # Deleting draft recipe deletes unreferenced attached S3 object, preserves shared one
        del_recipe = client.delete(f"/api/v1/recipes/{draft_recipe.recipe_id}", headers=headers)
        assert del_recipe.status_code == 204
        assert rec_deletable.object_key not in fake_storage.objects
        assert rec_shared.object_key in fake_storage.objects

        # Cleanup expired pending uploads removes abandoned pending object
        cleanup = client.post(
            f"/api/v1/audio/cleanup-pending?family_id={fam.family_id}&max_age_hours=24",
            headers=headers,
        )
        assert cleanup.status_code == 200
        assert cleanup.json()["deleted_count"] == 1
        assert rec_expired_pending.object_key not in fake_storage.objects


def test_rate_limiting_returns_429_and_resets_across_database_backend(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "rate_limit.db"
    engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(engine)
    session_local = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)

    with session_local() as db:
        owner = User(name="Owner", email="owner@example.com")
        db.add(owner)
        db.flush()
        fam = Family(family_name="Kitchen", owner_id=owner.user_id)
        db.add(fam)
        db.flush()
        db.add(
            FamilyMembership(
                family_id=fam.family_id, user_id=owner.user_id, role=FamilyRole.OWNER
            )
        )
        db.commit()

    app = create_app()
    limited_settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        rate_limit_enabled=True,
        rate_limit_backend="database",
        rate_limit_bedrock_per_minute=2,
        bedrock_enabled=False,
    )

    def override_get_db() -> Generator[Session, None, None]:
        with session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: limited_settings

    with TestClient(app) as client:
        headers = {"X-Dev-User-Id": owner.user_id}
        # Requests 1 and 2 hit the dependency check cleanly (and report 503 because bedrock_enabled=False)
        for _ in range(2):
            r = client.post("/api/v1/assistant/ask", json={"question": "Dal?"}, headers=headers)
            assert r.status_code == 503

        # Request 3 exceeds limit=2 and returns 429 with Retry-After header
        r3 = client.post("/api/v1/assistant/ask", json={"question": "Dal?"}, headers=headers)
        assert r3.status_code == 429
        assert "Retry-After" in r3.headers


def test_atomic_invitation_max_uses_under_concurrent_acceptance(tmp_path: Path) -> None:
    db_file = tmp_path / "concurrent_invites.db"
    engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(engine)
    session_local = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)

    with session_local() as db:
        owner = User(name="Owner", email="owner@example.com")
        joiner_1 = User(name="Joiner 1", email="j1@example.com")
        joiner_2 = User(name="Joiner 2", email="j2@example.com")
        db.add_all([owner, joiner_1, joiner_2])
        db.flush()
        fam = Family(
            family_name="Race Test Kitchen",
            owner_id=owner.user_id,
            require_owner_approval=False,
        )
        db.add(fam)
        db.flush()
        db.add(
            FamilyMembership(
                family_id=fam.family_id, user_id=owner.user_id, role=FamilyRole.OWNER
            )
        )
        db.commit()

    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        with session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as client:
        invite = client.post(
            f"/api/v1/families/{fam.family_id}/invitations",
            json={"max_uses": 1},
            headers={"X-Dev-User-Id": owner.user_id},
        ).json()

        def try_accept(user_id: str) -> int:
            res = client.post(
                f"/api/v1/families/{fam.family_id}/invitations/accept",
                json={"code": invite["invitation_code"]},
                headers={"X-Dev-User-Id": user_id},
            )
            return res.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(try_accept, [joiner_1.user_id, joiner_2.user_id]))

        assert statuses == [201, 409]

    with session_local() as db:
        stored_inv = db.get(Invitation, invite["invitation_id"])
        assert stored_inv is not None
        assert stored_inv.uses_count == 1


def test_async_bedrock_extraction_endpoint_returns_202_and_completes(tmp_path: Path) -> None:
    db_file = tmp_path / "async_extract.db"
    engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(engine)
    session_local = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)

    with session_local() as db:
        owner = User(name="Owner", email="owner@example.com")
        db.add(owner)
        db.flush()
        fam = Family(family_name="Async Kitchen", owner_id=owner.user_id)
        db.add(fam)
        db.flush()
        db.add(
            FamilyMembership(
                family_id=fam.family_id, user_id=owner.user_id, role=FamilyRole.OWNER
            )
        )
        audio = AudioRecording(
            family_id=fam.family_id,
            uploader_id=owner.user_id,
            object_key=f"families/{fam.family_id}/audio/async.webm",
            original_filename="async.webm",
            content_type="audio/webm",
            declared_size_bytes=2048,
            verified_size_bytes=2048,
            status=AudioUploadStatus.CONFIRMED,
        )
        db.add(audio)
        db.flush()
        from app.models import TranscriptionJob, TranscriptionStatus

        tjob = TranscriptionJob(
            audio_id=audio.audio_id,
            family_id=fam.family_id,
            requested_by=owner.user_id,
            aws_job_name="andaaz-async-tjob",
            language_code="hi-IN",
            status=TranscriptionStatus.COMPLETED,
            transcript_text="Thoda sa jeera bhuno.",
        )
        db.add(tjob)
        db.commit()

    fake_extractor = FakeRecipeExtractor()
    fake_extractor.outcomes.append(
        BedrockExtractionResult(
            model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
            payload=ExtractedRecipePayload.model_validate(
                {
                    "title": "Roasted Jeera Tadka",
                    "ingredients": [
                        {
                            "name": "Cumin",
                            "quantity": "thoda sa",
                            "original_phrase": "thoda sa jeera",
                            "certainty": "EXPLICIT",
                        }
                    ],
                    "instructions": [{"step_number": 1, "instruction": "Roast cumin lightly."}],
                }
            ),
        )
    )

    app = create_app()
    test_settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        bedrock_enabled=True,
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
    )

    def override_get_db() -> Generator[Session, None, None]:
        with session_local() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_recipe_extractor] = lambda: fake_extractor

    with TestClient(app) as client:
        headers = {"X-Dev-User-Id": owner.user_id}
        queued = client.post(
            f"/api/v1/audio/{audio.audio_id}/extract-recipe?async_job=true",
            headers=headers,
        )
        assert queued.status_code == 202
        polled = client.get(
            f"/api/v1/audio/{audio.audio_id}/extraction",
            headers=headers,
        )
        assert polled.status_code == 200
        assert polled.json()["status"] == "COMPLETED"
        assert polled.json()["structured_recipe"]["title"] == "Roasted Jeera Tadka"
