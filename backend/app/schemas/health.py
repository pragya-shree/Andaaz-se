from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str
    aws_mode: str
    ai_extraction_enabled: bool = False
    ai_provider: str | None = None
    strands_enabled: bool = False
    assistant_provider: str | None = None


class ReadinessResponse(BaseModel):
    status: str
    database: str
