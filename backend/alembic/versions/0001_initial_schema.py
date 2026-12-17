"""Initial schema covering all Andaaz Se domain models.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-17 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create initial domain tables, constraints, and indexes."""
    op.create_table(
        "users",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("cognito_sub", sa.String(length=128), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("preferred_language", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_index("ix_users_cognito_sub", "users", ["cognito_sub"], unique=True)
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "families",
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("family_name", sa.String(length=150), nullable=False),
        sa.Column("owner_id", sa.String(length=36), nullable=False),
        sa.Column("require_owner_approval", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.user_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("family_id"),
    )
    op.create_index("ix_families_family_name", "families", ["family_name"], unique=False)
    op.create_index("ix_families_owner_id", "families", ["owner_id"], unique=False)

    op.create_table(
        "family_memberships",
        sa.Column("membership_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("relation", sa.String(length=80), nullable=True),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("membership_id"),
        sa.UniqueConstraint("family_id", "user_id", name="uq_family_membership_family_user"),
    )
    op.create_index("ix_family_memberships_family_id", "family_memberships", ["family_id"], unique=False)
    op.create_index("ix_family_memberships_user_id", "family_memberships", ["user_id"], unique=False)

    op.create_table(
        "invitations",
        sa.Column("invitation_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("code_hash", sa.String(length=128), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("max_uses", sa.Integer(), nullable=False),
        sa.Column("uses_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("max_uses >= 1", name="ck_invitation_max_uses_positive"),
        sa.CheckConstraint("uses_count >= 0", name="ck_invitation_uses_count_non_negative"),
        sa.ForeignKeyConstraint(["created_by"], ["users.user_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("invitation_id"),
    )
    op.create_index("ix_invitations_code_hash", "invitations", ["code_hash"], unique=True)
    op.create_index("ix_invitations_created_by", "invitations", ["created_by"], unique=False)
    op.create_index("ix_invitations_family_id", "invitations", ["family_id"], unique=False)
    op.create_index("ix_invitations_status", "invitations", ["status"], unique=False)
    op.create_index("ix_invitations_token_hash", "invitations", ["token_hash"], unique=True)

    op.create_table(
        "recipes",
        sa.Column("recipe_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("contributor_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category", sa.String(length=80), nullable=True),
        sa.Column("preparation_time", sa.String(length=60), nullable=True),
        sa.Column("servings", sa.Integer(), nullable=True),
        sa.Column("original_language", sa.String(length=40), nullable=False),
        sa.Column("original_transcript", sa.Text(), nullable=True),
        sa.Column("audio_reference", sa.String(length=512), nullable=True),
        sa.Column("family_story", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["contributor_id"], ["users.user_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("recipe_id"),
    )
    op.create_index("ix_recipes_category", "recipes", ["category"], unique=False)
    op.create_index("ix_recipes_contributor_id", "recipes", ["contributor_id"], unique=False)
    op.create_index("ix_recipes_family_id", "recipes", ["family_id"], unique=False)
    op.create_index("ix_recipes_status", "recipes", ["status"], unique=False)

    op.create_table(
        "ingredients",
        sa.Column("ingredient_id", sa.String(length=36), nullable=False),
        sa.Column("recipe_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("quantity", sa.String(length=120), nullable=False),
        sa.Column("original_phrase", sa.String(length=255), nullable=False),
        sa.Column("certainty", sa.String(length=20), nullable=False),
        sa.Column("display_order", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.recipe_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("ingredient_id"),
    )
    op.create_index("ix_ingredients_recipe_id", "ingredients", ["recipe_id"], unique=False)
    op.create_index(
        "ix_ingredients_recipe_order", "ingredients", ["recipe_id", "display_order"], unique=False
    )

    op.create_table(
        "recipe_instructions",
        sa.Column("instruction_id", sa.String(length=36), nullable=False),
        sa.Column("recipe_id", sa.String(length=36), nullable=False),
        sa.Column("step_number", sa.Integer(), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.CheckConstraint("step_number >= 1", name="ck_recipe_instruction_step_positive"),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.recipe_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("instruction_id"),
        sa.UniqueConstraint("recipe_id", "step_number", name="uq_recipe_instruction_step"),
    )
    op.create_index(
        "ix_recipe_instructions_recipe_id", "recipe_instructions", ["recipe_id"], unique=False
    )

    op.create_table(
        "audio_recordings",
        sa.Column("audio_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("uploader_id", sa.String(length=36), nullable=False),
        sa.Column("recipe_id", sa.String(length=36), nullable=True),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("declared_size_bytes", sa.Integer(), nullable=False),
        sa.Column("verified_size_bytes", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("declared_size_bytes >= 1", name="ck_audio_declared_size_positive"),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.recipe_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["uploader_id"], ["users.user_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("audio_id"),
        sa.UniqueConstraint("object_key"),
    )
    op.create_index("ix_audio_recordings_family_id", "audio_recordings", ["family_id"], unique=False)
    op.create_index("ix_audio_recordings_recipe_id", "audio_recordings", ["recipe_id"], unique=False)
    op.create_index("ix_audio_recordings_status", "audio_recordings", ["status"], unique=False)
    op.create_index(
        "ix_audio_recordings_uploader_id", "audio_recordings", ["uploader_id"], unique=False
    )

    op.create_table(
        "transcription_jobs",
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("audio_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("recipe_id", sa.String(length=36), nullable=True),
        sa.Column("requested_by", sa.String(length=36), nullable=False),
        sa.Column("aws_job_name", sa.String(length=200), nullable=False),
        sa.Column("language_code", sa.String(length=16), nullable=False),
        sa.Column("detected_language", sa.String(length=16), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("transcript_text", sa.Text(), nullable=True),
        sa.Column("transcript_location", sa.String(length=512), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["audio_id"], ["audio_recordings.audio_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.recipe_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.user_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("job_id"),
        sa.UniqueConstraint("aws_job_name"),
    )
    op.create_index("ix_transcription_jobs_audio_id", "transcription_jobs", ["audio_id"], unique=False)
    op.create_index(
        "ix_transcription_jobs_family_id", "transcription_jobs", ["family_id"], unique=False
    )
    op.create_index(
        "ix_transcription_jobs_recipe_id", "transcription_jobs", ["recipe_id"], unique=False
    )
    op.create_index(
        "ix_transcription_jobs_requested_by", "transcription_jobs", ["requested_by"], unique=False
    )
    op.create_index("ix_transcription_jobs_status", "transcription_jobs", ["status"], unique=False)

    op.create_table(
        "recipe_extraction_jobs",
        sa.Column("extraction_id", sa.String(length=36), nullable=False),
        sa.Column("audio_id", sa.String(length=36), nullable=False),
        sa.Column("transcription_job_id", sa.String(length=36), nullable=False),
        sa.Column("family_id", sa.String(length=36), nullable=False),
        sa.Column("recipe_id", sa.String(length=36), nullable=True),
        sa.Column("requested_by", sa.String(length=36), nullable=False),
        sa.Column("model_id", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("structured_payload_json", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["audio_id"], ["audio_recordings.audio_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["family_id"], ["families.family_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.recipe_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.user_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["transcription_job_id"], ["transcription_jobs.job_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("extraction_id"),
    )
    op.create_index(
        "ix_recipe_extraction_jobs_audio_id", "recipe_extraction_jobs", ["audio_id"], unique=False
    )
    op.create_index(
        "ix_recipe_extraction_jobs_family_id", "recipe_extraction_jobs", ["family_id"], unique=False
    )
    op.create_index(
        "ix_recipe_extraction_jobs_recipe_id", "recipe_extraction_jobs", ["recipe_id"], unique=False
    )
    op.create_index(
        "ix_recipe_extraction_jobs_requested_by",
        "recipe_extraction_jobs",
        ["requested_by"],
        unique=False,
    )
    op.create_index(
        "ix_recipe_extraction_jobs_status", "recipe_extraction_jobs", ["status"], unique=False
    )
    op.create_index(
        "ix_recipe_extraction_jobs_transcription_job_id",
        "recipe_extraction_jobs",
        ["transcription_job_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop all Andaaz Se domain tables cleanly in dependency order."""
    op.drop_table("recipe_extraction_jobs")
    op.drop_table("transcription_jobs")
    op.drop_table("audio_recordings")
    op.drop_table("recipe_instructions")
    op.drop_table("ingredients")
    op.drop_table("recipes")
    op.drop_table("invitations")
    op.drop_table("family_memberships")
    op.drop_table("families")
    op.drop_table("users")
