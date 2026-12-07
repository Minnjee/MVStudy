"""04 号业务逻辑：独立于 Flask 路由，方便测试和复用。"""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..platform.models import ClassMember
from .models import Assignment, AssignmentRecipient, Grade

class TeachingError(Exception):
    def __init__(self, code: str, message: str, status: int):
        self.code, self.message, self.status = code, message, status
        super().__init__(message)

def _require_teacher(actor: dict):
    if not actor or actor.get("role_id") != "teacher":
        raise TeachingError("forbidden", "需要教师权限。", 403)
    if "grade.write" not in actor.get("permissions", []):
        raise TeachingError("forbidden", "缺少 grade.write 权限。", 403)

def create_assignment(session: Session, actor: dict, body: dict) -> dict: #发布作业
    _require_teacher(actor)
    required = ["class_id", "case_id", "version", "kind", "title", "instructions", "due_at"]
    if not all(k in body for k in required):
        raise TeachingError("invalid_params", "缺少必填字段。", 400)
    try:
        due_at = datetime.fromisoformat(body["due_at"].replace("Z", "+00:00"))
    except ValueError:
        raise TeachingError("invalid_deadline", "截止时间格式错误。", 400)

    # 校验是不是这个班的老师
    if not any(c.get("class_id") == body["class_id"] for c in actor.get("classes", [])):
        raise TeachingError("not_found", "班级不存在或不在可教范围内。", 404)

    try:
        new_assign = Assignment(
            teacher_id=actor["user_id"], class_id=body["class_id"], case_id=body["case_id"],
            version=body["version"], kind=body["kind"], title=body["title"],
            instructions=body["instructions"], due_at=due_at, reference_file_id=body.get("reference_file_id")
        )
        session.add(new_assign)
        session.flush()

        students = session.scalars(select(ClassMember).where(
            ClassMember.class_id == body["class_id"], ClassMember.relation == "student"
        )).all()

        for stu in students:
            session.add(AssignmentRecipient(assignment_id=new_assign.assignment_id, student_id=stu.user_id))
        
        session.commit()
        return {"assignment_id": new_assign.assignment_id, "recipient_count": len(students)}
    except Exception as e:
        session.rollback()
        raise TeachingError("server_error", f"发布失败: {str(e)}", 500)

def get_gradebook(session: Session, actor: dict, assignment_id: str) -> dict:  #查成绩单
    _require_teacher(actor)
    assign = session.get(Assignment, assignment_id)
    if not assign:
        raise TeachingError("not_found", "作业不存在。", 404)
    if not any(c.get("class_id") == assign.class_id for c in actor.get("classes", [])):
         raise TeachingError("not_found", "作业不存在或无权访问。", 404)

    recipients = session.scalars(select(AssignmentRecipient).where(AssignmentRecipient.assignment_id == assignment_id)).all()
    items = []
    for r in recipients:
        # TODO: 等 submissions 表建好，这里要联表查最新提交，并验证 submission_id
        # 目前先给前端提供 missing 状态
        items.append({
            "student_id": r.student_id, "submission_id": None, "revision": None,
            "status": "missing", "score": None, "comment": None
        })
    return {"items": items}

def grade_submission(session: Session, actor: dict, submission_id: str, body: dict) -> dict:  #批改打分
    _require_teacher(actor)
    score = body.get("score")
    if score is None or not isinstance(score, (int, float)) or not (0 <= score <= 100):
        raise TeachingError("invalid_score", "分数必须在0-100之间。", 400)

    try:
        grade = session.get(Grade, submission_id)
        if not grade:
            grade = Grade(submission_id=submission_id, grader_id=actor["user_id"])
            session.add(grade)
        grade.score = Decimal(str(score))
        grade.comment = str(body.get("comment", ""))
        session.commit()
        return {"submission_id": submission_id, "status": "graded", "score": float(grade.score), "comment": grade.comment}
    except Exception as e:
        session.rollback()
        raise TeachingError("server_error", f"批改失败: {str(e)}", 500)