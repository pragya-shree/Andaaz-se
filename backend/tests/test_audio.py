from collections.abc import Generator
from pathlib import Path
from unittest.mock import MagicMock

from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import create_engine_from_url, get_db, init_db
from app.core.exceptions import ServiceUnavailableError
from app.models import (
    AudioRecording,
    AudioUploadStatus,
    Family,
    FamilyMembership,
    FamilyRole,
    Recipe,
    RecipeStatus,
    User,
)
from app.main import create_app
from app.modules.audio.router import get_s3_audio_storage
from app.services.s3_storage import (
    Boto3S3AudioStorage,
    PresignedUploadTarget,
    S3ObjectMetadata,
)


class FakeS3Storage:
    """In-memory test double for S3AudioStorage."""

    def __init__(self) -> None:
        self.objects: dict[str, S3ObjectMetadata] = {}
        self.created_keys: list[str] = []
        self.deleted_keys: list[str] = []

    def create_presigned_upload(
        self,
        object_key: str,
        content_type: str,
        expires_in_seconds: int,
    ) -> PresignedUploadTarget:
        self.created_keys.append(object_key)
        return PresignedUploadTarget(
            upload_url=f"https://example-bucket.s3.amazonaws.com/{object_key}?X-Amz-Signature=mock",
            method="PUT",
            required_headers={"Content-Type": content_type},
            expires_in_seconds=expires_in_seconds,
        )

    def head_object(self, object_key: str) -> S3ObjectMetadata | None:
        return self.objects.get(object_key)

    def create_presigned_playback_url(
        self,
        object_key: str,
        expires_in_seconds: int,
    ) -> str:
        return f"https://example-bucket.s3.amazonaws.com/{object_key}?X-Amz-Expires={expires_in_seconds}&sig=read"

    def delete_object(self, object_key: str) -> None:
        self.deleted_keys.append(object_key)
        self.objects.pop(object_key, None)


@pytest.fixture()
def audio_env(
    tmp_path: Path,
) -> Generator[
    tuple[
        TestClient,
        sessionmaker[Session],
        FakeS3Storage,
        dict[str, User],
        dict[str, Family],
        dict[str, Recipe],
    ],
    None,
    None,
]:
    db_file = tmp_path / "audio_test.db"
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
        rao = Family(family_name="Rao Kitchen", owner_id=outsider.user_id)
        db.add_all([mehta, rao])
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
                FamilyMembership(
                    family_id=rao.family_id,
                    user_id=outsider.user_id,
                    role=FamilyRole.OWNER,
                ),
            ]
        )

        draft_recipe = Recipe(
            family_id=mehta.family_id,
            contributor_id=member.user_id,
            title="Member Draft Dal",
            status=RecipeStatus.DRAFT,
        )
        published_recipe = Recipe(
            family_id=mehta.family_id,
            contributor_id=owner.user_id,
            title="Published Chai",
            status=RecipeStatus.PUBLISHED,
        )
        db.add_all([draft_recipe, published_recipe])
        db.commit()
        for item in (owner, member, outsider, mehta, rao, draft_recipe, published_recipe):
            db.refresh(item)

        users = {"owner": owner, "member": member, "outsider": outsider}
        families = {"mehta": mehta, "rao": rao}
        recipes = {"draft": draft_recipe, "published": published_recipe}

    fake_storage = FakeS3Storage()
    test_app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = testing_session_local()
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    test_settings = Settings(
        app_env="development",
        enable_dev_auth=True,
        aws_region="us-east-1",
        s3_audio_bucket="andaaz-se-private-audio-test",
        s3_presigned_url_expiry_seconds=300,
        audio_max_size_bytes=5_000_000,
    )
    test_app.dependency_overrides[get_db] = override_get_db
    test_app.dependency_overrides[get_settings] = lambda: test_settings
    test_app.dependency_overrides[get_s3_audio_storage] = lambda: fake_storage

    with TestClient(test_app) as client:
        yield client, testing_session_local, fake_storage, users, families, recipes

    test_app.dependency_overrides.clear()
    test_engine.dispose()


def _headers(user: User) -> dict[str, str]:
    return {"X-Dev-User-Id": user.user_id}


def test_audio_endpoints_require_authentication(
    audio_env: tuple[TestClient, sessionmaker[Session], FakeS3Storage, dict[str, User], dict[str, Family], dict[str, Recipe]],
) -> None:
    client, _, _, _, families, _ = audio_env
    mehta = families["mehta"]

    assert (
        client.post(
            "/api/v1/audio/upload-url",
            json={
                "family_id": mehta.family_id,
                "filename": "recipe.mp3",
                "content_type": "audio/mpeg",
                "size_bytes": 1024,
            },
        ).status_code
        == 401
    )
    assert client.post("/api/v1/audio/confirm", json={"audio_id": "a1"}).status_code == 401
    assert client.get("/api/v1/audio/a1/playback-url").status_code == 401


