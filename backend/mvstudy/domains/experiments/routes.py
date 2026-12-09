"""A1–A3 的 HTTP 面（3 号）。

身份来源与 8 号一致：优先 flask.g.current_actor（01 号 JWT 中间件注入），
demo 退化为 X-Actor 请求头，01 号接入后本文件无需改动。
产物下载为本地样例路径；20 号票改为经 F1 授权读取。
"""
from __future__ import annotations

import os
from typing import Any

from flask import Blueprint, Flask, current_app, g, jsonify, request, send_file

from mvstudy.domains.cases import (
    case_version_exists,
    is_algorithm_bound,
    list_algorithm_bindings,
)

from . import executor, registry, store

experiments_api = Blueprint("experiments", __name__, url_prefix="/api")


def _error(code: str, message: str, status: int):
    return jsonify({"error": {"code": code, "message": message}}), status


def _actor() -> dict[str, Any] | None:
    actor = getattr(g, "current_actor", None)
    if isinstance(actor, dict):
        return actor
    # X-Actor 只服务本地测试宿主（dev_app 打开 EXPERIMENTS_DEMO）。
    # 正式应用里未登录请求必须 401：凭一个请求头就能变成某个账号，
    # 就能以那人身份上传文件、启动执行，这是不能带进生产的口子。
    if not current_app.config.get("EXPERIMENTS_DEMO"):
        return None
    raw = request.headers.get("X-Actor")
    if raw:
        import json
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else None
        except (ValueError, TypeError):
            return None
    return None


def _actor_id() -> str | None:
    actor = _actor()
    return actor.get("user_id") if actor else None


# ---- 14 号票：案例版本 ↔ 算法绑定以 cases 域的 case_algorithms 为准 ----
#
# registry 里的 _CASE_ALGORITHMS 只是本地样例的固定绑定（create_experiments_app
# 没有数据库）。正式应用里绑定由 2 号在 C2 发布时写入，A1 列清单、A2 判绑定
# 都必须读那张表，否则"发布成功、启动 404"。
#
# 规则只有一条：**有宿主持久层就只读库，没有才退回样例绑定**。
# 两边混用会让库里的同名案例被样例绑定遮蔽，排查起来毫无线索。


def _has_database() -> bool:
    return current_app.extensions.get("session_factory") is not None


def _case_query(query, default):
    """借宿主的 session_factory 读 cases 域；本地宿主持久层缺失时返回 default。"""

    factory = current_app.extensions.get("session_factory")
    if factory is None:
        return default
    session = factory()
    try:
        return query(session)
    finally:
        session.close()


def _case_version_visible(case_id: str, version: int) -> bool:
    """正式应用看 cases 域有没有这个已发布版本；本地宿主看 registry 的样例绑定。"""

    if _has_database():
        return _case_query(lambda s: case_version_exists(s, case_id, version), False)
    return registry.case_version_visible(case_id, version)


def _algorithm_bindings(case_id: str, version: int) -> list[dict[str, str]]:
    if _has_database():
        return _case_query(lambda s: list_algorithm_bindings(s, case_id, version), [])
    fixed = registry._CASE_ALGORITHMS.get((case_id, version), [])
    return [{"algorithm_id": i, "algorithm_version": v} for i, v in fixed]


def _binding_ok(
    case_id: str, version: int, algorithm_id: str, algorithm_version: str
) -> bool:
    if _has_database():
        return _case_query(
            lambda s: is_algorithm_bound(
                s, case_id, version, algorithm_id, algorithm_version
            ),
            False,
        )
    return (algorithm_id, algorithm_version) in registry._CASE_ALGORITHMS.get(
        (case_id, version), []
    )


def _algorithm_items(keys: list[dict[str, str]]) -> list[dict[str, Any]]:
    """绑定键 → A1 的完整定义；登记目录里已下线的版本直接跳过。"""

    items: list[dict[str, Any]] = []
    for key in keys:
        spec = registry.get_algorithm(key["algorithm_id"], key["algorithm_version"])
        if spec is not None:
            items.append(spec)
    return items


@experiments_api.before_request
def require_experiment_access():
    # 演示宿主保留 X-Actor；正式入口与案例页使用同一功能权限。
    if not current_app.config.get("EXPERIMENTS_DEMO"):
        actor = _actor()
        if not actor:
            return _error("unauthenticated", "请先登录。", 401)
        if "case.read" not in actor.get("permissions", []):
            return _error("forbidden", "缺少 case.read 权限。", 403)
        if request.endpoint in {"experiments.submit_run", "experiments.register_local_upload"}:
            if "run.create" not in actor.get("permissions", []):
                return _error("forbidden", "缺少 run.create 权限。", 403)


@experiments_api.get("/algorithms")
def list_algorithms_route():
    if not _actor_id():
        return _error("unauthenticated", "请先登录。", 401)
    case_id = request.args.get("case_id")
    version_raw = request.args.get("version")
    if (case_id is None) != (version_raw is None):
        # 只给一半会筛出空清单，调用方会以为"这版没绑算法"；明确报错更省事。
        return _error("invalid_params", "case_id 与 version 需同时提供。", 400)
    version = None
    if version_raw is not None:
        try:
            version = int(version_raw)
        except ValueError:
            return _error("invalid_params", "version 必须是整数。", 400)
    if case_id is not None and version is not None:
        if not _case_version_visible(case_id, version):
            return _error("not_found", "案例版本不可见。", 404)
        return jsonify({"items": _algorithm_items(_algorithm_bindings(case_id, version))})
    return jsonify({"items": registry.list_algorithms()})


