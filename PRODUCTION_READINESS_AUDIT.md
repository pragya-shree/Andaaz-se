# Andaaz Se — Production Readiness Audit & Remediation Status

**Initial Audit Date:** 2026-12-17  
**Remediation Update Date:** 2026-12-17  
**Scope:** Full inspection and application-level remediation across `D:\Recipe` (Frontend, Backend, Database/Migrations, Security, Rate Limiting, AWS Adapters, Testing, and Documentation).

---

## 1. Overall Readiness Assessment

**Verdict: APPLICATION-CODE & TESTING READY FOR STAGED CLOUD DEPLOYMENT**  
*(Infrastructure provisioning—managed PostgreSQL, AWS Cognito User Pool, private S3 bucket, IAM roles, and DNS—remains an operational prerequisite.)*

All Critical and High-priority code, database-migration, authentication, security-hardening, rate-limiting, media-integrity, and UI onboarding gaps identified in the initial audit have now been **implemented and verified**.

---

## 2. Remediation Summary (Completed vs. Operational Prerequisites)

### Implemented in Application Code & Tests
| Audit ID | Area | Remediation Implemented | Verified By |
| :--- | :--- | :--- | :--- |
| **C-1 / C-2** | **PostgreSQL & Alembic** | Added `psycopg[binary]>=3.2.0`, `alembic>=1.14.0`, PostgreSQL URL normalization (`postgres://` / `postgresql://` -> `postgresql+psycopg://`), connection pooling (`pool_pre_ping`), SQLite `WAL` + `busy_timeout`, `alembic.ini`, `alembic/env.py`, and migrations `0001_initial_schema`, `0002_rate_limit_buckets`, & `0003_local_auth_credentials`. Production startup skips `Base.metadata.create_all()`. | Alembic offline PostgreSQL DDL generation + SQLite `upgrade head -> downgrade base -> upgrade head` (`test_alembic_upgrade_and_downgrade_migrations`) |
| **C-3** | **Auth (Local JWT + Optional Cognito)** | Added backend-managed email/password registration & login (`argon2-cffi` Argon2id + HS256 JWT + `token_version` revocation via `/api/v1/auth/{register,login,change-password}`), while preserving optional `cognito-idp:GetUser` attribute resolution, `email_verified=True` checks, and `User.name` preservation. | `test_local_auth.py` (6 tests), `test_cognito_auth.py` (4 tests), `localAuth.test.tsx` (Vitest) |
| **C-4** | **Rate Limiting & Quotas** | Added configurable sliding-window memory & multi-worker database rate limiters (`RateLimitBucket`, HTTP `429` + `Retry-After`) and daily per-user Bedrock/Transcribe quotas applied as FastAPI dependencies *before* AWS service instantiation. | `test_rate_limiting_returns_429_and_resets_across_database_backend` |
| **C-5** | **Invitation Onboarding UI** | Standardized shareable invitation URLs to `/join?family=<id>&token=<token>`, preserved `/join?...` redirect through `LoginPage`, built `JoinFamilyPage.tsx` using `validateInvitation`/`validateInvitationBySecret` and `acceptInvitation`/`acceptInvitationBySecret`, and handled `PENDING` owner-approval wait/refresh and `REVOKED`/`EXPIRED`/exhausted states. | `JoinFamilyPage.test.tsx` (Vitest) |
| **H-1 / H-5** | **Production Config & Security** | Set `DEBUG=false`, `TRANSCRIBE_ENABLED=false`, and `BEDROCK_ENABLED=false` by default; disabled `/docs`, `/redoc`, and `/openapi.json` outside development; restricted CORS methods/headers; enforced `validate_production_settings()` fail-fast checks; added `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Cache-Control`, `HSTS` (prod), JSON body size limits (`413`), and `/api/v1/health/ready` DB probe. | `test_production_config_validation_and_hardened_startup`, `test_readiness_endpoint_reports_database_state` |
| **H-2 / H-4** | **Recipe, Audio & S3 Integrity** | Removed `audio_reference` and `original_transcript` from `RecipeUpdateRequest` (`422` if patched); implemented reference-checked S3 deletion on recipe/audio deletion (`S3AudioStorage.delete_object`), `DELETE /api/v1/audio/{audio_id}`, `POST /api/v1/audio/cleanup-pending` for abandoned `PENDING` uploads, and `?async_job=true` HTTP `202` Bedrock extraction + polling to avoid API Gateway 29s timeouts. | `test_recipe_patch_forbids_overwriting_audio_reference_or_transcript`, `test_audio_deletion_s3_cleanup_and_orphan_prevention`, `test_async_bedrock_extraction_endpoint_returns_202_and_completes` |
| **H-3** | **Invitation Concurrency** | Replaced in-memory increment with atomic conditional SQL `UPDATE` (`uses_count < max_uses`, `expires_at > now`, valid status) in `SQLAlchemyInvitationRepository.consume_use_atomically`. | `test_atomic_invitation_max_uses_under_concurrent_acceptance` |
| **M-2 / L-3** | **Frontend Bundling & SPA** | Added `manualChunks` in `frontend/vite.config.ts` (`index` chunk reduced to ~377 KB, 0 Vite warnings) and added `frontend/public/_redirects` for SPA routing. | `npm run build` (`tsc -b && vite build`) |

