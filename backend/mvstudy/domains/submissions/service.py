"""S1–S3 and authorized attachment downloads."""

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import func, select

from mvstudy.domains.platform import ClassMember, File, Role, User, file_transaction, read_bytes

from .inspect_files import (
    InspectionError, MAX_SOURCE_BYTES, MAX_UPLOAD_BYTES, inspect_attachment,
)
from .models import Submission, SubmissionEvent, SubmissionFile
from .teaching_access import SubmissionError, assignment, is_recipient, not_found

MAX_FILES = 10
MAX_TOTAL_BYTES = 20 * 1024**2
VALID_KINDS = {"code", "archive", "image"}


def _invalid_files(message="请选择有效且不重复的作业附件。"):
    return SubmissionError("invalid_files", message, 400)


def _validate(body):
    if not isinstance(body, dict):
        raise _invalid_files()
    files = body.get("files")
    note = body.get("note", "")
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        raise _invalid_files("每次须提交 1 至 10 个附件。")
    if not isinstance(note, str) or len(note) > 4000 or "\0" in note:
        raise _invalid_files("提交说明最多 4000 个字符，且不得包含空字符。")
    selected = {}
    for item in files:
        if not isinstance(item, dict):
            raise _invalid_files()
        file_id = item.get("file_id")
        kind = item.get("kind")
        if (
            not isinstance(file_id, str) or not file_id or len(file_id) > 128
            or "\0" in file_id or file_id in selected
            or not isinstance(kind, str) or kind not in VALID_KINDS
        ):
            raise _invalid_files()
        selected[file_id] = kind
    return selected, note


def _relation(session, uid, class_id, *, lock=False):
    query = (
        select(ClassMember.relation, Role.permissions)
        .join(User, User.user_id == ClassMember.user_id)
        .join(Role, Role.role_id == User.role_id)
        .where(User.enabled.is_(True), User.user_id == uid, ClassMember.class_id == class_id)
    )
    if lock:
        query = query.with_for_update(read=True, of=(ClassMember, User, Role))
    return session.execute(query).one_or_none()


def _version_info(row):
    return {
        "submission_id": row.submission_id,
        "assignment_id": row.assignment_id,
        "revision": row.revision,
        "submitted_at": row.submitted_at.isoformat(),
    }


def _bytes(session, file_id):
    try:
        return read_bytes(session, file_id)
    except (FileNotFoundError, ValueError) as error:
        raise not_found() from error


def _check_deadline(task, now):
    if now >= task["due_at"]:
        raise SubmissionError("deadline_passed", "提交截止时间已过。", 409)


def _add_file(session, stage, actor, row, file, kind):
    original = SubmissionFile(
        submission_id=row.submission_id, file_id=file.file_id, kind=kind,
    )
    session.add(original)
    session.flush()

    def add_member(report, contents):
        member = stage(
            actor, name=report["name"], media_type="text/plain",
            data=contents, max_bytes=MAX_SOURCE_BYTES,
        )
        session.add(SubmissionFile(
            submission_id=row.submission_id, file_id=member.file_id, kind="code",
            parent_file_id=file.file_id, member_path=report["name"],
            language=report["language"], encoding="utf-8",
        ))

    try:
        report = inspect_attachment(file.name, _bytes(session, file.file_id), on_source=add_member)
    except InspectionError as error:
        code = "payload_too_large" if error.status == 413 else "invalid_files"
        raise SubmissionError(code, str(error), error.status) from error
    if report["kind"] != kind:
        raise _invalid_files("附件类型与文件名不匹配。")
    if report["reviewable"]:
        original.language = report["language"]
        original.encoding = "utf-8"


def create_submission(session, actor, assignment_id, body):
    selected, note = _validate(body)
    uid = actor["user_id"]
    with file_transaction(session) as stage:
        task = assignment(session, assignment_id, student_id=uid, lock=True)
        relation = _relation(session, uid, task["class_id"], lock=True)
        if relation is None or relation.relation != "student" or "submission.write" not in relation.permissions:
            raise not_found()
        _check_deadline(task, datetime.now(timezone.utc))

        originals = {
            file.file_id: file for file in session.scalars(
                select(File).where(File.file_id.in_(selected), File.owner_id == uid)
            )
        }
        if originals.keys() != selected.keys():
            raise not_found()
        if (
            any(file.byte_size > MAX_UPLOAD_BYTES for file in originals.values())
            or sum(file.byte_size for file in originals.values()) > MAX_TOTAL_BYTES
        ):
            raise SubmissionError("payload_too_large", "附件总大小超过限制。", 413)

        revision = session.scalar(
            select(func.max(Submission.revision)).where(
                Submission.assignment_id == assignment_id, Submission.student_id == uid,
            )
        )
        row = Submission(
            submission_id=f"s-{uuid4().hex}", assignment_id=assignment_id,
            student_id=uid, revision=(revision or 0) + 1, note=note,
            submitted_at=datetime.now(timezone.utc),
        )
        session.add(row)
        session.flush()
        for file_id, kind in selected.items():
            _add_file(session, stage, actor, row, originals[file_id], kind)

        row.submitted_at = datetime.now(timezone.utc)
        _check_deadline(task, row.submitted_at)
        event = {
            "event_id": f"submission.created:{row.submission_id}",
            "type": "submission.created", "status": "submitted",
            "occurred_at": row.submitted_at.isoformat(),
            "user_id": uid, "class_id": task["class_id"], "assignment_id": assignment_id,
            "submission_id": row.submission_id,
        }
        session.add(SubmissionEvent(event_id=event["event_id"], payload=event))
    return _version_info(row)


