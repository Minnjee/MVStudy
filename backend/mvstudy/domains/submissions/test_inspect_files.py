from io import BytesIO
from stat import S_IFLNK
from zipfile import ZipFile, ZipInfo

import pytest
from flask import Flask, g, request

from . import inspect_files
from .routes import submissions_api


def archive(*entries):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as output:
        for name, data in entries:
            output.writestr(name, data)
    return buffer.getvalue()


@pytest.fixture
def client():
    app = Flask(__name__)
    app.register_blueprint(submissions_api)

    @app.before_request
    def actor():
        role = request.headers.get("X-Test-Role")
        g.current_actor = None if role is None else {
            "permissions": ["submission.write"] if role == "student" else []
        }

    return app.test_client()


def preview(client, name, data, role="student"):
    return client.post(
        "/api/submissions/inspect-files",
        data={"file": (BytesIO(data), name)},
        headers={"X-Test-Role": role} if role else {},
    )


def test_preview_distinguishes_archive_members_and_reselection(client):
    data = archive(("main.py", b"x = 1"), ("src/main.py", b"x = 2"), ("plot.png", b"plot"))
    response = preview(client, "work.zip", data)
    assert response.status_code == 200
    item = response.json
    assert (item["name"], item["kind"]) == ("work.zip", "archive")
    assert [(member["name"], member["reviewable"]) for member in item["members"]] == [
        ("main.py", True), ("src/main.py", True), ("plot.png", False)
    ]
    assert item["members"][0]["language"] == "python"
    replacement = preview(client, "work.zip", archive(("new.c", b"int x;")))
    assert [member["name"] for member in replacement.json["members"]] == ["new.c"]


@pytest.mark.parametrize("path", ["../main.py", "/main.py", "C:/main.py", "src\\main.py", "src/./main.py"])
def test_unsafe_paths_fail(client, path):
    assert preview(client, "work.zip", archive((path, b"pass"))).status_code == 400


def test_links_duplicates_and_corrupt_archive_fail(client):
    link = ZipInfo("main.py")
    link.create_system = 3
    link.external_attr = (S_IFLNK | 0o777) << 16
    assert preview(client, "work.zip", archive((link, b"src/main.py"))).status_code == 400
    with pytest.warns(UserWarning, match="Duplicate name"):
        duplicate = archive(("main.py", b"pass"), ("main.py", b"pass"))
    assert preview(client, "work.zip", duplicate).status_code == 400
    assert preview(client, "work.zip", b"not an archive").status_code == 400


def test_file_and_expansion_limits(client, monkeypatch):
    monkeypatch.setattr(inspect_files, "MAX_EXPANDED_BYTES", 10)
    assert preview(client, "work.zip", archive(("main.py", b"x" * 11))).status_code == 413
    monkeypatch.setattr(inspect_files, "MAX_MEMBERS", 1)
    assert preview(client, "work.zip", archive(("a.py", b"x"), ("b.py", b"x"))).status_code == 413
    monkeypatch.setattr(inspect_files, "MAX_UPLOAD_BYTES", 8)
    assert preview(client, "main.py", b"x" * 8).status_code == 200
    assert preview(client, "main.py", b"x" * 9).status_code == 413


def test_unsupported_contents_are_listed_with_reason(client):
    assert preview(client, "main.py", b"\xff").json["reason"] == "unsupported_encoding"
    assert preview(client, "main.py", b"x" * (512 * 1024 + 1)).json["reason"] == "source_too_large"
    assert preview(client, "plot.png", b"plot").json["kind"] == "image"


def test_preview_requires_submission_permission(client):
    assert preview(client, "a.py", b"pass", role=None).status_code == 401
    assert preview(client, "a.py", b"pass", role="teacher").status_code == 403
