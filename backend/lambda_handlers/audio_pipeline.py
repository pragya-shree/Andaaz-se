"""AWS Lambda handler for asynchronous S3 -> Transcribe -> SNS -> Bedrock audio processing.

Designed to run as an AWS Lambda function triggered by S3 ObjectCreated or Amazon SNS
Transcribe job completion events, keeping FastAPI as the main application backend.
"""

import json
import logging
import os
import urllib.request
from typing import Any

import boto3

from app.core.observability import emit_cloudwatch_emf_metric, log_structured_event

logger = logging.getLogger("andaaz_se.lambda.audio_pipeline")
logger.setLevel(logging.INFO)


def _post_backend_webhook(url: str, payload: dict[str, Any], shared_secret: str) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "X-Andaaz-Lambda-Secret": shared_secret,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = resp.read().decode("utf-8")
        return json.loads(body) if body else {"status": resp.status}


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """Idempotent Lambda entrypoint for S3 upload events and SNS Transcribe notifications."""
    records = event.get("Records", [])
    processed = 0
    errors = 0

    backend_webhook_url = os.environ.get("ANDAAZ_BACKEND_WEBHOOK_URL", "").strip()
    webhook_secret = os.environ.get("ANDAAZ_LAMBDA_SHARED_SECRET", "").strip()
    region = os.environ.get("AWS_REGION", "us-east-1").strip()

    for record in records:
        event_source = record.get("eventSource") or record.get("EventSource")
        try:
            if event_source == "aws:s3":
                bucket = record["s3"]["bucket"]["name"]
                key = record["s3"]["object"]["key"]
                log_structured_event(
                    logger,
                    "lambda_s3_audio_detected",
                    bucket=bucket,
                    object_key=key,
                )
                emit_cloudwatch_emf_metric(
                    logger,
                    metric_name="AudioUploadDetected",
                    value=1,
                    dimensions={"Source": "S3"},
                )
                processed += 1

            elif event_source == "aws:sns":
                sns_msg = record.get("Sns", {})
                message_id = sns_msg.get("MessageId")
                raw_message = sns_msg.get("Message", "{}")
                parsed = json.loads(raw_message) if isinstance(raw_message, str) else raw_message
                job_name = parsed.get("TranscriptionJobName")
                job_status = parsed.get("TranscriptionJobStatus")

                log_structured_event(
                    logger,
                    "lambda_sns_transcribe_event",
                    message_id=message_id,
                    aws_job_name=job_name,
                    job_status=job_status,
                )

                if backend_webhook_url and job_name:
                    _post_backend_webhook(
                        backend_webhook_url,
                        {
                            "Type": "Notification",
                            "MessageId": message_id,
                            "TopicArn": sns_msg.get("TopicArn"),
                            "Message": json.dumps(parsed),
                        },
                        webhook_secret,
                    )
                elif job_name and job_status == "COMPLETED":
                    transcribe = boto3.client("transcribe", region_name=region)
                    transcribe.get_transcription_job(TranscriptionJobName=job_name)

                emit_cloudwatch_emf_metric(
                    logger,
                    metric_name="TranscribeCompletionProcessed",
                    value=1,
                    dimensions={"Status": str(job_status or "UNKNOWN")},
                )
                processed += 1
        except Exception as exc:
            errors += 1
            log_structured_event(
                logger,
                "lambda_record_processing_error",
                level=logging.ERROR,
                error=str(exc),
                event_source=event_source,
            )
            emit_cloudwatch_emf_metric(
                logger,
                metric_name="AudioPipelineErrors",
                value=1,
                dimensions={"Source": str(event_source or "unknown")},
            )

    return {"processed": processed, "errors": errors}
