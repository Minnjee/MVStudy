"""04 号业务逻辑：独立于 Flask 路由，方便测试和复用。"""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..platform.models import ClassMember
from .models import Assignment, AssignmentRecipient, Grade
from ..submissions.models import Submission
from ..cases.models import Material
from ..analytics.events import record_event, InvalidEvent, EventConflict
import uuid

# 模块级字典，暂存事件（等 8 号接入真实数据库后替换）
_EVENT_STORE = {}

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
        if due_at < datetime.now(due_at.tzinfo):
            raise TeachingError("invalid_deadline", "截止时间不能早于当前时间。", 400)
    except ValueError:
        raise TeachingError("invalid_deadline", "截止时间格式错误。", 400)

    if not any(c.get("class_id") == body["class_id"] for c in actor.get("classes", [])):
        raise TeachingError("not_found", "班级不存在或不在可教范围内。", 404)

    # 【补全依赖 12 号】：参考文件校验
    ref_id = body.get("reference_file_id")
    if ref_id:
        material = session.scalars(
            select(Material).where(
                Material.file_id == ref_id,
                Material.case_id == body["case_id"],
                Material.version == body["version"],
                Material.kind == "reference"
            )
        ).first()
        if not material:
            raise TeachingError("invalid_reference", "参考文件不属于该案例版本或不是参考材料。", 400)

    try:
        new_assign = Assignment(
            teacher_id=actor["user_id"], class_id=body["class_id"], case_id=body["case_id"],
            version=body["version"], kind=body["kind"], title=body["title"],
            instructions=body["instructions"], due_at=due_at, reference_file_id=ref_id
        )
        session.add(new_assign)
        session.flush()

        students = session.scalars(select(ClassMember).where(
            ClassMember.class_id == body["class_id"], ClassMember.relation == "student"
        )).all()

        for stu in students:
            session.add(AssignmentRecipient(assignment_id=new_assign.assignment_id, student_id=stu.user_id))
        
        session.commit()
        
        # 【补全依赖 15 号】：发送发布事件
        try:
            record_event({
                "event_id": f"assignment.published:{new_assign.assignment_id}",
                "type": "assignment.published",
                "occurred_at": datetime.now().isoformat(),
                "user_id": actor["user_id"],
                "status": "published",
                "class_id": new_assign.class_id,
                "assignment_id": new_assign.assignment_id
            }, _EVENT_STORE)
        except Exception:
            pass

        return {"assignment_id": new_assign.assignment_id, "recipient_count": len(students)}
    except TeachingError:
        session.rollback()
        raise
    except Exception as e:
        session.rollback()
        raise TeachingError("server_error", f"发布失败: {str(e)}", 500)

def get_gradebook(session: Session, actor: dict, assignment_id: str) -> dict:
    _require_teacher(actor)
    assign = session.get(Assignment, assignment_id)
    if not assign:
        raise TeachingError("not_found", "作业不存在。", 404)
    if not any(c.get("class_id") == assign.class_id for c in actor.get("classes", [])):
         raise TeachingError("not_found", "作业不存在或无权访问。", 404)

    recipients = session.scalars(select(AssignmentRecipient).where(AssignmentRecipient.assignment_id == assignment_id)).all()
    items = []
    
    for r in recipients:
        latest_sub = session.scalars(
            select(Submission)
            .where(Submission.assignment_id == assignment_id, Submission.student_id == r.student_id)
            .order_by(Submission.revision.desc())
        ).first()
        
        if not latest_sub:
            items.append({
                "student_id": r.student_id, "submission_id": None, "revision": None,
                "status": "missing", "score": None, "comment": None
            })
        else:
            grade = session.get(Grade, latest_sub.submission_id)
            items.append({
                "student_id": r.student_id,
                "submission_id": latest_sub.submission_id,
                "revision": latest_sub.revision,
                "status": "graded" if grade else "pending",
                "score": float(grade.score) if grade else None,
                "comment": grade.comment if grade else None
            })
            
    return {"items": items}

