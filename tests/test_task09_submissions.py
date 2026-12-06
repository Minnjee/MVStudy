"""Task 09 HTTP and service acceptance against migrated PostgreSQL."""

import os
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url

from mvstudy.domains.analytics.events import record_event
from mvstudy.domains.platform import load_current_actor
from mvstudy.domains.platform.seed import seed
from mvstudy.domains.submissions import deliver_submission_events, read_submission_text, SubmissionError
from mvstudy.domains.submissions.demo import (
    DEMO_ASSIGNMENT, DEMO_CLOSED, DEMO_FRESH, create_demo_app, seed_demo_data,
)
from mvstudy.domains.submissions.models import Submission, SubmissionEvent


@pytest.fixture
def app(monkeypatch, tmp_path):
    dsn = os.getenv("TASK09_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TASK09_TEST_DATABASE_URL to a dedicated local *_task09_demo database.")
    url = make_url(dsn)
    assert (url.database or "").endswith("_task09_demo")
    assert url.host in {"127.0.0.1", "localhost", "::1"}
    schema = f"task09_test_{uuid4().hex}"
    base = create_engine(url)
    with base.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        scoped = url.update_query_dict({"options": f"-csearch_path={schema}"})
        scoped_dsn = scoped.render_as_string(hide_password=False)
        monkeypatch.setenv("DATABASE_URL", scoped_dsn)
        command.upgrade(Config("alembic.ini"), "head")
        instance = create_demo_app({
            "DATABASE_URL": scoped_dsn, "TESTING": True, "FILE_STORAGE_DIR": str(tmp_path),
            "JWT_SECRET": "task09-only-test-key-with-32-or-more-characters",
        })
        try:
            factory = instance.extensions["session_factory"]
            with factory() as session:
                seed(session)
                session.commit()
            with instance.app_context():
                seed_demo_data(factory)
            yield instance
        finally:
            instance.extensions["engine"].dispose()
    finally:
        with base.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        base.dispose()


def login(client, username="s01", password="Stud@123"):
    response = client.post("/api/login", json={"login": username, "password": password})
    return {"Authorization": f"Bearer {response.json['access_token']}"}


def upload(client, headers, name, data):
    response = client.post("/api/files", headers=headers, data={"file": (BytesIO(data), name)})
    assert response.status_code == 201
    return response.json["file_id"]


def submit(client, headers, aid, *files, note=""):
    return client.post(f"/api/assignments/{aid}/submissions", headers=headers, json={
        "files": [{"file_id": file_id, "kind": kind} for file_id, kind in files],
        "note": note,
    })


def zip_bytes(entries):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name, source in entries:
            archive.writestr(name, source)
    return data.getvalue()


