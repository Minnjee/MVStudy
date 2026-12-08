"""04 号业务域 HTTP 路由。"""
from __future__ import annotations
from flask import Blueprint, current_app, g, jsonify, request
from .services import (
    TeachingError, 
    create_assignment, 
    get_gradebook, 
    grade_submission,
    list_assignments,   # <--- 新增
    get_assignment      # <--- 新增
)

teaching_api = Blueprint("teaching", __name__, url_prefix="/api")

def _error(err: TeachingError):
    return jsonify({"error": {"code": err.code, "message": err.message}}), err.status

def _actor() -> dict | None:
    return getattr(g, "current_actor", None)

def _session():
    return current_app.extensions["session_factory"]()

@teaching_api.post("/assignments")
def publish_assignment():
    actor = _actor()
    if not actor: return _error(TeachingError("unauthenticated", "请先登录。", 401))
    session = _session()
    try:
        return jsonify(create_assignment(session, actor, request.get_json(silent=True) or {})), 201
    except TeachingError as e:
        return _error(e)
    finally:
        session.close()

@teaching_api.get("/assignments/<assignment_id>/gradebook")
def fetch_gradebook(assignment_id: str):
    actor = _actor()
    if not actor: return _error(TeachingError("unauthenticated", "请先登录。", 401))
    session = _session()
    try:
        return jsonify(get_gradebook(session, actor, assignment_id)), 200
    except TeachingError as e:
        return _error(e)
    finally:
        session.close()

@teaching_api.put("/submissions/<submission_id>/grade")
def save_grade(submission_id: str):
    actor = _actor()
    if not actor: return _error(TeachingError("unauthenticated", "请先登录。", 401))
    session = _session()
    try:
        return jsonify(grade_submission(session, actor, submission_id, request.get_json(silent=True) or {})), 200
    except TeachingError as e:
        return _error(e)
    finally:
        session.close()

@teaching_api.get("/assignments")
def fetch_assignments():
    actor = _actor()
    if not actor: return _error(TeachingError("unauthenticated", "请先登录。", 401))
    session = _session()
    try:
        return jsonify({"items": list_assignments(session, actor)}), 200
    finally:
        session.close()

@teaching_api.get("/assignments/<assignment_id>")
def fetch_assignment_detail(assignment_id: str):
    actor = _actor()
    if not actor: return _error(TeachingError("unauthenticated", "请先登录。", 401))
    session = _session()
    try:
        return jsonify(get_assignment(session, actor, assignment_id)), 200
    except TeachingError as e:
        return _error(e)
    finally:
        session.close()