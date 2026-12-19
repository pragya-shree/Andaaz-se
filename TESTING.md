# Andaaz Se — Testing Guide

## 1. Backend Tests (`pytest`)
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```
Includes:
- `tests/test_models_and_db.py`: Alembic `upgrade head -> downgrade base -> upgrade head` migrations (`0001`–`0004`).
- `tests/test_usp_workflows.py`: End-to-end 3-USP Kheer workflow, cross-family isolation (`404`), self-approval guard (`403`), Bedrock Converse JSON validation, SNS webhook auth & idempotency, and Lambda handler tests.
- `tests/test_local_auth.py`, `tests/test_cognito_auth.py`, `tests/test_families_and_invitations.py`, `tests/test_recipes.py`, `tests/test_audio.py`, `tests/test_transcribe.py`, `tests/test_extraction.py`, `tests/test_assistant.py`, `tests/test_production_readiness.py`.

## 2. Frontend Tests (`vitest`)
```powershell
cd frontend
npm test -- --run
```
Includes 18 test files (61 tests) covering auth (`local`, `cognito`, `development`), audio recording/upload/playback, recipe creation/editing, Family Circle, Ask Dadi, and the 3 USP tabs (`UspWorkflows.test.tsx`).

## 3. Production Build Check
```powershell
cd frontend
npm run build
```

## 4. Live AWS & PostgreSQL Tests
- Live PostgreSQL migration roundtrip (`TEST_POSTGRES_DATABASE_URL=... pytest`) requires a running PostgreSQL instance.
- Live AWS S3, Transcribe, Bedrock, Lambda, SNS, and Cognito tests require valid AWS credentials (`AWS_ACCESS_KEY_ID` / IAM role) and provisioned resources.
