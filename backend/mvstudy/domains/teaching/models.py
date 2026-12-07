"""04 号域模型：作业任务、应交名单、成绩。"""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal
from uuid import uuid4
from sqlalchemy import DateTime, ForeignKey, Numeric, Text, func
from sqlalchemy.orm import Mapped, mapped_column
from mvstudy.db import Base

def _gen_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8]}"

class Assignment(Base):  #作业任务
    __tablename__ = "assignments"
    assignment_id: Mapped[str] = mapped_column(Text, primary_key=True, default=lambda: _gen_id("a"))
    teacher_id: Mapped[str] = mapped_column(ForeignKey("users.user_id", name="fk_assignments_teacher"), nullable=False)
    class_id: Mapped[str] = mapped_column(ForeignKey("classes.class_id", name="fk_assignments_class"), nullable=False)
    case_id: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    instructions: Mapped[str] = mapped_column(Text, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reference_file_id: Mapped[str | None] = mapped_column(ForeignKey("files.file_id", name="fk_assignments_ref_file"), nullable=True)

class AssignmentRecipient(Base):  #作业应交名单
    __tablename__ = "assignment_recipients"
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.assignment_id", name="fk_recipients_assignment"), primary_key=True)
    student_id: Mapped[str] = mapped_column(ForeignKey("users.user_id", name="fk_recipients_student"), primary_key=True)

class Grade(Base):  #成绩
    __tablename__ = "grades"
    submission_id: Mapped[str] = mapped_column(
        ForeignKey("submissions.submission_id", name="fk_grades_submission"), 
        primary_key=True
    )
    grader_id: Mapped[str] = mapped_column(ForeignKey("users.user_id", name="fk_grades_grader"), nullable=False)
    score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    comment: Mapped[str] = mapped_column(Text, default="")
    graded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())