def test_missing_s3_configuration_returns_clear_503_error(
    audio_env: tuple[TestClient, sessionmaker[Session], FakeS3Storage, dict[str, User], dict[str, Family], dict[str, Recipe]],
) -> None:
    client, _, _, users, families, _ = audio_env
    client.app.dependency_overrides.pop(get_s3_audio_storage, None)
    client.app.dependency_overrides[get_settings] = lambda: Settings(
        app_env="development",
        enable_dev_auth=True,
        s3_audio_bucket=None,
    )

    res = client.post(
        "/api/v1/audio/upload-url",
        json={
            "family_id": families["mehta"].family_id,
            "filename": "voice.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 2048,
        },
        headers=_headers(users["member"]),
    )
    assert res.status_code == 503
    assert "S3_AUDIO_BUCKET" in res.json()["detail"]

    with pytest.raises(ServiceUnavailableError):
        Boto3S3AudioStorage(Settings(s3_audio_bucket=""))


def test_rejects_invalid_mime_type_oversized_file_and_arbitrary_object_keys(
    audio_env: tuple[TestClient, sessionmaker[Session], FakeS3Storage, dict[str, User], dict[str, Family], dict[str, Recipe]],
) -> None:
    client, _, _, users, families, _ = audio_env
    mehta = families["mehta"]
    headers = _headers(users["member"])

    bad_mime = client.post(
        "/api/v1/audio/upload-url",
        json={
            "family_id": mehta.family_id,
            "filename": "script.exe",
            "content_type": "application/x-msdownload",
            "size_bytes": 1024,
        },
        headers=headers,
    )
    assert bad_mime.status_code == 400

    oversized = client.post(
        "/api/v1/audio/upload-url",
        json={
            "family_id": mehta.family_id,
            "filename": "huge.wav",
            "content_type": "audio/wav",
            "size_bytes": 6_000_000,
        },
        headers=headers,
    )
    assert oversized.status_code == 400

    arbitrary_key = client.post(
        "/api/v1/audio/upload-url",
        json={
            "family_id": mehta.family_id,
            "filename": "voice.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 1024,
            "object_key": "families/other-family/audio/stolen.mp3",
        },
        headers=headers,
    )
    assert arbitrary_key.status_code == 422


def test_upload_confirm_and_playback_workflow_with_recipe_association(
    audio_env: tuple[TestClient, sessionmaker[Session], FakeS3Storage, dict[str, User], dict[str, Family], dict[str, Recipe]],
) -> None:
    client, session_factory, fake_storage, users, families, recipes = audio_env
    member = users["member"]
    mehta = families["mehta"]
    draft = recipes["draft"]

    # 1. Request presigned upload URL
    upload_res = client.post(
        "/api/v1/audio/upload-url",
        json={
            "family_id": mehta.family_id,
            "recipe_id": draft.recipe_id,
            "filename": "../kali_dal_dadi.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 4096,
        },
        headers=_headers(member),
    )
    assert upload_res.status_code == 200
    upload_payload = upload_res.json()
    audio_id = upload_payload["audio_id"]
    assert upload_payload["method"] == "PUT"
    assert upload_payload["required_headers"] == {"Content-Type": "audio/mpeg"}
    assert upload_payload["status"] == AudioUploadStatus.PENDING.value
    assert "object_key" not in upload_payload

    assert len(fake_storage.created_keys) == 1
    object_key = fake_storage.created_keys[0]
    assert object_key == f"families/{mehta.family_id}/audio/{audio_id}.mp3"

    # 2. Unconfirmed recording cannot be played
    unconfirmed_play = client.get(
        f"/api/v1/audio/{audio_id}/playback-url",
        headers=_headers(member),
    )
    assert unconfirmed_play.status_code == 409

    # 3. Simulate S3 PUT upload and confirm
    fake_storage.objects[object_key] = S3ObjectMetadata(
        content_length=4096,
        content_type="audio/mpeg",
    )
    confirm_res = client.post(
        "/api/v1/audio/confirm",
        json={"audio_id": audio_id},
        headers=_headers(member),
    )
    assert confirm_res.status_code == 200
    confirmed = confirm_res.json()
    assert confirmed["status"] == AudioUploadStatus.CONFIRMED.value
    assert confirmed["verified_size_bytes"] == 4096
    assert "object_key" not in confirmed

    with session_factory() as db:
        updated_recipe = db.get(Recipe, draft.recipe_id)
        assert updated_recipe is not None
        assert updated_recipe.audio_reference == f"audio://{audio_id}"

    # 4. Authorized playback succeeds
    play_res = client.get(
        f"/api/v1/audio/{audio_id}/playback-url",
        headers=_headers(member),
    )
    assert play_res.status_code == 200
    assert object_key in play_res.json()["playback_url"]


