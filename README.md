# Andaaz Se — Preserving Intergenerational Family Cooking Knowledge

**Andaaz Se** is not another AI recipe generator or digital cookbook. Its mission is to preserve the undocumented cooking knowledge of one generation and make it understandable, reproducible, and transferable to the next.

Traditional family recipes rely on subjective, lived expressions—*"ek mutthi chawal"*, *"thoda sa namak"*, *"doodh aadha rehne tak pakao"*, *"jab tak khushboo na aaye"*—that make sense to the original cook but are hard to recreate without cooking beside them.

---

## The Three Flagship USPs

1. **Andaaz Calibration Engine**
   - Calibrates personal measurements (`mutthi`, `chutki`, `katori`) from multiple real observations.
   - Displays the observed range (`min – max`), average, and sample count (`n`), while preserving the original spoken phrase and contributor provenance—never treating one person's handful as a universal unit.
   - Captures sensory cues (colour, aroma, texture, consistency, sound) and family cooking evidence events.
2. **Missing Memory Detector**
   - Analyzes recipe transcripts and instructions to spot vague phrases, missing quantities, and unexplained techniques.
   - Generates targeted, non-repetitive follow-up questions (`pending`, `answered`, `declined`, `unknown`).
   - Attaches contributor explanations directly to the original instruction while keeping the original recipe intact.
3. **Recipe Debugger**
   - Records a second family member's cook-back attempt (equipment, actual quantities, actual steps, observed outcome).
   - Compares the attempt against original instructions, calibrations, sensory cues, and family-confirmed correction events.
   - Clearly distinguishes `family_confirmed` evidence from `general_hypothesis` or `insufficient_evidence`, and supports family reviewer approval (`Preserved` -> `Recreated` -> `Family-Verified`).

---

## Architecture & AWS Services

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full Mermaid diagram and verification matrix, and [AWS_SETUP.md](AWS_SETUP.md) for IAM, S3, Transcribe, Bedrock, Lambda, SNS, CloudWatch, and Budgets setup.

- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS v4, React Router v7 (`frontend/`).
- **Backend:** FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic (`0001`–`0004`), PostgreSQL & SQLite (`backend/`).
- **AWS Integrations (Boto3):**
  - **Amazon S3:** Private family audio bucket with SigV4 presigned upload/playback URLs and orphan cleanup.
  - **Amazon Transcribe:** Asynchronous Hindi/Hinglish/English transcription jobs.
  - **Amazon Bedrock (Converse API):** Structured recipe extraction, Missing Memory Detector, Recipe Debugger, Context Adaptation, and grounded Ask Dadi Q&A.
  - **AWS Lambda + Amazon SNS:** Asynchronous S3/Transcribe completion pipeline (`backend/lambda_handlers/audio_pipeline.py` & `POST /api/v1/audio/sns/transcribe-complete`).
  - **Amazon Cognito (Optional):** User Pool JWT validation alongside backend-managed Argon2id + HS256 JWT auth.
  - **Amazon CloudWatch + AWS Budgets:** Structured redacted JSON logging, EMF metrics (`app/core/observability.py`), and cost-protection alarms.

---

## Local Setup

### Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### Frontend
```powershell
cd frontend
npm install
copy .env.example .env
npm run dev
```

---

## Running Tests & Production Build

See [TESTING.md](TESTING.md) for full details.
- **Backend:** `cd backend && .\.venv\Scripts\python.exe -m pytest -q`
- **Frontend:** `cd frontend && npm test -- --run`
- **Frontend Production Build:** `cd frontend && npm run build`

---

## 3-Minute Hackathon Demo Script (Kheer Workflow)

1. **Dadi preserves her Kheer recipe:** Sign in as Dadi, record/enter *"Dadi's Chawal Ki Kheer"* with *"Ek mutthi chawal"* and *"Doodh aadha rehne tak pakao jab tak achha ho jaaye"*.
2. **Missing Memory Detector:** Open the **Missing Memory Detector** tab, click **Detect Missing Knowledge**, and answer *"What colour and aroma signal that this step is ready?"*
3. **Andaaz Calibration:** Open the **Andaaz Calibration** tab, record 3 real handful samples (e.g., `42g`, `44g`, `46g`), and confirm the observed range (`42 – 46 grams`, `n = 3`). Add a family correction note for sticky kheer.
4. **Grandchild recreates & debugs:** Sign in as Aarav, open the **Recipe Debugger** tab, log a cook-back attempt (*"Kheer turned sticky on high flame"*), and click **Run Recipe Debugger** to surface Dadi's matching family correction.
5. **Family Review:** Dadi reviews and approves the recreation, promoting the recipe badge from `Recreated` to `Family-Verified`.