def _access(session, actor, assignment_id, student_id=None):
    task = assignment(session, assignment_id)
    uid = actor["user_id"]
    relation = _relation(session, uid, task["class_id"])
    if relation is not None:
        if relation.relation == "teacher" and "grade.write" in relation.permissions:
            return student_id
        if (
            relation.relation == "student" and "submission.write" in relation.permissions
            and student_id in (None, uid) and is_recipient(session, assignment_id, uid)
        ):
            return uid
    raise not_found()


def _authorized_version(session, actor, submission_id):
    row = session.get(Submission, submission_id)
    if row is None:
        raise not_found()
    _access(session, actor, row.assignment_id, row.student_id)
    return row


def _file_info(link, file):
    return {
        "file_id": file.file_id, "name": link.member_path or file.name,
        "kind": link.kind, "language": link.language, "encoding": link.encoding,
        "byte_size": file.byte_size, "parent_file_id": link.parent_file_id,
    }


def _details(session, row):
    files = session.execute(
        select(SubmissionFile, File).join(File, SubmissionFile.file_id == File.file_id)
        .where(SubmissionFile.submission_id == row.submission_id)
        .order_by(SubmissionFile.parent_file_id.nulls_first(), File.name, File.file_id)
    )
    return {
        **_version_info(row), "student_id": row.student_id, "note": row.note,
        "files": [_file_info(link, file) for link, file in files],
    }


def list_submissions(session, actor, assignment_id, student_id=None):
    allowed_student = _access(session, actor, assignment_id, student_id)
    query = select(Submission).where(Submission.assignment_id == assignment_id)
    if allowed_student is not None:
        query = query.where(Submission.student_id == allowed_student)
    query = query.order_by(Submission.student_id, Submission.revision.desc())
    return [_details(session, row) for row in session.scalars(query)]


def get_submission(session, actor, submission_id):
    return _details(session, _authorized_version(session, actor, submission_id))


def _authorized_attachment(session, actor, submission_id, file_id):
    _authorized_version(session, actor, submission_id)
    link = session.get(SubmissionFile, (submission_id, file_id))
    if link is None:
        raise not_found()
    file = session.get(File, file_id)
    if file is None:
        raise not_found()
    return link, file


def read_submission_text(session, actor, submission_id, file_id):
    """S3: use the caller's session; never expose this function as a raw text HTTP endpoint."""
    link, file = _authorized_attachment(session, actor, submission_id, file_id)
    if link.kind == "code" and file.byte_size > MAX_SOURCE_BYTES:
        raise SubmissionError("payload_too_large", "源码超过 512 KiB。", 413)
    if link.encoding != "utf-8":
        raise SubmissionError("unsupported_encoding", "该附件不是可评审的 UTF-8 源码。", 400)
    data = _bytes(session, file_id)
    if len(data) > MAX_SOURCE_BYTES:
        raise SubmissionError("payload_too_large", "源码超过 512 KiB。", 413)
    try:
        source = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise SubmissionError("unsupported_encoding", "该附件不是 UTF-8 源码。", 400) from error
    return {**_file_info(link, file), "source": source}


def download_submission_file(session, actor, submission_id, file_id):
    link, file = _authorized_attachment(session, actor, submission_id, file_id)
    return link.member_path or file.name, _bytes(session, file_id)


def deliver_submission_events(session, record_event, *, limit=100):
    """Forward durable E1 events. Failed delivery leaves the same event ID retryable."""
    with session.begin():
        pending = session.scalars(
            select(SubmissionEvent).where(SubmissionEvent.delivered_at.is_(None))
            .order_by(SubmissionEvent.event_id).limit(limit).with_for_update(skip_locked=True)
        ).all()
        for event in pending:
            record_event(dict(event.payload))
            event.delivered_at = datetime.now(timezone.utc)
    return len(pending)