### Remaining Limitations & Operational Blockers Before Public Launch
1. **No Live PostgreSQL Server Tested Locally:** `psql` / PostgreSQL is not installed in the local Windows workspace, so `test_postgresql_migrations_and_roundtrip` skipped cleanly (though Alembic SQLite roundtrips and PostgreSQL static DDL SQL generation ran and passed). **Must run `alembic upgrade head` and `TEST_POSTGRES_DATABASE_URL=... pytest` against target Postgres before go-live.**
2. **AWS Resources Not Provisioned:** No Cognito User Pool, S3 bucket, IAM roles, Transcribe access, or Bedrock model access exist yet; all live AWS tests wait on provisioning.
3. **Playwright Package Not Added:** Browser verification was performed via automated browser driving rather than adding a Playwright dependency (`@playwright/test`) to `frontend/package.json`.

---

## 3. Database Migration & Local Commands

### Database Migrations (`backend/`)
- Apply latest schema:
  `alembic upgrade head`
- Preview PostgreSQL DDL without connecting:
  `alembic upgrade head --sql`
- Verify rollback / clean downgrade:
  `alembic downgrade base`

### Local Development Commands
- Backend (`backend/`): `.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8010`
- Frontend (`frontend/`): `npm run dev` (or `--port 5174`)

---

## 4. Production Environment Variables

