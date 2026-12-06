"""Add immutable submissions, versioned attachments and a durable E1 outbox."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005_submissions"
down_revision = "0004_merge_cases_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "submission_events",
        sa.Column("event_id", sa.Text(), primary_key=True),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
    )
    # The composite teaching FK is added after the two owners' migrations are joined.
    # Before that, S1 locks and validates the exact teaching roster row before inserting.
    op.create_table(
        "submissions",
        sa.Column("submission_id", sa.Text(), primary_key=True),
        sa.Column("assignment_id", sa.Text(), nullable=False),
        sa.Column("student_id", sa.Text(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("revision > 0", name="ck_submission_revision"),
        sa.UniqueConstraint("assignment_id", "student_id", "revision", name="uq_submission_revision"),
    )
    op.create_table(
        "submission_files",
        sa.Column("submission_id", sa.Text(), sa.ForeignKey("submissions.submission_id"), primary_key=True),
        sa.Column("file_id", sa.Text(), sa.ForeignKey("files.file_id"), primary_key=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("parent_file_id", sa.Text()),
        sa.Column("member_path", sa.Text()),
        sa.Column("language", sa.Text()),
        sa.Column("encoding", sa.Text()),
        sa.CheckConstraint(
            "(language IS NULL AND encoding IS NULL) OR "
            "(language IS NOT NULL AND encoding IS NOT NULL AND encoding = 'utf-8' AND kind = 'code')",
            name="ck_submission_file_encoding",
        ),
        sa.CheckConstraint("kind IN ('code', 'archive', 'image')", name="ck_submission_file_kind"),
        sa.CheckConstraint(
            "(parent_file_id IS NULL) = (member_path IS NULL)", name="ck_submission_member_path",
        ),
        sa.ForeignKeyConstraint(
            ["submission_id", "parent_file_id"],
            ["submission_files.submission_id", "submission_files.file_id"],
            name="fk_submission_file_parent",
        ),
        sa.UniqueConstraint(
            "submission_id", "parent_file_id", "member_path", name="uq_submission_member_path",
        ),
    )


def downgrade() -> None:
    op.drop_table("submission_files")
    op.drop_table("submissions")
    op.drop_table("submission_events")
