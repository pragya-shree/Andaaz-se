"""Add USP domain tables: calibrations, sensory observations, knowledge questions, cooking events, cookback attempts, debugging findings, and adaptation records.

Revision ID: 0004_andaaz_usp_models
Revises: 0003_local_auth_credentials
Create Date: 2026-12-19 12:30:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_andaaz_usp_models"
down_revision: Union[str, Sequence[str], None] = "0003_local_auth_credentials"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "measurement_calibrations",
        sa.Column("calibration_id", sa.String(length=36), nullable=False),
        sa.Column("contributor_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("recipe_id", sa.String(length=36), nullable=True),
        sa.Column("instruction_id", sa.String(length=36), nullable=True),
        sa.Column("measurement_name", sa.String(length=120), nullable=False),
        sa.Column("original_expression", sa.String(length=255), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.Column("observed_measurements_json", sa.Text(), nullable=False),
        sa.Column("observed_minimum", sa.Float(), nullable=False),
        sa.Column("observed_maximum", sa.Float(), nullable=False),
        sa.Column("observed_average", sa.Float(), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("measurement_context", sa.Text(), nullable=True),
        sa.Column("evidence_reference", sa.String(length=512), nullable=True),
        sa.Column("provenance", sa.String(length=32), nullable=False),
        sa.Column("verification_status", sa.String(length=20), nullable=False),
        sa.Column("verified_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("sample_count >= 1", name="ck_calibration_sample_count_positive"),
        sa.CheckConstraint(
            "observed_minimum <= observed_maximum",
            name="ck_calibration_min_le_max",
        ),
        sa.ForeignKeyConstraint(["contributor_id"], ["users.user_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["instruction_id"], ["recipe_instructions.instruction_id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.recipe_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["verified_by"], ["users.user_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("calibration_id"),
    )
    op.create_index(
        "ix_calibrations_family_contributor",
        "measurement_calibrations",
        ["family_id", "contributor_id"],
    )
    op.create_index(
        "ix_measurement_calibrations_contributor_id",
        "measurement_calibrations",
        ["contributor_id"],
    )
    op.create_index(
        "ix_measurement_calibrations_family_id", "measurement_calibrations", ["family_id"]
    )
    op.create_index(
        "ix_measurement_calibrations_recipe_id", "measurement_calibrations", ["recipe_id"]
    )
    op.create_index(
        "ix_measurement_calibrations_instruction_id",
        "measurement_calibrations",
        ["instruction_id"],
    )
    op.create_index(
        "ix_measurement_calibrations_verification_status",
        "measurement_calibrations",
        ["verification_status"],
    )

    op.create_table(
        "sensory_observations",
        sa.Column("observation_id", sa.String(length=36), nullable=False),
        sa.Column("recipe_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("instruction_id", sa.String(length=36), nullable=True),
        sa.Column("contributor_id", sa.String(length=36), nullable=False),
        sa.Column("sensory_type", sa.String(length=24), nullable=False),
        sa.Column("original_expression", sa.String(length=255), nullable=False),
        sa.Column("contributor_explanation", sa.Text(), nullable=True),
        sa.Column("observable_description", sa.Text(), nullable=True),
        sa.Column("audio_reference", sa.String(length=512), nullable=True),
        sa.Column("provenance", sa.String(length=32), nullable=False),
        sa.Column("verification_status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["contributor_id"], ["users.user_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["instruction_id"], ["recipe_instructions.instruction_id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.recipe_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("observation_id"),
    )
    op.create_index(
        "ix_sensory_recipe_family", "sensory_observations", ["recipe_id", "family_id"]
    )
    op.create_index(
        "ix_sensory_observations_recipe_id", "sensory_observations", ["recipe_id"]
    )
    op.create_index(
        "ix_sensory_observations_family_id", "sensory_observations", ["family_id"]
    )
    op.create_index(
        "ix_sensory_observations_instruction_id",
        "sensory_observations",
        ["instruction_id"],
    )
    op.create_index(
        "ix_sensory_observations_contributor_id",
        "sensory_observations",
        ["contributor_id"],
    )
    op.create_index(
        "ix_sensory_observations_verification_status",
        "sensory_observations",
        ["verification_status"],
    )

    op.create_table(
        "knowledge_questions",
        sa.Column("question_id", sa.String(length=36), nullable=False),
        sa.Column("recipe_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("instruction_id", sa.String(length=36), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("normalized_question_hash", sa.String(length=64), nullable=False),
        sa.Column("reason_for_question", sa.Text(), nullable=True),
        sa.Column("knowledge_category", sa.String(length=60), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("contributor_id", sa.String(length=36), nullable=True),
        sa.Column("response_text", sa.Text(), nullable=True),
        sa.Column("response_audio_reference", sa.String(length=512), nullable=True),
        sa.Column("provenance", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["contributor_id"], ["users.user_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["instruction_id"], ["recipe_instructions.instruction_id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.recipe_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("question_id"),
        sa.UniqueConstraint(
            "recipe_id",
            "normalized_question_hash",
            name="uq_knowledge_question_recipe_hash",
        ),
    )
    op.create_index(
        "ix_knowledge_questions_recipe_status",
        "knowledge_questions",
        ["recipe_id", "status"],
    )
    op.create_index(
        "ix_knowledge_questions_recipe_id", "knowledge_questions", ["recipe_id"]
    )
    op.create_index(
        "ix_knowledge_questions_family_id", "knowledge_questions", ["family_id"]
    )
    op.create_index(
        "ix_knowledge_questions_instruction_id",
        "knowledge_questions",
        ["instruction_id"],
    )
    op.create_index("ix_knowledge_questions_status", "knowledge_questions", ["status"])
    op.create_index(
        "ix_knowledge_questions_contributor_id",
        "knowledge_questions",
        ["contributor_id"],
    )

    op.create_table(
        "cooking_events",
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("recipe_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("instruction_id", sa.String(length=36), nullable=True),
        sa.Column("contributor_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("original_statement", sa.Text(), nullable=True),
        sa.Column("audio_reference", sa.String(length=512), nullable=True),
        sa.Column("audio_start_seconds", sa.Float(), nullable=True),
        sa.Column("audio_end_seconds", sa.Float(), nullable=True),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("verification_status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["contributor_id"], ["users.user_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["instruction_id"], ["recipe_instructions.instruction_id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.recipe_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        "ix_cooking_events_recipe_type", "cooking_events", ["recipe_id", "event_type"]
    )
    op.create_index("ix_cooking_events_recipe_id", "cooking_events", ["recipe_id"])
    op.create_index("ix_cooking_events_family_id", "cooking_events", ["family_id"])
    op.create_index(
        "ix_cooking_events_instruction_id", "cooking_events", ["instruction_id"]
    )
    op.create_index(
        "ix_cooking_events_contributor_id", "cooking_events", ["contributor_id"]
    )
    op.create_index(
        "ix_cooking_events_verification_status", "cooking_events", ["verification_status"]
    )

    op.create_table(
        "cookback_attempts",
        sa.Column("attempt_id", sa.String(length=36), nullable=False),
        sa.Column("recipe_id", sa.String(length=36), nullable=False),
        sa.Column("cook_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("equipment_context", sa.String(length=255), nullable=True),
        sa.Column("ingredients_used_json", sa.Text(), nullable=True),
        sa.Column("actual_quantities_json", sa.Text(), nullable=True),
        sa.Column("actual_steps_json", sa.Text(), nullable=True),
        sa.Column("observed_outcome", sa.Text(), nullable=False),
        sa.Column("difficulty_notes", sa.Text(), nullable=True),
        sa.Column("evidence_reference", sa.String(length=512), nullable=True),
        sa.Column("debugging_result_json", sa.Text(), nullable=True),
        sa.Column("reviewer_id", sa.String(length=36), nullable=True),
        sa.Column("review_status", sa.String(length=20), nullable=False),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["cook_id"], ["users.user_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.recipe_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewer_id"], ["users.user_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("attempt_id"),
    )
    op.create_index(
        "ix_cookback_recipe_status", "cookback_attempts", ["recipe_id", "review_status"]
    )
    op.create_index("ix_cookback_attempts_recipe_id", "cookback_attempts", ["recipe_id"])
    op.create_index("ix_cookback_attempts_cook_id", "cookback_attempts", ["cook_id"])
    op.create_index("ix_cookback_attempts_family_id", "cookback_attempts", ["family_id"])
    op.create_index(
        "ix_cookback_attempts_reviewer_id", "cookback_attempts", ["reviewer_id"]
    )
    op.create_index(
        "ix_cookback_attempts_review_status", "cookback_attempts", ["review_status"]
    )

    op.create_table(
        "debugging_findings",
        sa.Column("finding_id", sa.String(length=36), nullable=False),
        sa.Column("cookback_attempt_id", sa.String(length=36), nullable=False),
        sa.Column("instruction_id", sa.String(length=36), nullable=True),
        sa.Column("deviation_type", sa.String(length=80), nullable=False),
        sa.Column("expected_instruction", sa.Text(), nullable=True),
        sa.Column("reported_action", sa.Text(), nullable=True),
        sa.Column("possible_explanation", sa.Text(), nullable=False),
        sa.Column("supporting_event_id", sa.String(length=36), nullable=True),
        sa.Column("evidence_level", sa.String(length=40), nullable=False),
        sa.Column("verification_status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["cookback_attempt_id"], ["cookback_attempts.attempt_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["instruction_id"], ["recipe_instructions.instruction_id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["supporting_event_id"], ["cooking_events.event_id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("finding_id"),
    )
    op.create_index(
        "ix_debugging_findings_cookback_attempt_id",
        "debugging_findings",
        ["cookback_attempt_id"],
    )
    op.create_index(
        "ix_debugging_findings_instruction_id", "debugging_findings", ["instruction_id"]
    )
    op.create_index(
        "ix_debugging_findings_supporting_event_id",
        "debugging_findings",
        ["supporting_event_id"],
    )

    op.create_table(
        "adaptation_records",
        sa.Column("adaptation_id", sa.String(length=36), nullable=False),
        sa.Column("recipe_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("source_context", sa.String(length=200), nullable=False),
        sa.Column("target_context", sa.String(length=200), nullable=False),
        sa.Column("adaptation_instructions", sa.Text(), nullable=False),
        sa.Column("preserved_sensory_cues_json", sa.Text(), nullable=True),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("verification_status", sa.String(length=20), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.user_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.recipe_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("adaptation_id"),
    )
    op.create_index(
        "ix_adaptations_recipe_family", "adaptation_records", ["recipe_id", "family_id"]
    )
    op.create_index("ix_adaptation_records_recipe_id", "adaptation_records", ["recipe_id"])
    op.create_index("ix_adaptation_records_family_id", "adaptation_records", ["family_id"])
    op.create_index(
        "ix_adaptation_records_verification_status",
        "adaptation_records",
        ["verification_status"],
    )
    op.create_index(
        "ix_adaptation_records_created_by", "adaptation_records", ["created_by"]
    )


def downgrade() -> None:
    op.drop_table("adaptation_records")
    op.drop_table("debugging_findings")
    op.drop_table("cookback_attempts")
    op.drop_table("cooking_events")
    op.drop_table("knowledge_questions")
    op.drop_table("sensory_observations")
    op.drop_table("measurement_calibrations")
