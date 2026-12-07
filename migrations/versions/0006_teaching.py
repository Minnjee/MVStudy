"""teaching domain：assignments, assignment_recipients, grades

Revision ID: 0006_teaching
Revises: 0005_submissions
Create Date: 2026-12-07
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_teaching"
down_revision = "0005_submissions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assignments",
        sa.Column("assignment_id", sa.Text(), nullable=False),
        sa.Column("teacher_id", sa.Text(), nullable=False),
        sa.Column("class_id", sa.Text(), nullable=False),
        sa.Column("case_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("reference_file_id", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["teacher_id"], ["users.user_id"], name="fk_assignments_teacher"),
        sa.ForeignKeyConstraint(["class_id"], ["classes.class_id"], name="fk_assignments_class"),
        sa.ForeignKeyConstraint(["reference_file_id"], ["files.file_id"], name="fk_assignments_ref_file"),
        sa.PrimaryKeyConstraint("assignment_id"),
    )
    op.create_index("ix_assignments_class_id", "assignments", ["class_id"], unique=False)
    op.create_index("ix_assignments_teacher_id", "assignments", ["teacher_id"], unique=False)

    op.create_table(
        "assignment_recipients",
        sa.Column("assignment_id", sa.Text(), nullable=False),
        sa.Column("student_id", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["assignment_id"], ["assignments.assignment_id"], name="fk_recipients_assignment"),
        sa.ForeignKeyConstraint(["student_id"], ["users.user_id"], name="fk_recipients_student"),
        sa.PrimaryKeyConstraint("assignment_id", "student_id"),
    )

    op.create_table(
        "grades",
        sa.Column("submission_id", sa.Text(), nullable=False),
        sa.Column("grader_id", sa.Text(), nullable=False),
        sa.Column("score", sa.Numeric(5, 2), nullable=False),
        sa.Column("comment", sa.Text(), server_default="", nullable=False),
        sa.Column("graded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["submission_id"], ["submissions.submission_id"], name="fk_grades_submission"),
        sa.ForeignKeyConstraint(["grader_id"], ["users.user_id"], name="fk_grades_grader"),
        sa.PrimaryKeyConstraint("submission_id"),
    )
    op.create_index("ix_grades_grader_id", "grades", ["grader_id"], unique=False)
    
    op.create_foreign_key(
        "fk_submissions_recipient",
        "submissions", "assignment_recipients",
        ["assignment_id", "student_id"],
        ["assignment_id", "student_id"],
    )

def downgrade() -> None:
    op.drop_constraint("fk_submissions_recipient", "submissions", type_="foreignkey")
    op.drop_index("ix_grades_grader_id", table_name="grades")
    op.drop_table("grades")
    op.drop_table("assignment_recipients")
    op.drop_index("ix_assignments_teacher_id", table_name="assignments")
    op.drop_index("ix_assignments_class_id", table_name="assignments")
    op.drop_table("assignments")