def test_browser_api_chain_version_grade_source_and_permissions(app):
    client = app.test_client()
    student = login(client)
    other = login(client, "s02")
    teacher = login(client, "t01", "Teach@123")
    outside_teacher = login(client, "t02", "Teach@123")
    assignments = client.get("/api/assignments", headers=student).json["items"]
    assert len(assignments) == 3
    assert client.get("/api/assignments", headers=other).json["items"] == []
    assert client.get(f"/api/assignments/{DEMO_ASSIGNMENT}", headers=other).status_code == 404
    endpoint = f"/api/assignments/{DEMO_ASSIGNMENT}/submissions"
    v1, = client.get(endpoint, headers=student).json["items"]
    new_archive = zip_bytes([("main.py", "x = 2"), ("src/main.py", "x = 3")])
    file_id = upload(client, student, "assignment.zip", new_archive)
    result = submit(client, student, DEMO_ASSIGNMENT, (file_id, "archive"), note="第二版")
    assert result.status_code == 201, result.json
    v2, history_v1 = client.get(endpoint, headers=student).json["items"]
    assert v2["revision"] == 2 and v2["note"] == "第二版"
    assert history_v1 == v1
    assert len(client.get(endpoint, headers=teacher).json["items"]) == 2
    assert client.get(endpoint, headers=outside_teacher).status_code == 404
    assert client.get(endpoint + "?student_id=u-s02", headers=student).status_code == 404

    old, new = (f"/api/submissions/{version['submission_id']}" for version in (v1, v2))
    grade = client.get(old + "/grade", headers=student).json
    assert grade["score"] == 0 and grade["status"] == "graded" and grade["comment"]
    assert client.get(new + "/grade", headers=student).json["status"] == "pending"
    assert client.get(old + "/grade", headers=other).status_code == 404
    assert client.get(new, headers=other).status_code == 404
    assert client.get(new + f"/files/{file_id}", headers=other).status_code == 404
    assert client.get(old + f"/files/{file_id}", headers=student).status_code == 404
    assert client.get(new + f"/files/{file_id}", headers=teacher).data == new_archive

    members = {file["name"]: file for file in v2["files"] if file["parent_file_id"]}
    assert len({file["file_id"] for file in members.values()}) == 2
    factory = app.extensions["session_factory"]
    with app.app_context(), factory() as session:
        actor = load_current_actor(session, "u-t01")
        for path, source in [("main.py", "x = 2"), ("src/main.py", "x = 3")]:
            assert read_submission_text(session, actor, v2["submission_id"], members[path]["file_id"])["source"] == source
        old_source = read_submission_text(session, actor, v1["submission_id"], v1["files"][0]["file_id"])
        assert old_source["source"] == "threshold = 128\n"
        with pytest.raises(SubmissionError, match="不可读|不在可读范围"):
            read_submission_text(session, actor, v1["submission_id"], members["main.py"]["file_id"])

    with factory.begin() as session:
        session.execute(text("DELETE FROM class_members WHERE user_id = 'u-s01' AND class_id = 'c1'"))
    assert client.get(new, headers=student).status_code == 404
    assert submit(client, student, DEMO_ASSIGNMENT, (file_id, "archive")).status_code == 404


def test_failed_submission_is_atomic_and_does_not_emit(app):
    client = app.test_client()
    student = login(client)
    other = login(client, "s02")
    valid = upload(client, student, "ok.zip", zip_bytes([("src/main.py", "x = 1")]))
    invalid = upload(client, student, "invalid.zip", zip_bytes([("../main.py", "x = 1")]))
    unknown = upload(client, other, "private.py", b"x = 1")
    storage = Path(app.config["FILE_STORAGE_DIR"])
    before = set(path for path in storage.rglob("*") if path.is_file())
    oversized = client.post("/api/files", headers=student, data={
        "file": (BytesIO(b"x" * (10 * 1024**2 + 1)), "oversize.py"),
    })
    assert oversized.status_code == 413
    assert submit(client, student, DEMO_CLOSED, (valid, "archive")).status_code == 409
    assert submit(client, student, DEMO_FRESH, (unknown, "code")).status_code == 404
    assert submit(client, student, DEMO_FRESH, (valid, "archive"), (invalid, "archive")).status_code == 400
    assert set(path for path in storage.rglob("*") if path.is_file()) == before
    with app.extensions["session_factory"]() as session:
        assert session.scalar(select(func.count()).select_from(Submission)) == 1
        assert session.scalar(select(func.count()).select_from(SubmissionEvent)) == 1


def test_concurrent_submit_and_event_retry(app):
    client = app.test_client()
    student = login(client)
    f1 = upload(client, student, "a.py", b"x = 1")
    f2 = upload(client, student, "b.py", b"x = 2")

    def send(file_id):
        response = submit(app.test_client(), student, DEMO_FRESH, (file_id, "code"))
        assert response.status_code == 201, response.json
        return response.json["revision"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(send, (f1, f2))) == [1, 2]

    factory = app.extensions["session_factory"]
    attempted = []

    def failed(event):
        attempted.append(event["event_id"])
        raise RuntimeError("sink unavailable")

    with factory() as session, pytest.raises(RuntimeError, match="sink unavailable"):
        deliver_submission_events(session, failed)
    delivered = {}

    def collector(event):
        record_event(event, delivered)

    with factory() as session:
        assert deliver_submission_events(session, collector) == 3
        assert attempted[0] in delivered
        assert all(event["status"] == "submitted" for event in delivered.values())
        assert deliver_submission_events(session, collector) == 0