def test_confirm_rejects_missing_or_invalid_s3_objects(
    audio_env: tuple[TestClient, sessionmaker[Session], FakeS3Storage, dict[str, User], dict[str, Family], dict[str, Recipe]],
) -> None:
    client, session_factory, fake_storage, users, families, _ = audio_env
    owner = users["owner"]
    mehta = families["mehta"]

    # Missing object in S3
    up_1 = client.post(
        "/api/v1/audio/upload-url",
        json={
            "family_id": mehta.family_id,
            "filename": "missing.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 1024,
        },
        headers=_headers(owner),
    ).json()
    confirm_missing = client.post(
        "/api/v1/audio/confirm",
        json={"audio_id": up_1["audio_id"]},
        headers=_headers(owner),
    )
    assert confirm_missing.status_code == 400

    with session_factory() as db:
        rec = db.get(AudioRecording, up_1["audio_id"])
        assert rec is not None
        assert rec.status == AudioUploadStatus.FAILED

    # Oversized actual S3 object
    up_2 = client.post(
        "/api/v1/audio/upload-url",
        json={
            "family_id": mehta.family_id,
            "filename": "spoofed_size.mp3",
            "content_type": "audio/mpeg",
            "size_bytes": 1024,
        },
        headers=_headers(owner),
    ).json()
    fake_storage.objects[fake_storage.created_keys[-1]] = S3ObjectMetadata(
        content_length=10_000_000,
        content_type="audio/mpeg",
    )
    confirm_big = client.post(
        "/api/v1/audio/confirm",
        json={"audio_id": up_2["audio_id"]},
        headers=_headers(owner),
    )
    assert confirm_big.status_code == 400

    # Playback rejected for FAILED recording
    assert (
        client.get(
            f"/api/v1/audio/{up_2['audio_id']}/playback-url",
            headers=_headers(owner),
        ).status_code
        == 409
    )


def test_cross_family_and_unauthorized_audio_access_rejected(
    audio_env: tuple[TestClient, sessionmaker[Session], FakeS3Storage, dict[str, User], dict[str, Family], dict[str, Recipe]],
) -> None:
    client, _, fake_storage, users, families, recipes = audio_env
    owner = users["owner"]
    member = users["member"]
    outsider = users["outsider"]
    mehta = families["mehta"]
    published = recipes["published"]

    # Outsider cannot request upload URL for Mehta family
    assert (
        client.post(
            "/api/v1/audio/upload-url",
            json={
                "family_id": mehta.family_id,
                "filename": "hack.mp3",
                "content_type": "audio/mpeg",
                "size_bytes": 1024,
            },
            headers=_headers(outsider),
        ).status_code
        == 403
    )

    # Regular member cannot attach audio to owner's PUBLISHED recipe
    assert (
        client.post(
            "/api/v1/audio/upload-url",
            json={
                "family_id": mehta.family_id,
                "recipe_id": published.recipe_id,
                "filename": "override.mp3",
                "content_type": "audio/mpeg",
                "size_bytes": 1024,
            },
            headers=_headers(member),
        ).status_code
        == 403
    )

    # Owner uploads unattached audio
    up = client.post(
        "/api/v1/audio/upload-url",
        json={
            "family_id": mehta.family_id,
            "filename": "owner_note.m4a",
            "content_type": "audio/mp4",
            "size_bytes": 2048,
        },
        headers=_headers(owner),
    ).json()
    fake_storage.objects[fake_storage.created_keys[-1]] = S3ObjectMetadata(
        content_length=2048,
        content_type="audio/mp4",
    )

    # Outsider cannot confirm or play (404 anti-enumeration)
    assert (
        client.post(
            "/api/v1/audio/confirm",
            json={"audio_id": up["audio_id"]},
            headers=_headers(outsider),
        ).status_code
        == 404
    )

    # Owner confirms
    assert (
        client.post(
            "/api/v1/audio/confirm",
            json={"audio_id": up["audio_id"]},
            headers=_headers(owner),
        ).status_code
        == 200
    )

    assert (
        client.get(
            f"/api/v1/audio/{up['audio_id']}/playback-url",
            headers=_headers(outsider),
        ).status_code
        == 404
    )


def test_boto3_s3_storage_adapter_unit() -> None:
    mock_client = MagicMock()
    mock_client.generate_presigned_url.side_effect = [
        "https://s3.amazonaws.com/bucket/key?put",
        "https://s3.amazonaws.com/bucket/key?get",
    ]
    mock_client.head_object.side_effect = [
        {"ContentLength": 1234, "ContentType": "audio/mpeg", "ETag": '"abc"'},
        ClientError(
            {"Error": {"Code": "404", "Message": "Not Found"}},
            "HeadObject",
        ),
    ]

    adapter = Boto3S3AudioStorage(
        Settings(aws_region="us-east-1", s3_audio_bucket="test-bucket"),
        s3_client=mock_client,
    )

    put_target = adapter.create_presigned_upload("families/f1/audio/a1.mp3", "audio/mpeg", 300)
    assert put_target.method == "PUT"
    assert put_target.required_headers == {"Content-Type": "audio/mpeg"}

    meta = adapter.head_object("families/f1/audio/a1.mp3")
    assert meta is not None
    assert meta.content_length == 1234
    assert adapter.head_object("families/f1/audio/missing.mp3") is None

    get_url = adapter.create_presigned_playback_url("families/f1/audio/a1.mp3", 300)
    assert get_url.endswith("?get")
