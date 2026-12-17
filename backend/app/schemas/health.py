from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str
    aws_mode: str


class ReadinessResponse(BaseModel):
    status: str
    database: str
