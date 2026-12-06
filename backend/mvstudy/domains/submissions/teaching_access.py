"""Read the teaching-owned assignment and roster contract."""

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError


class SubmissionError(Exception):
    def __init__(self, code, message, status):
        super().__init__(message)
        self.code = code
        self.status = status


def not_found():
    return SubmissionError("not_found", "任务、提交或文件不存在，或不在可读范围。", 404)


def _query(session, sql, **params):
    try:
        return session.execute(text(sql), params).mappings()
    except ProgrammingError as error:
        if getattr(error.orig, "sqlstate", None) == "42P01":
            raise SubmissionError(
                "teaching_unavailable", "教学任务服务尚未接入。", 503,
            ) from error
        raise


def assignment(session, assignment_id, *, student_id=None, lock=False):
    if lock:
        # The fixed roster row is the serialization point for concurrent submissions.
        row = _query(session, """
            SELECT a.assignment_id, a.class_id, a.due_at
            FROM assignments a JOIN assignment_recipients r USING (assignment_id)
            WHERE a.assignment_id = :aid AND r.student_id = :uid
            FOR UPDATE OF r FOR SHARE OF a
        """, aid=assignment_id, uid=student_id).one_or_none()
    else:
        row = _query(session, """
            SELECT assignment_id, class_id, due_at FROM assignments
            WHERE assignment_id = :aid
        """, aid=assignment_id).one_or_none()
    if row is None:
        raise not_found()
    return row


def is_recipient(session, assignment_id, student_id):
    return _query(session, """
        SELECT 1 FROM assignment_recipients WHERE assignment_id = :aid AND student_id = :uid
    """, aid=assignment_id, uid=student_id).first() is not None
