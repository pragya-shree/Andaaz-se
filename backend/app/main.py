"""Andaaz Se FastAPI application entrypoint with production security middleware."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings, validate_production_settings
from app.core.database import check_database_connectivity, init_db
from app.modules.router import api_router
from app.schemas.health import HealthResponse, ReadinessResponse

logger = logging.getLogger(__name__)


def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or get_settings()
    validate_production_settings(settings)

    @asynccontextmanager
    async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if settings.is_development:
            init_db()
        else:
            logger.info("Running in %s mode; expecting schema via Alembic migrations.", settings.app_env)
        yield

    application = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        debug=settings.debug if settings.is_development else False,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        description="Modular backend foundation for Andaaz Se family recipe preservation.",
        lifespan=_lifespan,
    )

    allowed_headers = ["Authorization", "Content-Type", "X-Requested-With"]
    if settings.dev_auth_allowed:
        allowed_headers.append("X-Dev-User-Id")

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=allowed_headers,
    )

    @application.middleware("http")
    async def enforce_body_limit_and_security_headers(
        request: Request,
        call_next,
    ) -> Response:
        direct_audio_path = f"{settings.api_v1_prefix}/audio/extract-direct"
        content_type = (request.headers.get("content-type") or "").lower()
        body_limit_bytes = (
            settings.gemini_max_audio_size_bytes + 65_536
            if request.method == "POST"
            and request.url.path == direct_audio_path
            and content_type.startswith("multipart/form-data")
            else settings.max_request_body_bytes
        )

        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > body_limit_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": "Request payload exceeds maximum allowed size."},
                    )
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content={"detail": "Invalid Content-Length header."},
                )
        elif request.method in {"POST", "PUT", "PATCH"}:
            body = await request.body()
            if len(body) > body_limit_bytes:
                return JSONResponse(
                    status_code=413,
                    content={"detail": "Request payload exceeds maximum allowed size."},
                )

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Cache-Control", "no-store")
        if settings.is_deployed:
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        return response

    @application.get("/", tags=["root"])
    def read_root() -> dict[str, str]:
        payload = {
            "service": settings.app_name,
            "status": "ok",
            "health": f"{settings.api_v1_prefix}/health",
        }
        if settings.docs_enabled:
            payload["docs"] = "/docs"
        return payload

    @application.get(
        f"{settings.api_v1_prefix}/health",
        response_model=HealthResponse,
        tags=["health"],
    )
    def health_check() -> HealthResponse:
        ai_provider: str | None = None
        if settings.gemini_is_configured:
            ai_provider = "gemini"
        elif settings.transcribe_is_configured and settings.bedrock_is_configured:
            ai_provider = "aws"

        assistant_provider: str | None = None
        if settings.strands_is_configured:
            assistant_provider = "strands-gemini"
        elif not settings.strands_enabled and settings.bedrock_is_configured:
            assistant_provider = "bedrock"

        return HealthResponse(
            status="healthy",
            service=settings.app_name,
            environment=settings.app_env,
            aws_mode=settings.aws_mode,
            ai_extraction_enabled=settings.ai_extraction_enabled,
            ai_provider=ai_provider,
            strands_enabled=settings.strands_enabled,
            assistant_provider=assistant_provider,
        )

    @application.get(
        f"{settings.api_v1_prefix}/health/ready",
        response_model=ReadinessResponse,
        tags=["health"],
    )
    def readiness_check() -> ReadinessResponse | JSONResponse:
        if not check_database_connectivity():
            return JSONResponse(
                status_code=503,
                content={"status": "unavailable", "database": "unavailable"},
            )
        return ReadinessResponse(status="ready", database="connected")

    application.include_router(api_router, prefix=settings.api_v1_prefix)
    return application


app = create_app()
