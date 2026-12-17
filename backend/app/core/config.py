from functools import lru_cache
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
    dynamodb_table_prefix: str = "andaaz_se_"

    # Rate limiting & daily per-user AI cost safeguards
    rate_limit_enabled: bool = True
    rate_limit_backend: str = "memory"  # "memory" (single-process/dev) or "database" (multi-worker)
    rate_limit_bedrock_per_minute: int = 10
    rate_limit_transcribe_per_minute: int = 5
    rate_limit_upload_per_minute: int = 20
    rate_limit_invitation_per_minute: int = 15
    rate_limit_auth_per_minute: int = 30
    bedrock_daily_quota_per_user: int = 100
    transcribe_daily_quota_per_user: int = 25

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
        return "local-foundation"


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
    if settings.is_production and not settings.cognito_enabled:
        errors.append(
            "COGNITO_USER_POOL_ID and COGNITO_APP_CLIENT_ID must be configured in production."
        )
    if not settings.cors_origins:
        errors.append(
            f"CORS_ORIGINS must specify explicit allowed frontend origins when APP_ENV={settings.app_env}."
        )
    elif any(origin.strip() == "*" for origin in settings.cors_origins):
        errors.append("Wildcard '*' in CORS_ORIGINS is forbidden outside development.")

    if errors:
        raise RuntimeError(
            "Invalid deployment configuration: " + " ".join(errors)
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