def list_assignments(session: Session, actor: dict) -> list:
    if actor.get("role_id") == "teacher":
        rows = session.scalars(select(Assignment).where(Assignment.teacher_id == actor["user_id"])).all()
    else:
        rows = session.scalars(
            select(Assignment)
            .join(AssignmentRecipient, Assignment.assignment_id == AssignmentRecipient.assignment_id)
            .where(AssignmentRecipient.student_id == actor["user_id"])
        ).all()
    
    return [{
        "assignment_id": r.assignment_id, "class_id": r.class_id, "case_id": r.case_id,
        "version": r.version, "kind": r.kind, "title": r.title, 
        "instructions": r.instructions, "due_at": r.due_at.isoformat()
    } for r in rows]

def get_assignment(session: Session, actor: dict, assignment_id: str) -> dict:
    assign = session.get(Assignment, assignment_id)
    if not assign:
        raise TeachingError("not_found", "作业不存在。", 404)
    
    if actor.get("role_id") == "teacher" and assign.teacher_id != actor["user_id"]:
         raise TeachingError("not_found", "作业不存在或无权访问。", 404)
    elif actor.get("role_id") == "student":
        recip = session.get(AssignmentRecipient, (assignment_id, actor["user_id"]))
        if not recip:
            raise TeachingError("not_found", "作业不存在或无权访问。", 404)

    result = {
        "assignment_id": assign.assignment_id, "class_id": assign.class_id,
        "case_id": assign.case_id, "version": assign.version, "kind": assign.kind,
        "title": assign.title, "instructions": assign.instructions, 
        "due_at": assign.due_at.isoformat()
    }
    
    # 【补全安全隔离】：只有老师能看到参考文件 ID
    if actor.get("role_id") == "teacher":
        result["reference_file_id"] = assign.reference_file_id
        
    return result

def grade_submission(session: Session, actor: dict, submission_id: str, body: dict) -> dict:
    _require_teacher(actor)
    score = body.get("score")
    if score is None or not isinstance(score, (int, float)) or not (0 <= score <= 100):
        raise TeachingError("invalid_score", "分数必须在0-100之间。", 400)

    current_sub = session.get(Submission, submission_id)
    if not current_sub:
        raise TeachingError("not_found", "提交记录不存在。", 404)
    
    # 【补全越权校验】：查该提交对应的作业，校验当前老师有没有权限
    assign = session.get(Assignment, current_sub.assignment_id)
    if not assign or not any(c.get("class_id") == assign.class_id for c in actor.get("classes", [])):
        raise TeachingError("not_found", "班级不存在或无权批改。", 404)

    newer_sub = session.scalars(
        select(Submission)
        .where(Submission.assignment_id == current_sub.assignment_id, 
               Submission.student_id == current_sub.student_id, 
               Submission.revision > current_sub.revision)
    ).first()
    if newer_sub:
        raise TeachingError("stale_submission", "教师保存前已有新版本。", 409)

    try:
        grade = session.get(Grade, submission_id)
        if not grade:
            grade = Grade(submission_id=submission_id, grader_id=actor["user_id"])
            session.add(grade)
        grade.score = Decimal(str(score))
        grade.comment = str(body.get("comment", ""))
        session.commit()
        
        # 【补全依赖 15 号】：发送批改事件
        try:
            record_event({
                "event_id": f"grade.saved:{submission_id}:{uuid.uuid4().hex[:4]}",
                "type": "grade.saved",
                "occurred_at": datetime.now().isoformat(),
                "user_id": actor["user_id"],
                "status": "graded",
                "assignment_id": current_sub.assignment_id,
                "submission_id": submission_id
            }, _EVENT_STORE)
        except Exception:
            pass

        return {"submission_id": submission_id, "status": "graded", "score": float(grade.score), "comment": grade.comment}
    except Exception as e:
        session.rollback()
        raise TeachingError("server_error", f"批改失败: {str(e)}", 500)