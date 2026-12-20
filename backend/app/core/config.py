from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    app_name: str = "Andaaz Se API"
    app_env: str = "development"
    debug: bool = False
    enable_dev_auth: bool = True
    expose_api_docs: bool | None = None
    api_v1_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./andaaz_se.db"
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ]
    max_request_body_bytes: int = 1_048_576  # 1 MiB for JSON API payloads

    # Local email/password JWT authentication (production-ready without AWS Cognito)
    jwt_secret_key: str | None = None
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    jwt_issuer: str = "andaaz-se-api"
    jwt_audience: str = "andaaz-se-client"

    # AWS Cognito & cloud integration configuration (cost-sensitive AI services default OFF)
    aws_region: str = "us-east-1"
    cognito_user_pool_id: str | None = None
    cognito_app_client_id: str | None = None
    cognito_jwks_cache_ttl_seconds: int = 3600
    cognito_userinfo_timeout_seconds: float = 5.0
    s3_audio_bucket: str | None = None
    s3_presigned_url_expiry_seconds: int = 300
    audio_max_size_bytes: int = 26_214_400  # 25 MiB
    audio_allowed_mime_types: list[str] = [
        "audio/mpeg",
        "audio/mp3",
        "audio/mp4",
        "audio/m4a",
        "audio/x-m4a",
        "audio/wav",
        "audio/x-wav",
        "audio/ogg",
        "audio/webm",
    ]
    pending_audio_cleanup_hours: int = 24
    transcribe_enabled: bool = False
    transcribe_output_bucket: str | None = None
    transcribe_output_prefix: str = "transcriptions/"
    transcribe_allowed_languages: list[str] = ["hi-IN", "en-IN", "en-US", "en-GB"]
    bedrock_enabled: bool = False
    bedrock_model_id: str | None = None
    bedrock_timeout_seconds: float = 25.0
    sns_transcribe_topic_arn: str | None = None
    lambda_webhook_secret: str | None = None
    dynamodb_table_prefix: str = "andaaz_se_"

    # Google Gemini Developer API (optional free-tier audio recipe extraction & Strands Ask Dadi; defaults OFF)
    gemini_enabled: bool = False
    gemini_api_key: str | None = None
    gemini_model_id: str = "gemini-3.8-flash"
    gemini_timeout_seconds: float = Field(default=90.0, ge=5.0, le=180.0)
    gemini_retry_backoff_seconds: float = Field(default=1.5, ge=0.0, le=10.0)
    gemini_max_audio_size_bytes: int = 15_728_640  # 15 MiB inline audio upload cap

    # AWS Strands Agents (open-source Python SDK; uses existing Gemini config with no AWS cloud services)
    strands_enabled: bool = False
    strands_timeout_seconds: float = Field(default=30.0, ge=5.0, le=120.0)
    strands_max_output_tokens: int = Field(default=1500, ge=256, le=4096)

    # Rate limiting & daily per-user AI cost safeguards
    rate_limit_enabled: bool = True
    rate_limit_backend: str = "memory"  # "memory" (single-process/dev) or "database" (multi-worker)
    rate_limit_bedrock_per_minute: int = 10
    rate_limit_transcribe_per_minute: int = 5
    rate_limit_gemini_per_minute: int = 6
    rate_limit_upload_per_minute: int = 20
    rate_limit_invitation_per_minute: int = 15
    rate_limit_auth_per_minute: int = 30
    bedrock_daily_quota_per_user: int = 100
    transcribe_daily_quota_per_user: int = 25
    gemini_daily_quota_per_user: int = 50

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def is_development(self) -> bool:
        return self.app_env.strip().lower() == "development"

    @property
    def is_staging(self) -> bool:
        return self.app_env.strip().lower() == "staging"

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def is_deployed(self) -> bool:
        return self.is_staging or self.is_production

    @property
    def docs_enabled(self) -> bool:
        if self.expose_api_docs is not None:
            return self.expose_api_docs
        return self.is_development

    @property
    def local_jwt_enabled(self) -> bool:
        """Return True when a non-empty local JWT signing secret is configured."""
        return bool(self.jwt_secret_key and self.jwt_secret_key.strip())

    @property
    def cognito_enabled(self) -> bool:
        """Return True when Amazon Cognito User Pool and App Client ID are configured."""
        return bool(
            self.cognito_user_pool_id
            and self.cognito_user_pool_id.strip()
            and self.cognito_app_client_id
            and self.cognito_app_client_id.strip()
        )

    @property
    def dev_auth_allowed(self) -> bool:
        """Development auth is permitted only in development when explicitly enabled."""
        return self.is_development and self.enable_dev_auth

    @property
    def s3_audio_enabled(self) -> bool:
        """Return True when an S3 audio bucket is configured."""
        return bool(self.s3_audio_bucket and self.s3_audio_bucket.strip())

    @property
    def transcribe_is_configured(self) -> bool:
        """Return True when Amazon Transcribe can read/write audio in configured S3 storage."""
        return bool(self.transcribe_enabled and self.s3_audio_enabled)

    @property
    def bedrock_is_configured(self) -> bool:
        """Return True when Amazon Bedrock is explicitly enabled with a model ID."""
        return bool(
            self.bedrock_enabled
            and self.bedrock_model_id
            and self.bedrock_model_id.strip()
        )

    @property
    def gemini_is_configured(self) -> bool:
        """Return True when Google Gemini audio extraction is enabled with an API key and model."""
        cleaned_key = (self.gemini_api_key or "").strip()
        return bool(
            self.gemini_enabled
            and cleaned_key
            and cleaned_key.lower() not in _WEAK_GEMINI_KEYS
            and self.gemini_model_id
            and self.gemini_model_id.strip()
            and not is_deprecated_gemini_model(self.gemini_model_id)
        )

    @property
    def strands_is_configured(self) -> bool:
        """Return True when Strands Agents Ask Dadi is enabled and existing Gemini config is ready."""
        return bool(self.strands_enabled and self.gemini_is_configured)

    @property
    def ai_extraction_enabled(self) -> bool:
        """Return True when either Gemini direct extraction or AWS Transcribe+Bedrock is ready."""
        return self.gemini_is_configured or (
            self.transcribe_is_configured and self.bedrock_is_configured
        )

    @property
    def aws_mode(self) -> str:
        """Report whether cloud integrations are configured or running locally."""
        if self.cognito_enabled and self.s3_audio_enabled:
            return "cognito-and-s3-configured"
        if self.cognito_enabled:
            return "cognito-configured"
        if self.s3_audio_enabled:
            return "s3-configured"
        if self.cognito_user_pool_id or self.s3_audio_bucket:
            return "aws-configured-pending-integration"
        if self.local_jwt_enabled:
            return "local-jwt-auth"
        return "local-foundation"


