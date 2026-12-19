"""Structured CloudWatch logging and Embedded Metric Format (EMF) observability helpers."""

import json
import logging
import time
from typing import Any

_SENSITIVE_KEYS = frozenset(
    {
        "password",
        "password_hash",
        "token",
        "jwt",
        "authorization",
        "aws_secret_access_key",
        "aws_session_token",
        "api_key",
        "gemini_api_key",
    }
)


def _redact(data: dict[str, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for k, v in data.items():
        if k.lower() in _SENSITIVE_KEYS:
            sanitized[k] = "[REDACTED]"
        elif isinstance(v, dict):
            sanitized[k] = _redact(v)
        else:
            sanitized[k] = v
    return sanitized


def log_structured_event(
    logger: logging.Logger,
    event_name: str,
    *,
    level: int = logging.INFO,
    **fields: Any,
) -> None:
    """Emit a single-line JSON log record safe for CloudWatch Logs Insights."""
    payload = {
        "event": event_name,
        "timestamp_ms": int(time.time() * 1000),
        **_redact(fields),
    }
    logger.log(level, json.dumps(payload, default=str))


def emit_cloudwatch_emf_metric(
    logger: logging.Logger,
    *,
    namespace: str = "AndaazSe/Backend",
    metric_name: str,
    value: float,
    unit: str = "Count",
    dimensions: dict[str, str] | None = None,
) -> None:
    """Emit a CloudWatch Embedded Metric Format (EMF) JSON log line."""
    dims = dimensions or {}
    emf_payload: dict[str, Any] = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": namespace,
                    "Dimensions": [list(dims.keys())] if dims else [[]],
                    "Metrics": [{"Name": metric_name, "Unit": unit}],
                }
            ],
        },
        **dims,
        metric_name: value,
    }
    logger.info(json.dumps(emf_payload))