### Backend (`APP_ENV=production`)
- `APP_ENV=production`
- `DEBUG=false`
- `ENABLE_DEV_AUTH=false`
- `EXPOSE_API_DOCS=false`
- `DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:5432/<dbname>?sslmode=require`
- `CORS_ORIGINS=["https://<your-frontend-domain>"]`
- `JWT_SECRET_KEY=<random-secret-at-least-32-chars>` (generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`)
- `JWT_ALGORITHM=HS256`
- `JWT_ACCESS_TOKEN_EXPIRE_MINUTES=60`
- `JWT_ISSUER=andaaz-se-api`
- `JWT_AUDIENCE=andaaz-se-client`
- `RATE_LIMIT_ENABLED=true`
- `RATE_LIMIT_BACKEND=database` (shared across workers without paid Redis)
- `RATE_LIMIT_BEDROCK_PER_MINUTE=10`
- `RATE_LIMIT_TRANSCRIBE_PER_MINUTE=5`
- `RATE_LIMIT_UPLOAD_PER_MINUTE=20`
- `RATE_LIMIT_INVITATION_PER_MINUTE=15`
- `RATE_LIMIT_AUTH_PER_MINUTE=30`
- `BEDROCK_DAILY_QUOTA_PER_USER=100`
- `TRANSCRIBE_DAILY_QUOTA_PER_USER=25`
- `AWS_REGION=us-east-1`
- `COGNITO_USER_POOL_ID=` (optional; leave blank when using backend-managed email/password JWT auth)
- `COGNITO_APP_CLIENT_ID=` (optional; leave blank when using backend-managed email/password JWT auth)
- `S3_AUDIO_BUCKET=` (optional; leave blank until S3 is provisioned)
- `PENDING_AUDIO_CLEANUP_HOURS=24`
- `TRANSCRIBE_ENABLED=false` (set `true` only after AWS Budget alarms)
- `BEDROCK_ENABLED=false` & `BEDROCK_MODEL_ID=` (set only after AWS Budget alarms)
- `GEMINI_ENABLED=false`, `GEMINI_API_KEY=`, `GEMINI_MODEL_ID=gemini-3.8-flash`, `GEMINI_MAX_AUDIO_SIZE_BYTES=15728640`, `RATE_LIMIT_GEMINI_PER_MINUTE=6`, `GEMINI_DAILY_QUOTA_PER_USER=50` (optional free-tier Google Gemini direct audio extraction; obtain API key at `https://aistudio.google.com/apikey` without billing and verify availability via `GET /api/v1/audio/ai-model-check`)

### Frontend (Build-Time Vite Variables)
- `VITE_API_BASE_URL=https://<your-backend-domain>/api/v1`
- `VITE_ENABLE_DEV_AUTH=false`
- `VITE_AUTH_MODE=local`
- `VITE_AWS_REGION=us-east-1`
- `VITE_COGNITO_USER_POOL_ID=` (optional; leave blank for backend email/password JWT login)
- `VITE_COGNITO_USER_POOL_CLIENT_ID=` (optional; leave blank for backend email/password JWT login)

---

## 5. Recommended Free / Low-Cost Deployment Architecture & Cost Safeguards

1. **Frontend (Static SPA): Cloudflare Pages** (Root directory: `frontend`, Build command: `npm run build`, Build output directory: `dist`, SPA fallback via `frontend/public/_redirects` copied into `frontend/dist/_redirects`).
2. **Backend (FastAPI Web Service — Staging/Production): Render Free Web Service** (Root directory: `backend`, Runtime: `Python 3`, Build command: `pip install --upgrade pip && pip install -r requirements.txt`, Start command: `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`, Health Check Path: `/api/v1/health/ready`).
   - **Render Free Memory Constraint (512 MB RAM):** Run a single Uvicorn worker only (no `--workers > 1`). Traced Python heap at `APP_ENV=staging` startup measured `71.82 MB` (`tracemalloc`), leaving comfortable headroom under 512 MB OS RSS. Pin `PYTHON_VERSION=3.12.8` to ensure prebuilt binary Linux wheels during `pip install`.
   - **Staging Mode (`APP_ENV=staging`):** Implemented in `backend/app/core/config.py` and `backend/app/main.py` (`is_staging` / `is_deployed`) alongside `backend/alembic.ini` (`path_separator = os`) and hardened `.gitignore`. Staging enforces `DEBUG=false`, `ENABLE_DEV_AUTH=false`, non-SQLite `DATABASE_URL`, non-wildcard `CORS_ORIGINS`, HSTS (`Strict-Transport-Security`), hidden OpenAPI docs, `RATE_LIMIT_BACKEND=database`, and `TRANSCRIBE_ENABLED=false` / `BEDROCK_ENABLED=false`, while leaving `COGNITO_ENABLED` optional until Cognito is provisioned.
3. **Database (Managed PostgreSQL): Neon Free Tier**
   - `normalize_database_url()` converts `postgres://` and `postgresql://` URLs (including Neon `?sslmode=require&channel_binding=require` pooled/direct URLs) to `postgresql+psycopg://` with `pool_pre_ping=True`, `pool_size=5`, and `max_overflow=10`.
   - **Verification status:** Offline Alembic PostgreSQL DDL generation (`alembic upgrade head --sql`) and SQLAlchemy `postgresql+psycopg` engine initialization were verified locally; **live PostgreSQL runtime execution has NOT been performed yet** (awaits Neon provisioning).
4. **Cost-Sensitive AWS Services (Must Remain Disabled Until Approved + Budgeted):**
   - **Amazon Bedrock:** No Always-Free tier; pay-per-token. Keep `BEDROCK_ENABLED=false` until AWS Billing Alarms and IAM least-privilege (`bedrock:InvokeModel` on chosen model ARN) are active.
   - **Amazon Transcribe:** New accounts only get 60 mins/month during first 12 months (~$0.024/min afterward). Keep `TRANSCRIBE_ENABLED=false` until approved.
   - **Amazon Cognito:** Keep SMS MFA disabled to avoid per-SMS charges (email OTP only).
   - **Amazon S3:** Configure Block All Public Access, Bucket CORS (`PUT`/`GET`/`Content-Type`), and a 7-day incomplete/pending prefix cleanup lifecycle policy alongside app-level `POST /api/v1/audio/cleanup-pending`.

---

## 6. Step-by-Step Deployment Plan (Staged)

1. Provision managed **Neon PostgreSQL** and obtain the `postgresql://...` connection string (do not commit credentials).
2. Deploy **Backend** on **Render** (`Root Directory: backend`, `APP_ENV=production`, `PYTHON_VERSION=3.12.8`, `DEBUG=false`, `ENABLE_DEV_AUTH=false`, `DATABASE_URL=<neon-url>`, `JWT_SECRET_KEY=<32+-char-random-secret>`, `CORS_ORIGINS=["https://<your-pages-project>.pages.dev"]`, `RATE_LIMIT_ENABLED=true`, `RATE_LIMIT_BACKEND=database`, `TRANSCRIBE_ENABLED=false`, `BEDROCK_ENABLED=false`, `AWS_REGION=us-east-1`). Verify `GET /api/v1/health/ready` returns `200 {"status": "ready", "database": "connected"}` and live PostgreSQL migrations (`0001`–`0003`) succeed.
3. Deploy **Frontend** on **Cloudflare Pages** (`Root directory: frontend`, `Build command: npm run build`, `Build output directory: dist`, `VITE_API_BASE_URL=https://<your-render-service>.onrender.com/api/v1`, `VITE_ENABLE_DEV_AUTH=false`, `VITE_AUTH_MODE=local`). Users can immediately register and sign in with email & password without any AWS account or billing setup.
4. *(Optional future AWS stage)* Provision **Amazon Cognito User Pool** / **S3 bucket** + **AWS Billing Alarms** ($1 / $5 / $10 thresholds) if migrating auth or enabling audio uploads later.
5. *(Optional future AWS stage)* After explicit cost sign-off, enable `TRANSCRIBE_ENABLED=true` and `BEDROCK_ENABLED=true` + `BEDROCK_MODEL_ID`, verifying `?async_job=true` extraction and Ask Dadi quotas.