_WEAK_JWT_SECRETS = frozenset(
    {
        "changeme",
        "change-me",
        "secret",
        "dev-secret",
        "jwt-secret",
        "your-secret-key",
        "replace-with-a-random-secret-key-at-least-32-chars",
    }
)


_WEAK_GEMINI_KEYS = frozenset(
    {
        "changeme",
        "change-me",
        "your-api-key",
        "your-gemini-api-key",
        "replace-me",
    }
)

_DEPRECATED_GEMINI_MODEL_PREFIXES = (
    "gemini-1.0",
    "gemini-1.5",
    "gemini-2.0",
    "gemini-2.5",
)


def is_deprecated_gemini_model(model_id: str | None) -> bool:
    """Return True if a configured Gemini model ID belongs to deprecated 1.x/2.x generations."""
    if not model_id:
        return False
    normalized = model_id.strip().lower()
    if normalized.startswith("models/"):
        normalized = normalized[len("models/") :]
    return normalized.startswith(_DEPRECATED_GEMINI_MODEL_PREFIXES)


def validate_production_settings(settings: Settings) -> None:
    """Validate mandatory security and persistence settings in staging and production."""
    if not settings.is_deployed:
        return

    errors: list[str] = []
    if settings.debug:
        errors.append(f"DEBUG must be false when APP_ENV={settings.app_env}.")
    if settings.enable_dev_auth:
        errors.append(f"ENABLE_DEV_AUTH must be false when APP_ENV={settings.app_env}.")
    if settings.database_url.strip().lower().startswith("sqlite"):
        errors.append(
            f"SQLite DATABASE_URL is not permitted when APP_ENV={settings.app_env}; use PostgreSQL."
        )
    if settings.jwt_algorithm.strip().upper() != "HS256":
        errors.append("JWT_ALGORITHM must be HS256 for local JWT authentication.")
    if settings.jwt_access_token_expire_minutes < 1:
        errors.append("JWT_ACCESS_TOKEN_EXPIRE_MINUTES must be at least 1.")
    if settings.local_jwt_enabled:
        cleaned_secret = (settings.jwt_secret_key or "").strip()
        if len(cleaned_secret) < 32 or cleaned_secret.lower() in _WEAK_JWT_SECRETS:
            errors.append(
                "JWT_SECRET_KEY must be a strong secret of at least 32 characters."
            )
    if settings.is_production and not (settings.local_jwt_enabled or settings.cognito_enabled):
        errors.append(
            "Configure JWT_SECRET_KEY (at least 32 characters) or Cognito "
            "(COGNITO_USER_POOL_ID and COGNITO_APP_CLIENT_ID) in production."
        )
    if not settings.cors_origins:
        errors.append(
            f"CORS_ORIGINS must specify explicit allowed frontend origins when APP_ENV={settings.app_env}."
        )
    elif any(origin.strip() == "*" for origin in settings.cors_origins):
        errors.append("Wildcard '*' in CORS_ORIGINS is forbidden outside development.")
    if settings.gemini_enabled:
        cleaned_gemini_key = (settings.gemini_api_key or "").strip()
        if not cleaned_gemini_key or cleaned_gemini_key.lower() in _WEAK_GEMINI_KEYS:
            errors.append(
                "GEMINI_API_KEY must be configured when GEMINI_ENABLED=true."
            )
        if not (settings.gemini_model_id and settings.gemini_model_id.strip()):
            errors.append(
                "GEMINI_MODEL_ID must be configured when GEMINI_ENABLED=true."
            )
        elif is_deprecated_gemini_model(settings.gemini_model_id):
            errors.append(
                f"GEMINI_MODEL_ID '{settings.gemini_model_id}' is deprecated; use a current audio-capable model such as 'gemini-3.8-flash'."
            )

    if settings.strands_enabled and not settings.gemini_enabled:
        errors.append(
            "GEMINI_ENABLED must be true with a valid GEMINI_API_KEY and GEMINI_MODEL_ID when STRANDS_ENABLED=true."
        )

    if errors:
        raise RuntimeError(
            "Invalid deployment configuration: " + " ".join(errors)
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
