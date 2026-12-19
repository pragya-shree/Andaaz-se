"""Comprehensive integration, security, and E2E workflow tests for the 3 flagship USPs, Lambda/SNS, and Bedrock adapters."""

import json
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import create_engine_from_url, get_db, init_db
from app.core.exceptions import InvalidOperationError
from app.main import create_app
from app.models.domain import AudioRecording, TranscriptionJob
from app.models.enums import AudioUploadStatus, TranscriptionStatus
from app.services.bedrock_service import (
    Boto3MissingMemoryAnalyzer,
    Boto3RecipeDebugger,
)
from lambda_handlers.audio_pipeline import handler as lambda_handler

_TEST_JWT_SECRET = "test-only-usp-jwt-signing-secret-with-more-than-32-bytes"


def _make_usp_env(tmp_path: Path) -> tuple[TestClient, sessionmaker[Session], Settings]:
    db_file = tmp_path / "usp_test.db"
    engine = create_engine_from_url(f"sqlite:///{db_file}")
    init_db(engine)
    session_local = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    settings = Settings(
        app_env="development",
        debug=False,
        enable_dev_auth=False,
        database_url=f"sqlite:///{db_file}",
        jwt_secret_key=_TEST_JWT_SECRET,
        rate_limit_backend="memory",
        sns_transcribe_topic_arn="arn:aws:sns:us-east-1:123456789012:andaaz-transcribe",
    )
    app = create_app(settings)

    def _override_db():
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app), session_local, settings


def _create_user_and_family(
    client: TestClient,
    *,
    email: str,
    name: str,
    family_name: str,
) -> tuple[dict[str, str], str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"name": name, "email": email, "password": "StrongPassword123!"},
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    fam = client.post(
        "/api/v1/families",
        json={"family_name": family_name, "require_owner_approval": False},
        headers=headers,
    )
    assert fam.status_code == 201, fam.text
    return headers, fam.json()["family_id"]


def _register_second_member_into_family(
    client: TestClient,
    *,
    owner_headers: dict[str, str],
    family_id: str,
    member_email: str,
    member_name: str,
) -> dict[str, str]:
    inv = client.post(
        f"/api/v1/families/{family_id}/invitations",
        json={"max_uses": 2, "expires_in_days": 7},
        headers=owner_headers,
    )
    assert inv.status_code == 201, inv.text
    invite_token = inv.json()["invitation_token"]

    reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": member_name,
            "email": member_email,
            "password": "StrongPassword123!",
        },
    )
    assert reg.status_code == 201, reg.text
    member_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    join = client.post(
        "/api/v1/invitations/accept",
        json={"token": invite_token, "relation": "Grandson"},
        headers=member_headers,
    )
    assert join.status_code == 201, join.text
    return member_headers


