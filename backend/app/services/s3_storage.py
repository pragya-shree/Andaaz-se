"""Amazon S3 private audio storage abstraction and boto3 adapter."""

from dataclasses import dataclass
from typing import Any, Protocol

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings
from app.core.exceptions import InvalidOperationError, ServiceUnavailableError


@dataclass(frozen=True)
class PresignedUploadTarget:
    upload_url: str
    method: str
    required_headers: dict[str, str]
    expires_in_seconds: int


@dataclass(frozen=True)
class S3ObjectMetadata:
    content_length: int
    content_type: str | None
    etag: str | None = None


class S3AudioStorage(Protocol):
    """Persistence-agnostic contract for private S3 audio storage operations."""

    def create_presigned_upload(
        self,
        object_key: str,
        content_type: str,
        expires_in_seconds: int,
    ) -> PresignedUploadTarget: ...

    def head_object(self, object_key: str) -> S3ObjectMetadata | None: ...

    def create_presigned_playback_url(
        self,
        object_key: str,
        expires_in_seconds: int,
    ) -> str: ...

    def delete_object(self, object_key: str) -> None: ...


class Boto3S3AudioStorage:
    """AWS S3 adapter using standard AWS credential chain and SigV4 presigned URLs."""

    def __init__(self, settings: Settings, s3_client: Any | None = None) -> None:
        if not settings.s3_audio_enabled:
            raise ServiceUnavailableError(
                "Amazon S3 audio storage is not configured (S3_AUDIO_BUCKET is unset)."
            )
        self._bucket = (settings.s3_audio_bucket or "").strip()
        self._region = settings.aws_region.strip()
        self._client = s3_client or boto3.client(
            "s3",
            region_name=self._region,
            config=BotoConfig(signature_version="s3v4"),
        )

    def create_presigned_upload(
        self,
        object_key: str,
        content_type: str,
        expires_in_seconds: int,
    ) -> PresignedUploadTarget:
        try:
            url = self._client.generate_presigned_url(
                ClientMethod="put_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": object_key,
                    "ContentType": content_type,
                },
                ExpiresIn=expires_in_seconds,
            )
        except (BotoCoreError, ClientError) as exc:
            raise ServiceUnavailableError(
                "Unable to generate S3 upload URL with current AWS configuration."
            ) from exc

        return PresignedUploadTarget(
            upload_url=str(url),
            method="PUT",
            required_headers={"Content-Type": content_type},
            expires_in_seconds=expires_in_seconds,
        )

    def head_object(self, object_key: str) -> S3ObjectMetadata | None:
        try:
            response = self._client.head_object(Bucket=self._bucket, Key=object_key)
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            status_code = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if error_code in {"404", "NoSuchKey", "NotFound"} or status_code == 404:
                return None
            raise InvalidOperationError("Unable to verify uploaded audio object.") from exc
        except BotoCoreError as exc:
            raise ServiceUnavailableError(
                "Unable to reach Amazon S3 to verify uploaded audio."
            ) from exc

        return S3ObjectMetadata(
            content_length=int(response.get("ContentLength", 0)),
            content_type=response.get("ContentType"),
            etag=response.get("ETag"),
        )

    def create_presigned_playback_url(
        self,
        object_key: str,
        expires_in_seconds: int,
    ) -> str:
        try:
            url = self._client.generate_presigned_url(
                ClientMethod="get_object",
                Params={
                    "Bucket": self._bucket,
                    "Key": object_key,
                },
                ExpiresIn=expires_in_seconds,
            )
            return str(url)
        except (BotoCoreError, ClientError) as exc:
            raise ServiceUnavailableError(
                "Unable to generate S3 playback URL with current AWS configuration."
            ) from exc

    def delete_object(self, object_key: str) -> None:
        try:
            self._client.delete_object(Bucket=self._bucket, Key=object_key)
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            status_code = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if error_code in {"404", "NoSuchKey", "NotFound"} or status_code == 404:
                return
            raise ServiceUnavailableError(
                "Unable to delete audio object from S3 storage."
            ) from exc
        except BotoCoreError as exc:
            raise ServiceUnavailableError(
                "Unable to reach Amazon S3 to delete audio object."
            ) from exc
