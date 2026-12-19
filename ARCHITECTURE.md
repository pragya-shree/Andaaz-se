# Andaaz Se — System Architecture

## End-to-End Architecture

```mermaid
flowchart LR
    User["Family Cook / Grandchild (React + Vite SPA)"] -->|HTTPS + JWT / Cognito| API["FastAPI Backend (Python)"]
    API -->|SQLAlchemy + Alembic| DB[("PostgreSQL / SQLite")]
    User -->|Presigned PUT / GET| S3[("Private Amazon S3 Bucket")]
    API -->|Boto3 Presign / Head / Delete| S3
    API -->|Start / Poll Job| Transcribe["Amazon Transcribe (hi-IN / en-IN)"]
    S3 -->|ObjectCreated Event| Lambda["AWS Lambda (audio_pipeline.py)"]
    Transcribe -->|Job State Change| SNS["Amazon SNS Topic"]
    SNS -->|Verified Notification| Lambda
    Lambda -->|Signed Webhook| API
    API -->|Converse API| Bedrock["Amazon Bedrock (Extraction, Missing Memory, Debugger, Ask Dadi)"]
    API -->|EMF Metrics & Redacted JSON Logs| CW["Amazon CloudWatch"]
    Lambda -->|Logs & EMF Metrics| CW
```

## Integration Verification Status

| Component | Implementation Status | Verification Status |
| :--- | :--- | :--- |
| React + Vite Frontend (3 USPs) | Implemented | Verified locally (`tsc -b && vite build`, 61 Vitest tests) |
| FastAPI + SQLAlchemy + Alembic (`0001`–`0004`) | Implemented | Verified locally (SQLite + PostgreSQL DDL generation) |
| Local Argon2id + JWT Auth | Implemented | Verified locally via API integration tests |
| Amazon Cognito Auth | Implemented (optional) | Verified with unit/mock tests; live User Pool not provisioned |
| Amazon S3 Private Storage | Implemented | Verified with mocked Boto3 tests; live bucket not provisioned |
| Amazon Transcribe | Implemented | Verified with mocked Boto3 tests; live job not executed |
| Amazon Bedrock (Converse API) | Implemented | Verified with mocked Boto3 tests; live model not invoked |
| AWS Lambda + SNS Webhook | Implemented | Verified locally (handler + idempotent webhook tests); not deployed to AWS |
| CloudWatch EMF + Budgets | Implemented / Documented | EMF log format implemented; AWS console alarms pending deployment |
