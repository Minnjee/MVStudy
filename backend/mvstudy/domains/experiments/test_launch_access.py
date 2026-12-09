"""正式挂载实验接口的权限、上传限额和产物关联边界。"""

from io import BytesIO

import pytest
from flask import Flask, g

from . import experiments_api
from . import store


@pytest.fixture
def app(tmp_path):
    app = Flask(__name__)
    app.config.update(TESTING=True, MAX_FILE_BYTES=4)
    app.extensions["experiments_output_dir"] = str(tmp_path)
    app.register_blueprint(experiments_api)

    @app.before_request
    def identity():
        g.current_actor = app.config.get("ACTOR")

    return app


def test_formal_routes_reject_spoofed_identity_and_revoked_permission(app):
    client = app.test_client()
    for path in ("/api/algorithms", "/api/runs", "/api/runs/x/outputs/y"):
        assert client.get(path, headers={"X-Actor": '{"user_id":"u1"}'}).status_code == 401
    app.config["ACTOR"] = {"user_id": "u1", "permissions": []}
    assert client.get("/api/algorithms").status_code == 403
    assert client.post("/api/runs", json={}).status_code == 403
    assert client.post("/api/experiments/local-files").status_code == 403
    app.config["ACTOR"] = {"user_id": "u1", "permissions": ["case.read"]}
    assert client.get("/api/algorithms").status_code == 200
    assert client.post("/api/runs", json={}).status_code == 403
    assert client.post("/api/experiments/local-files").status_code == 403


def test_oversized_upload_has_no_file_or_registration(app, tmp_path):
    app.config["ACTOR"] = {"user_id": "u1", "permissions": ["case.read", "run.create"]}
    client = app.test_client()
    response = client.post("/api/experiments/local-files", data={
        "file": (BytesIO(b"12345"), "input.png", "image/png"),
    })
    assert response.status_code == 413
    assert list(tmp_path.iterdir()) == []
    assert store._files(app) == {}
    response = client.post("/api/experiments/local-files", data={
        "file": (BytesIO(b"1234"), "input.png", "image/png"),
    })
    assert response.status_code == 201
    assert store.get_file(app, response.json["file_id"])["owner_id"] == "u1"


def test_download_requires_run_output_membership_and_owner(app, tmp_path):
    app.config["ACTOR"] = {"user_id": "u1", "permissions": ["case.read", "run.create"]}
    path = tmp_path / "result.png"
    path.write_bytes(b"output")
    with app.app_context():
        output = store.register_local_file(str(path), "u1")
        unrelated = store.register_local_file(str(path), "u1")
    store.create_run(app, {"run_id": "run1", "owner_id": "u1", "outputs": [{"file_id": output}]})
    client = app.test_client()
    assert client.get(f"/api/runs/run1/outputs/{unrelated}").status_code == 404
    app.config["ACTOR"]["permissions"] = ["case.read"]
    assert client.get(f"/api/runs/run1/outputs/{output}").data == b"output"
    app.config["ACTOR"] = {"user_id": "u2", "permissions": ["case.read", "run.create"]}
    assert client.get(f"/api/runs/run1/outputs/{output}").status_code == 404


def test_partial_case_filter_and_boolean_version_are_rejected(app):
    app.config["ACTOR"] = {"user_id": "u1", "permissions": ["case.read", "run.create"]}
    client = app.test_client()
    for query in ("case_id=demo-edge", "version=1"):
        assert client.get(f"/api/algorithms?{query}").status_code == 400
    assert client.post("/api/runs", json={
        "case_id": "demo-edge", "version": True, "algorithm_id": "edge",
        "algorithm_version": "1", "input_file_id": "file1",
    }).status_code == 400
