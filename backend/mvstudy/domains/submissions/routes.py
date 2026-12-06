from io import BytesIO

from flask import Blueprint, current_app, g, jsonify, request, send_file

from mvstudy.domains.platform import safe_name

from . import inspect_files, SubmissionError
from .service import create_submission, download_submission_file, get_submission, list_submissions

submissions_api = Blueprint("submissions", __name__, url_prefix="/api")


def _error(code, message, status):
    return jsonify({"error": {"code": code, "message": message}}), status


@submissions_api.post("/submissions/inspect-files")
def inspect_selected_file():
    actor = g.get("current_actor")
    if actor is None:
        return _error("unauthenticated", "请先登录。", 401)
    if "submission.write" not in actor["permissions"]:
        return _error("forbidden", "当前账号没有提交作业权限。", 403)

    # This preview has its own limit. The persistent F1 upload limit still applies to F1.
    request.max_content_length = inspect_files.MAX_UPLOAD_BYTES + 64 * 1024
    request.max_form_parts = 1
    files = request.files.getlist("file")
    if len(files) != 1 or not files[0].filename:
        return _error("invalid_files", "请选择一个文件进行检查。", 400)
    upload = files[0]
    try:
        report = inspect_files.inspect_attachment(
            upload.filename, upload.read(inspect_files.MAX_UPLOAD_BYTES + 1)
        )
    except inspect_files.InspectionError as error:
        code = "payload_too_large" if error.status == 413 else "invalid_files"
        return _error(code, str(error), error.status)
    return jsonify(report), 200, {"Cache-Control": "no-store"}


@submissions_api.errorhandler(SubmissionError)
def submission_error(error):
    return _error(error.code, str(error), error.status)


def _current_actor():
    actor = g.get("current_actor")
    if actor is None:
        raise SubmissionError("unauthenticated", "请先登录。", 401)
    return actor


@submissions_api.post("/assignments/<assignment_id>/submissions")
def submit_view(assignment_id):
    actor = _current_actor()
    with current_app.extensions["session_factory"]() as session:
        result = create_submission(session, actor, assignment_id, request.get_json(silent=True))
    return jsonify(result), 201


@submissions_api.get("/assignments/<assignment_id>/submissions")
def submissions_view(assignment_id):
    actor = _current_actor()
    with current_app.extensions["session_factory"]() as session:
        items = list_submissions(session, actor, assignment_id, request.args.get("student_id"))
    return jsonify({"items": items}), 200, {"Cache-Control": "no-store"}


@submissions_api.get("/submissions/<submission_id>")
def submission_view(submission_id):
    actor = _current_actor()
    with current_app.extensions["session_factory"]() as session:
        result = get_submission(session, actor, submission_id)
    return jsonify(result), 200, {"Cache-Control": "no-store"}


@submissions_api.get("/submissions/<submission_id>/files/<file_id>")
def download_view(submission_id, file_id):
    actor = _current_actor()
    with current_app.extensions["session_factory"]() as session:
        name, data = download_submission_file(session, actor, submission_id, file_id)
    response = send_file(
        BytesIO(data), mimetype="application/octet-stream", as_attachment=True,
        download_name=safe_name(name, file_id),
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