@experiments_api.post("/experiments/local-files")
def register_local_upload():
    """本地样例：接收上传图片并登记 file_id。01 号 F1 就绪后由 F1 上传替代。"""
    actor_id = _actor_id()
    if not actor_id:
        return _error("unauthenticated", "请先登录。", 401)
    file = request.files.get("file")
    if file is None or not file.filename:
        return _error("invalid_file", "缺少上传文件。", 400)
    if file.mimetype not in ("image/png", "image/jpeg"):
        return _error("file_type_not_allowed", "仅支持 png/jpg 图片。", 415)
    output_dir = current_app.extensions.get("experiments_output_dir") or "."
    os.makedirs(output_dir, exist_ok=True)
    path = os.path.join(output_dir, f"in_{store.new_id('upload')}")
    limit = current_app.config.get("MAX_FILE_BYTES", 512 * 1024)
    data = file.stream.read(limit + 1)
    if len(data) > limit:
        return _error("payload_too_large", "文件超过大小限制。", 413)
    output = open(path, "xb")
    try:
        with output:
            output.write(data)
    except OSError:
        os.remove(path)
        raise
    file_id = store.new_id("file")
    with store._lock(current_app):
        store._files(current_app)[file_id] = {
            "file_id": file_id, "owner_id": actor_id,
            "path": path, "media_type": file.mimetype,
        }
    return jsonify({"file_id": file_id}), 201


@experiments_api.post("/runs")
def submit_run():
    actor_id = _actor_id()
    if not actor_id:
        return _error("unauthenticated", "请先登录。", 401)
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _error("invalid_json", "请求内容必须是 JSON 对象。", 400)

    algorithm_id = body.get("algorithm_id")
    algorithm_version = body.get("algorithm_version")
    case_id = body.get("case_id")
    version = body.get("version")
    input_file_id = body.get("input_file_id")

    if not all(isinstance(v, str) and v for v in (algorithm_id, algorithm_version, case_id, input_file_id)) \
            or type(version) is not int or version < 1:
        return _error("invalid_params", "缺少必填字段或字段类型错误。", 400)

    spec = registry.get_algorithm(algorithm_id, algorithm_version)
    if spec is None:
        return _error("not_found", "算法或版本不存在。", 404)
    if not _case_version_visible(case_id, version):
        return _error("not_found", "案例版本不可见。", 404)
    if not _binding_ok(case_id, version, algorithm_id, algorithm_version):
        return _error("not_found", "该案例版本未绑定此算法。", 404)

    infile = store.get_file(current_app, input_file_id)
    if infile is None:
        return _error("not_found", "输入文件不存在。", 404)
    if infile["owner_id"] != actor_id:
        return _error("not_found", "输入文件不存在。", 404)

    params, err = registry.validate_params(spec, body.get("params", {}))
    if err:
        return _error("invalid_params", err, 400)   # 入队前拒绝，不启动执行单元

    run_id = store.new_id("run")
    run = {
        "run_id": run_id, "owner_id": actor_id,
        "class_id": body.get("class_id"), "case_id": case_id, "version": version,
        "algorithm_id": algorithm_id, "algorithm_version": algorithm_version,
        "input_file_id": input_file_id, "input_path": infile["path"],
        "params": params, "spec": spec, "status": "queued",
        "created_at": _now_iso(), "started_at": None, "ended_at": None,
        "elapsed_ms": None, "outputs": [], "error": None,
    }
    store.create_run(current_app, run)
    executor.execute(current_app._get_current_object(), run_id)
    return jsonify({"run_id": run_id, "status": "queued"}), 202


def _now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _public_run(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_id": run["run_id"], "status": run["status"],
        "outputs": run.get("outputs", []), "elapsed_ms": run.get("elapsed_ms"),
        "error": run.get("error"),
    }


@experiments_api.get("/runs/<run_id>")
def get_run_route(run_id: str):
    actor_id = _actor_id()
    if not actor_id:
        return _error("unauthenticated", "请先登录。", 401)
    run = store.get_run(current_app, run_id)
    if run is None or run["owner_id"] != actor_id:
        return _error("not_found", "运行记录不存在。", 404)
    return jsonify(_public_run(run))


@experiments_api.get("/runs")
def list_runs_route():
    actor_id = _actor_id()
    if not actor_id:
        return _error("unauthenticated", "请先登录。", 401)
    items = [_public_run(r) for r in store.list_runs(current_app, actor_id)]
    return jsonify({"items": items, "total": len(items)})


@experiments_api.get("/runs/<run_id>/outputs/<file_id>")
def download_output(run_id: str, file_id: str):
    """本地样例产物读取。20 号票改为 F1 授权下载。"""
    actor_id = _actor_id()
    if not actor_id:
        return _error("unauthenticated", "请先登录。", 401)
    run = store.get_run(current_app, run_id)
    if run is None or run["owner_id"] != actor_id:
        return _error("not_found", "运行记录不存在。", 404)
    if not any(item["file_id"] == file_id for item in run.get("outputs", [])):
        return _error("not_found", "产物不存在。", 404)
    f = store.get_file(current_app, file_id)
    if f is None or f["owner_id"] != actor_id:
        return _error("not_found", "产物不存在。", 404)
    if not os.path.exists(f["path"]):
        return _error("not_found", "产物已失效。", 404)
    return send_file(f["path"], mimetype=f["media_type"])
