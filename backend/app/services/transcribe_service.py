"""Amazon Transcribe async job abstraction and boto3 adapter."""

from dataclasses import dataclass
import json
from typing import Any, Protocol
from urllib.parse import urlparse

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings
from app.core.exceptions import (
    ConflictError,
    InvalidOperationError,
    ServiceUnavailableError,
)
from app.models.enums import TranscriptionStatus

MIME_TO_TRANSCRIBE_FORMAT: dict[str, str] = {
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "mp4",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/ogg": "ogg",
    "audio/webm": "webm",
}


def resolve_transcribe_media_format(content_type: str) -> str | None:
    normalized = content_type.split(";")[0].strip().lower()
    return MIME_TO_TRANSCRIBE_FORMAT.get(normalized)


def _parse_s3_location(location: str | None) -> tuple[str, str] | None:
    if not location:
        return None
    if location.startswith("s3://"):
        without_scheme = location[len("s3://") :]
        parts = without_scheme.split("/", 1)
        if len(parts) == 2 and parts[0] and parts[1]:
            return parts[0], parts[1]
        return None
    parsed = urlparse(location)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        host_parts = parsed.netloc.split(".")
        path_trimmed = parsed.path.lstrip("/")
        # Path-style: https://s3.<region>.amazonaws.com/<bucket>/<key>
        if host_parts[0] == "s3" or host_parts[0].startswith("s3-"):
            segments = path_trimmed.split("/", 1)
            if len(segments) == 2 and segments[0] and segments[1]:
                return segments[0], segments[1]
        # Virtual-hosted-style: https://<bucket>.s3.<region>.amazonaws.com/<key>
        elif ".s3." in parsed.netloc or ".s3-" in parsed.netloc:
            bucket = host_parts[0]
            if bucket and path_trimmed:
                return bucket, path_trimmed
    return None


@dataclass(frozen=True)
class TranscribeJobSubmission:
    aws_job_name: str
    status: TranscriptionStatus
    language_code: str
    output_location: str


@dataclass(frozen=True)
class TranscribeJobSnapshot:
    aws_job_name: str
    status: TranscriptionStatus
    language_code: str | None
    detected_language: str | None = None
    transcript_text: str | None = None
    transcript_location: str | None = None
    failure_reason: str | None = None


class AudioTranscriber(Protocol):
    """Persistence-agnostic contract for asynchronous audio transcription."""

    def start_job(
        self,
        *,
        job_name: str,
        media_object_key: str,
        media_format: str,
        language_code: str,
        output_key: str,
    ) -> TranscribeJobSubmission: ...

    def get_job_status(
        self,
        *,
        job_name: str,
        stored_output_location: str | None = None,
    ) -> TranscribeJobSnapshot: ...


