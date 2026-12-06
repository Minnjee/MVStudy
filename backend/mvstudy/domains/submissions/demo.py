"""Opt-in T2/T4 fixtures for local Task 09 acceptance in a dedicated PostgreSQL database."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, g, jsonify
from sqlalchemy import text
from sqlalchemy.engine import make_url

from mvstudy.app import create_app
from mvstudy.config import load_config
from mvstudy.domains.platform import create_file, load_current_actor

from .service import create_submission, get_submission
from .teaching_access import SubmissionError, not_found

DEMO_ASSIGNMENT = "task09-edge"
DEMO_FRESH = "task09-threshold"
DEMO_CLOSED = "task09-closed"


def _actor():
    actor = g.get("current_actor")
    if actor is None:
        raise SubmissionError("unauthenticated", "请先登录。", 401)
    return actor


def create_demo_app(config=None) -> Flask:
    config = dict(config or {})
    url = make_url(config.get("DATABASE_URL") or load_config()["DATABASE_URL"])
    if not (url.database or "").endswith("_task09_demo") or url.host not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("任务九演示只允许使用本机 *_task09_demo 数据库。")
    config.setdefault("MAX_FILE_BYTES", 10 * 1024**2)
    config.setdefault("FILE_STORAGE_DIR", str(Path("var/task09-demo-files").resolve()))
    app = create_app(config)
    factory = app.extensions["session_factory"]

    @app.errorhandler(SubmissionError)
    def error_response(error):
        return jsonify({"error": {"code": error.code, "message": str(error)}}), error.status

    def assignments(assignment_id=None):
        actor = _actor()
        with factory() as session:
            rows = session.execute(text("""
                SELECT a.assignment_id, a.class_id, a.case_id, a.version,
                       a.kind, a.title, a.instructions, a.due_at
                FROM assignments a JOIN assignment_recipients r USING (assignment_id)
                JOIN class_members m ON m.class_id = a.class_id AND m.user_id = r.student_id
                WHERE r.student_id = :uid AND m.relation = 'student'
                  AND (CAST(:aid AS text) IS NULL OR a.assignment_id = :aid)
                ORDER BY a.due_at DESC, a.assignment_id
            """), {"uid": actor["user_id"], "aid": assignment_id}).mappings()
            if "submission.write" not in actor["permissions"]:
                return []
            return [{**item, "due_at": item["due_at"].isoformat()} for item in rows]

    @app.get("/api/assignments")
    def assignment_list():
        return jsonify({"items": assignments()}), 200, {"Cache-Control": "no-store"}

    @app.get("/api/assignments/<assignment_id>")
    def assignment_detail(assignment_id):
        result = assignments(assignment_id)
        if not result:
            raise not_found()
        return jsonify(result[0]), 200, {"Cache-Control": "no-store"}

    @app.get("/api/submissions/<submission_id>/grade")
    def grade_view(submission_id):
        actor = _actor()
        with factory() as session:
            get_submission(session, actor, submission_id)
            row = session.execute(text("""
                SELECT score, comment FROM task09_demo_grades WHERE submission_id = :sid
            """), {"sid": submission_id}).one_or_none()
        return jsonify({
            "submission_id": submission_id, "status": "graded" if row is not None else "pending",
            "score": float(row.score) if row is not None else None,
            "comment": row.comment if row is not None else None,
        }), 200, {"Cache-Control": "no-store"}

    @app.cli.command("seed-task09-demo")
    def seed_command():
        with app.app_context():
            seed_demo_data(factory)
        print("已准备三项本地任务，包括一份 0 分和评语的 v1。")

    return app


def seed_demo_data(factory):
    """Install fixtures only in the dedicated demo database."""
    with factory() as session:
        session.commit()
        session.execute(text("""
            CREATE TABLE IF NOT EXISTS assignments (
                assignment_id text PRIMARY KEY, class_id text NOT NULL REFERENCES classes(class_id),
                case_id text NOT NULL, version int NOT NULL, kind text NOT NULL,
                title text NOT NULL, instructions text NOT NULL, due_at timestamptz NOT NULL
            )
        """))
        session.execute(text("""
            CREATE TABLE IF NOT EXISTS assignment_recipients (
                assignment_id text REFERENCES assignments(assignment_id),
                student_id text REFERENCES users(user_id), PRIMARY KEY (assignment_id, student_id)
            )
        """))
        session.execute(text("""
            CREATE TABLE IF NOT EXISTS task09_demo_grades (
                submission_id text PRIMARY KEY REFERENCES submissions(submission_id),
                score numeric(5,2) NOT NULL, comment text NOT NULL
            )
        """))
        now = datetime.now(timezone.utc)
        for aid, title, due in (
            (DEMO_ASSIGNMENT, "边缘检测实验 · 重交练习", now + timedelta(days=7)),
            (DEMO_FRESH, "图像阈值分割 · 首次提交", now + timedelta(days=8)),
            (DEMO_CLOSED, "图像去噪 · 已截止", now - timedelta(days=1)),
        ):
            session.execute(text("""
                INSERT INTO assignments VALUES
                (:aid, 'c1', 'demo-edge', 1, 'experiment', :title, :instructions, :due)
                ON CONFLICT (assignment_id) DO UPDATE SET due_at = EXCLUDED.due_at
            """), {
                "aid": aid, "title": title, "due": due,
                "instructions": "提交实验源码（可打包为 ZIP）及结果图，并说明你使用的参数。",
            })
            session.execute(text("""
                INSERT INTO assignment_recipients VALUES (:aid, 'u-s01') ON CONFLICT DO NOTHING
            """), {"aid": aid})
        session.commit()

        existing = session.scalar(text("""
            SELECT submission_id FROM submissions
            WHERE assignment_id = :aid AND student_id = 'u-s01' AND revision = 1
        """), {"aid": DEMO_ASSIGNMENT})
        if existing is None:
            actor = load_current_actor(session, "u-s01")
            file = create_file(
                session, actor, name="main.py", media_type="text/plain", data=b"threshold = 128\n",
            )
            existing = create_submission(session, actor, DEMO_ASSIGNMENT, {
                "files": [{"file_id": file.file_id, "kind": "code"}], "note": "本地演示的第一版。",
            })["submission_id"]
        session.execute(text("""
            INSERT INTO task09_demo_grades VALUES (:sid, 0, '请补充结果图并解释阈值选择。')
            ON CONFLICT DO NOTHING
        """), {"sid": existing})
        session.commit()
