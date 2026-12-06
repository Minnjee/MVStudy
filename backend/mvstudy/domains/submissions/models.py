"""Immutable submissions and the durable E1 outbox."""

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Integer,
    Text, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import mapped_column

from mvstudy.db import Base


class Submission(Base):
    __tablename__ = "submissions"
    __table_args__ = (
        UniqueConstraint("assignment_id", "student_id", "revision", name="uq_submission_revision"),
        CheckConstraint("revision > 0", name="ck_submission_revision"),
    )

    submission_id = mapped_column(Text, primary_key=True)
    assignment_id = mapped_column(Text, nullable=False)
    student_id = mapped_column(ForeignKey("users.user_id"), nullable=False)
    revision = mapped_column(Integer, nullable=False)
    note = mapped_column(Text, nullable=False, server_default="")
    submitted_at = mapped_column(DateTime(timezone=True), nullable=False)


class SubmissionFile(Base):
    __tablename__ = "submission_files"
    __table_args__ = (
        ForeignKeyConstraint(
            ["submission_id", "parent_file_id"],
            ["submission_files.submission_id", "submission_files.file_id"],
            name="fk_submission_file_parent",
        ),
        UniqueConstraint(
            "submission_id", "parent_file_id", "member_path", name="uq_submission_member_path",
        ),
        CheckConstraint(
            "(parent_file_id IS NULL) = (member_path IS NULL)", name="ck_submission_member_path",
        ),
        CheckConstraint("kind IN ('code', 'archive', 'image')", name="ck_submission_file_kind"),
        CheckConstraint(
            "(language IS NULL AND encoding IS NULL) OR "
            "(language IS NOT NULL AND encoding IS NOT NULL AND encoding = 'utf-8' AND kind = 'code')",
            name="ck_submission_file_encoding",
        ),
    )

    submission_id = mapped_column(ForeignKey("submissions.submission_id"), primary_key=True)
    file_id = mapped_column(ForeignKey("files.file_id"), primary_key=True)
    kind = mapped_column(Text, nullable=False)
    parent_file_id = mapped_column(Text)
    member_path = mapped_column(Text)
    language = mapped_column(Text)
    encoding = mapped_column(Text)


class SubmissionEvent(Base):
    __tablename__ = "submission_events"

    event_id = mapped_column(Text, primary_key=True)
    payload = mapped_column(JSONB, nullable=False)
    delivered_at = mapped_column(DateTime(timezone=True))