def test_full_three_usp_kheer_workflow_and_cross_family_isolation(
    tmp_path: Path,
) -> None:
    client, _session_local, _settings = _make_usp_env(tmp_path)
    # Family A: Dadi + Grandson
    dadi_headers, fam_a_id = _create_user_and_family(
        client,
        email="dadi.kheer@example.com",
        name="Kamla Dadi",
        family_name="Sharma Family",
    )
    grandson_headers = _register_second_member_into_family(
        client,
        owner_headers=dadi_headers,
        family_id=fam_a_id,
        member_email="aarav.kheer@example.com",
        member_name="Aarav",
    )

    # Family B: Outsider
    outsider_headers, _fam_b_id = _create_user_and_family(
        client,
        email="outsider@example.com",
        name="Outsider",
        family_name="Other Family",
    )

    # 1. Dadi creates Kheer recipe with subjective Hinglish phrases
    recipe_res = client.post(
        "/api/v1/recipes",
        json={
            "family_id": fam_a_id,
            "title": "Dadi's Chawal Ki Kheer",
            "original_language": "Hinglish",
            "original_transcript": "Ek mutthi chawal bhigo kar dheemi aanch par doodh aadha rehne tak pakao, jab tak khushboo na aaye.",
            "ingredients": [
                {
                    "name": "Basmati Rice",
                    "quantity": "Not specified",
                    "original_phrase": "Ek mutthi chawal",
                    "certainty": "EXPLICIT",
                    "display_order": 0,
                }
            ],
            "instructions": [
                {
                    "step_number": 1,
                    "instruction": "Doodh aadha rehne tak dheemi aanch par pakao jab tak achha ho jaaye.",
                }
            ],
        },
        headers=dadi_headers,
    )
    assert recipe_res.status_code == 201, recipe_res.text
    recipe_id = recipe_res.json()["recipe_id"]
    assert recipe_res.json()["transfer_status"] == "preserved"

    # Publish recipe so grandson can view it
    pub = client.post(
        f"/api/v1/recipes/{recipe_id}/transition",
        json={"target_status": "PUBLISHED"},
        headers=dadi_headers,
    )
    assert pub.status_code == 200, pub.text

    # 2. USP 1: Andaaz Calibration Engine (3 real samples -> observed range)
    cal_res = client.post(
        f"/api/v1/recipes/{recipe_id}/calibrations",
        json={
            "measurement_name": "mutthi",
            "original_expression": "Ek mutthi chawal",
            "unit": "grams",
            "initial_measurement": 42.0,
            "measurement_context": "Dadi's right-hand handful",
        },
        headers=dadi_headers,
    )
    assert cal_res.status_code == 201, cal_res.text
    cal_id = cal_res.json()["calibration_id"]
    assert cal_res.json()["sample_count"] == 1

    s2 = client.post(
        f"/api/v1/calibrations/{cal_id}/measurements",
        json={"value": 46.0},
        headers=dadi_headers,
    )
    assert s2.status_code == 200
    s3 = client.post(
        f"/api/v1/calibrations/{cal_id}/measurements",
        json={"value": 44.0},
        headers=dadi_headers,
    )
    assert s3.status_code == 200
    cal_data = s3.json()
    assert cal_data["sample_count"] == 3
    assert cal_data["observed_measurements"] == [42.0, 46.0, 44.0]
    assert cal_data["observed_minimum"] == 42.0
    assert cal_data["observed_maximum"] == 46.0
    assert cal_data["observed_average"] == 44.0

    ver = client.post(
        f"/api/v1/calibrations/{cal_id}/verify",
        json={"verification_status": "confirmed"},
        headers=dadi_headers,
    )
    assert ver.status_code == 200
    assert ver.json()["verification_status"] == "confirmed"
    assert ver.json()["provenance"] == "family_confirmed"

    # Sensory observation & Cooking event (correction)
    sens = client.post(
        f"/api/v1/recipes/{recipe_id}/sensory-observations",
        json={
            "sensory_type": "aroma",
            "original_expression": "jab tak khushboo na aaye",
            "contributor_explanation": "Sweet caramelized milk aroma without burnt smell.",
        },
        headers=dadi_headers,
    )
    assert sens.status_code == 201

    ev = client.post(
        f"/api/v1/recipes/{recipe_id}/cooking-events",
        json={
            "event_type": "correction",
            "description": "Sticky kheer happens if rice is not soaked or flame is too high.",
            "original_statement": "Chawal bhigo kar dheemi aanch par chalate raho warna chipak jaayega.",
        },
        headers=dadi_headers,
    )
    assert ev.status_code == 201
    event_id = ev.json()["event_id"]

    # 3. USP 2: Missing Memory Detector + deduplication + answer/decline/unknown
    ana1 = client.post(
        f"/api/v1/recipes/{recipe_id}/knowledge-analysis",
        headers=dadi_headers,
    )
    assert ana1.status_code == 200, ana1.text
    assert ana1.json()["generated_count"] >= 2
    questions = ana1.json()["questions"]

    # Re-running analysis must not duplicate existing questions
    ana2 = client.post(
        f"/api/v1/recipes/{recipe_id}/knowledge-analysis",
        headers=dadi_headers,
    )
    assert ana2.status_code == 200
    assert ana2.json()["generated_count"] == 0
    assert ana2.json()["skipped_duplicates_count"] == len(questions)

    # Answer first question, decline second
    ans = client.post(
        f"/api/v1/knowledge-questions/{questions[0]['question_id']}/answer",
        json={"response_text": "Creamy off-white colour and coats the back of the spoon."},
        headers=dadi_headers,
    )
    assert ans.status_code == 200
    assert ans.json()["status"] == "answered"
    assert ans.json()["resolved_at"] is not None

    dec = client.post(
        f"/api/v1/knowledge-questions/{questions[1]['question_id']}/decline",
        json={"reason": "Already covered in calibration"},
        headers=dadi_headers,
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "declined"

    # 4. USP 3: Recipe Debugger (Grandson cooks, gets sticky kheer, Dadi reviews)
    att_res = client.post(
        f"/api/v1/recipes/{recipe_id}/cookback",
        json={
            "equipment_context": "Thin steel pan on high flame",
            "ingredients_used": ["Basmati Rice", "Milk"],
            "actual_quantities": {"Basmati Rice": "1 mutthi"},
            "actual_steps": ["Boiled milk on high flame and added dry rice"],
            "observed_outcome": "Kheer turned sticky and stuck to the bottom",
        },
        headers=grandson_headers,
    )
    assert att_res.status_code == 201, att_res.text
    attempt_id = att_res.json()["attempt_id"]

    # Recipe transfer status is now "recreated"
    rec_after_attempt = client.get(f"/api/v1/recipes/{recipe_id}", headers=dadi_headers)
    assert rec_after_attempt.json()["transfer_status"] == "recreated"

    # Run Recipe Debugger -> must cite Dadi's recorded CookingEvent
    dbg = client.post(
        f"/api/v1/cookback/{attempt_id}/debug",
        headers=grandson_headers,
    )
    assert dbg.status_code == 200, dbg.text
    findings = dbg.json()["findings"]
    assert any(f["supporting_event_id"] == event_id for f in findings)

    # Grandson cannot self-approve his own attempt
    self_rev = client.post(
        f"/api/v1/cookback/{attempt_id}/review",
        json={"review_status": "approved"},
        headers=grandson_headers,
    )
    assert self_rev.status_code == 403

    # Dadi (owner & contributor) approves -> transfer_status becomes "family_verified"
    dadi_rev = client.post(
        f"/api/v1/cookback/{attempt_id}/review",
        json={"review_status": "approved", "review_notes": "Much better on second try!"},
        headers=dadi_headers,
    )
    assert dadi_rev.status_code == 200
    assert dadi_rev.json()["review_status"] == "approved"

    rec_verified = client.get(f"/api/v1/recipes/{recipe_id}", headers=dadi_headers)
    assert rec_verified.json()["transfer_status"] == "family_verified"

    # Context adaptation leaves original recipe immutable
    adp = client.post(
        f"/api/v1/recipes/{recipe_id}/adaptations",
        json={
            "source_context": "Gas stove",
            "target_context": "Induction 600W",
            "use_ai": True,
        },
        headers=grandson_headers,
    )
    assert adp.status_code == 201
    assert adp.json()["verification_status"] == "unreviewed"

    # 5. Cross-family isolation checks (Outsider must get 404 on everything)
    assert client.get(f"/api/v1/recipes/{recipe_id}/calibrations", headers=outsider_headers).status_code == 404
    assert client.post(f"/api/v1/recipes/{recipe_id}/knowledge-analysis", headers=outsider_headers).status_code == 404
    assert client.get(f"/api/v1/recipes/{recipe_id}/cookback", headers=outsider_headers).status_code == 404
    assert client.post(f"/api/v1/cookback/{attempt_id}/debug", headers=outsider_headers).status_code == 404
    assert client.post(f"/api/v1/cookback/{attempt_id}/review", json={"review_status": "approved"}, headers=outsider_headers).status_code == 404


def test_bedrock_usp_adapters_validate_json_and_handle_errors() -> None:
    settings = Settings(bedrock_enabled=True, bedrock_model_id="anthropic.claude-3-haiku-20240307-v1:0")

    class _FakeMalformedClient:
        def converse(self, **_kwargs):
            return {"output": {"message": {"content": [{"text": "not json at all"}]}}}

    analyzer = Boto3MissingMemoryAnalyzer(settings, bedrock_client=_FakeMalformedClient())
    try:
        analyzer.analyze_recipe(recipe_context="test", existing_questions=[])
        assert False, "Expected InvalidOperationError"
    except InvalidOperationError:
        pass

    class _FakeValidDebugClient:
        def converse(self, **_kwargs):
            payload = {
                "summary": "Insufficient details provided.",
                "has_sufficient_evidence": False,
                "follow_up_questions": ["What flame level did you use?"],
                "findings": [
                    {
                        "deviation_type": "insufficient_evidence",
                        "instruction_step_number": None,
                        "expected_instruction": None,
                        "reported_action": "Sticky result",
                        "possible_explanation": "Need heat level details.",
                        "supporting_event_id": None,
                        "evidence_level": "insufficient_evidence",
                    }
                ],
            }
            return {"output": {"message": {"content": [{"text": json.dumps(payload)}]}}}

    debugger = Boto3RecipeDebugger(settings, bedrock_client=_FakeValidDebugClient())
    res = debugger.debug_attempt(recipe_evidence_context="Kheer", attempt_context="Sticky")
    assert res.payload.has_sufficient_evidence is False
    assert res.payload.follow_up_questions == ["What flame level did you use?"]


def test_sns_webhook_auth_and_idempotency_and_lambda_handler(
    tmp_path: Path,
) -> None:
    client, session_local, _settings = _make_usp_env(tmp_path)
    db_session = session_local()
    # Unauthenticated SNS request must be rejected with 403
    unauth = client.post(
        "/api/v1/audio/sns/transcribe-complete",
        json={"Type": "Notification", "Message": "{}"},
    )
    assert unauth.status_code == 403

    # Seed a user, family, audio, and transcription job
    headers, fam_id = _create_user_and_family(
        client,
        email="sns.user@example.com",
        name="SNS User",
        family_name="SNS Family",
    )
    me = client.get("/api/v1/auth/me", headers=headers).json()["user"]

    rec = AudioRecording(
        family_id=fam_id,
        uploader_id=me["user_id"],
        object_key=f"families/{fam_id}/test.mp3",
        original_filename="test.mp3",
        content_type="audio/mpeg",
        declared_size_bytes=1024,
        verified_size_bytes=1024,
        status=AudioUploadStatus.CONFIRMED,
    )
    db_session.add(rec)
    db_session.flush()

    job = TranscriptionJob(
        audio_id=rec.audio_id,
        family_id=fam_id,
        requested_by=me["user_id"],
        aws_job_name="andaaz-test-job-1",
        language_code="hi-IN",
        status=TranscriptionStatus.IN_PROGRESS,
    )
    db_session.add(job)
    db_session.commit()

    sns_payload = {
        "Type": "Notification",
        "TopicArn": "arn:aws:sns:us-east-1:123456789012:andaaz-transcribe",
        "SigningCertURL": "https://sns.us-east-1.amazonaws.com/SimpleNotificationService-test.pem",
        "Message": json.dumps(
            {
                "TranscriptionJobName": "andaaz-test-job-1",
                "TranscriptionJobStatus": "COMPLETED",
                "TranscriptText": "Ek mutthi chawal",
            }
        ),
    }
    r1 = client.post("/api/v1/audio/sns/transcribe-complete", json=sns_payload)
    assert r1.status_code == 200, r1.text
    assert r1.json()["status"] == "completed"

    # Duplicate delivery must be idempotent
    r2 = client.post("/api/v1/audio/sns/transcribe-complete", json=sns_payload)
    assert r2.status_code == 200
    assert r2.json()["status"] == "already_processed"
    db_session.close()

    # Lambda handler smoke test for S3 + SNS records
    out = lambda_handler(
        {
            "Records": [
                {
                    "eventSource": "aws:s3",
                    "s3": {"bucket": {"name": "b"}, "object": {"key": "k.mp3"}},
                },
                {
                    "eventSource": "aws:sns",
                    "Sns": {
                        "MessageId": "m-1",
                        "TopicArn": "arn:aws:sns:us-east-1:123:t",
                        "Message": json.dumps(
                            {
                                "TranscriptionJobName": "job-x",
                                "TranscriptionJobStatus": "FAILED",
                            }
                        ),
                    },
                },
            ]
        },
        None,
    )
    assert out == {"processed": 2, "errors": 0}