class Boto3AudioTranscriber:
    """Amazon Transcribe adapter reading/writing private S3 audio and output JSON via boto3."""

    def __init__(
        self,
        settings: Settings,
        transcribe_client: Any | None = None,
        s3_client: Any | None = None,
    ) -> None:
        if not settings.transcribe_is_configured:
            raise ServiceUnavailableError(
                "Amazon Transcribe is not configured (requires S3_AUDIO_BUCKET and TRANSCRIBE_ENABLED=true)."
            )

        self._media_bucket = (settings.s3_audio_bucket or "").strip()
        self._output_bucket = (
            settings.transcribe_output_bucket or settings.s3_audio_bucket or ""
        ).strip()
        self._region = settings.aws_region.strip()
        boto_cfg = BotoConfig(
            signature_version="s3v4",
            connect_timeout=5,
            read_timeout=15,
        )
        self._transcribe = transcribe_client or boto3.client(
            "transcribe",
            region_name=self._region,
            config=boto_cfg,
        )
        self._s3 = s3_client or boto3.client(
            "s3",
            region_name=self._region,
            config=boto_cfg,
        )

    def start_job(
        self,
        *,
        job_name: str,
        media_object_key: str,
        media_format: str,
        language_code: str,
        output_key: str,
    ) -> TranscribeJobSubmission:
        media_uri = f"s3://{self._media_bucket}/{media_object_key.lstrip('/')}"
        clean_output_key = output_key.lstrip("/")
        try:
            response = self._transcribe.start_transcription_job(
                TranscriptionJobName=job_name,
                LanguageCode=language_code,
                MediaFormat=media_format,
                Media={"MediaFileUri": media_uri},
                OutputBucketName=self._output_bucket,
                OutputKey=clean_output_key,
            )
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            if error_code == "ConflictException":
                raise ConflictError(
                    "A transcription job with this identifier already exists."
                ) from exc
            if error_code in {"BadRequestException", "LimitExceededException"}:
                message = str(exc.response.get("Error", {}).get("Message", ""))
                raise InvalidOperationError(
                    message or "Amazon Transcribe rejected the transcription request."
                ) from exc
            raise ServiceUnavailableError(
                "Unable to start Amazon Transcribe job with current AWS configuration."
            ) from exc
        except BotoCoreError as exc:
            raise ServiceUnavailableError(
                "Unable to reach Amazon Transcribe to start transcription."
            ) from exc

        job_info = response.get("TranscriptionJob", {}) if isinstance(response, dict) else {}
        raw_status = str(job_info.get("TranscriptionJobStatus", "IN_PROGRESS")).upper()
        mapped_status = _map_aws_status(raw_status)

        return TranscribeJobSubmission(
            aws_job_name=str(job_info.get("TranscriptionJobName") or job_name),
            status=mapped_status,
            language_code=str(job_info.get("LanguageCode") or language_code),
            output_location=f"s3://{self._output_bucket}/{clean_output_key}",
        )

    def get_job_status(
        self,
        *,
        job_name: str,
        stored_output_location: str | None = None,
    ) -> TranscribeJobSnapshot:
        try:
            response = self._transcribe.get_transcription_job(
                TranscriptionJobName=job_name
            )
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            if error_code in {"BadRequestException", "NotFoundException"}:
                return TranscribeJobSnapshot(
                    aws_job_name=job_name,
                    status=TranscriptionStatus.FAILED,
                    language_code=None,
                    failure_reason="Transcription job was not found in Amazon Transcribe.",
                )
            raise ServiceUnavailableError(
                "Unable to query Amazon Transcribe job status."
            ) from exc
        except BotoCoreError as exc:
            raise ServiceUnavailableError(
                "Timed out or lost connection while checking Amazon Transcribe job status."
            ) from exc

        job_info = response.get("TranscriptionJob") if isinstance(response, dict) else None
        if not isinstance(job_info, dict):
            return TranscribeJobSnapshot(
                aws_job_name=job_name,
                status=TranscriptionStatus.FAILED,
                language_code=None,
                failure_reason="Malformed status response received from Amazon Transcribe.",
            )

        raw_status = str(job_info.get("TranscriptionJobStatus", "")).upper()
        mapped_status = _map_aws_status(raw_status)
        aws_language = job_info.get("LanguageCode")
        language_str = str(aws_language) if isinstance(aws_language, str) else None

        if mapped_status == TranscriptionStatus.FAILED:
            reason = job_info.get("FailureReason")
            return TranscribeJobSnapshot(
                aws_job_name=job_name,
                status=TranscriptionStatus.FAILED,
                language_code=language_str,
                failure_reason=str(reason) if reason else "Amazon Transcribe reported job failure.",
            )

        if mapped_status != TranscriptionStatus.COMPLETED:
            return TranscribeJobSnapshot(
                aws_job_name=job_name,
                status=mapped_status,
                language_code=language_str,
            )

        transcript_block = job_info.get("Transcript")
        transcript_uri = (
            transcript_block.get("TranscriptFileUri")
            if isinstance(transcript_block, dict)
            else None
        )
        location_tuple = _parse_s3_location(stored_output_location) or _parse_s3_location(
            str(transcript_uri) if transcript_uri else None
        )
        if location_tuple is None:
            return TranscribeJobSnapshot(
                aws_job_name=job_name,
                status=TranscriptionStatus.FAILED,
                language_code=language_str,
                failure_reason="Completed Transcribe job did not include a readable transcript location.",
            )

        bucket, key = location_tuple
        try:
            s3_obj = self._s3.get_object(Bucket=bucket, Key=key)
            raw_body = s3_obj["Body"].read()
            payload = json.loads(raw_body.decode("utf-8"))
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code", ""))
            if error_code in {"404", "NoSuchKey", "NotFound"}:
                return TranscribeJobSnapshot(
                    aws_job_name=job_name,
                    status=TranscriptionStatus.FAILED,
                    language_code=language_str,
                    transcript_location=f"s3://{bucket}/{key}",
                    failure_reason="Completed transcript file was not found in S3.",
                )
            raise ServiceUnavailableError(
                "Unable to retrieve completed transcript from S3."
            ) from exc
        except (BotoCoreError, TimeoutError) as exc:
            raise ServiceUnavailableError(
                "Timed out while retrieving completed transcript from S3."
            ) from exc
        except (KeyError, UnicodeDecodeError, json.JSONDecodeError, AttributeError):
            return TranscribeJobSnapshot(
                aws_job_name=job_name,
                status=TranscriptionStatus.FAILED,
                language_code=language_str,
                transcript_location=f"s3://{bucket}/{key}",
                failure_reason="Malformed transcript JSON output received from Amazon Transcribe.",
            )

        extracted = _extract_transcript_from_payload(payload, fallback_language=language_str)
        if extracted is None:
            return TranscribeJobSnapshot(
                aws_job_name=job_name,
                status=TranscriptionStatus.FAILED,
                language_code=language_str,
                transcript_location=f"s3://{bucket}/{key}",
                failure_reason="Transcript output was missing required transcript results.",
            )

        transcript_text, detected_language = extracted
        return TranscribeJobSnapshot(
            aws_job_name=job_name,
            status=TranscriptionStatus.COMPLETED,
            language_code=language_str,
            detected_language=detected_language,
            transcript_text=transcript_text,
            transcript_location=f"s3://{bucket}/{key}",
        )


def _map_aws_status(raw_status: str) -> TranscriptionStatus:
    if raw_status == "QUEUED":
        return TranscriptionStatus.PENDING
    if raw_status == "IN_PROGRESS":
        return TranscriptionStatus.IN_PROGRESS
    if raw_status == "COMPLETED":
        return TranscriptionStatus.COMPLETED
    if raw_status == "FAILED":
        return TranscriptionStatus.FAILED
    return TranscriptionStatus.IN_PROGRESS


def _extract_transcript_from_payload(
    payload: Any, fallback_language: str | None
) -> tuple[str, str | None] | None:
    if not isinstance(payload, dict):
        return None
    results = payload.get("results")
    if not isinstance(results, dict):
        return None
    transcripts = results.get("transcripts")
    if not isinstance(transcripts, list) or len(transcripts) == 0:
        return None
    parts: list[str] = []
    for item in transcripts:
        if not isinstance(item, dict) or "transcript" not in item:
            return None
        value = item["transcript"]
        if not isinstance(value, str):
            return None
        parts.append(value)

    # Preserve exact transcript characters returned by Transcribe.
    combined = "\n".join(parts)
    detected_lang = results.get("language_code")
    detected = (
        str(detected_lang)
        if isinstance(detected_lang, str) and detected_lang.strip()
        else fallback_language
    )
    return combined, detected
