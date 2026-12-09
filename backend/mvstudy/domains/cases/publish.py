"""C2：新建案例与发布新版本。

三条规矩，少一条就会出"列表指向一个没有材料的版本"这种事故：

1. 版本号由服务端递增，调用方不能指定——否则两个人同时发布就撞主键。
2. 已发布的 (case_id, version) 永不改写，任何改动一律产生新版本。
3. 版本行、材料行、``cases.current_version`` 必须在同一个 ``commit`` 里落库。

材料字节不在这里：调用方先用 F1 上传拿到 ``file_id``，C2 只登记引用。
这一步也是"学生从文件路径读不到答案"能成立的前提——材料行带着 visibility，
而 F1 的下载接口只按 ``owner_id`` 授权。

算法绑定（14 号票）与材料同一事务落库：绑定按版本存行，旧版本的行永不改写，
所以"升级算法后从旧链接进入仍带原版本"是数据结构保证的，不靠调用方自觉。
登记版本是否存在问 A1 的 ``get_algorithm()``——未登记的版本一律 400，
否则库里会留下永远启动不起来的绑定。
"""

from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from mvstudy.domains.experiments import get_algorithm
from mvstudy.domains.platform import File

from . import access
from .errors import CatalogError, invalid, invalid_material, not_found, unknown_algorithm
from .models import MATERIAL_KINDS, VISIBILITIES, Case, CaseAlgorithm, CaseVersion, Material

# case_id 会出现在 URL 路径里，只允许小写字母/数字/连字符，2~63 位。
CASE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")


def create_case(
    session: Session, actor: dict | None, payload: dict | None
) -> dict:
    """新建一个案例，并发布它的 v1。"""

    access.require_case_manager(actor)

    body = _validate(payload)

    case_id = payload.get("case_id")
    if not isinstance(case_id, str) or not CASE_ID_PATTERN.fullmatch(case_id.strip()):
        raise invalid(
            "case_id 必须是 2~63 位小写字母、数字或连字符，且以字母或数字开头。"
        )
    case_id = case_id.strip()

    _require_files(session, actor, body["materials"])
    if session.get(Case, case_id) is not None:
        raise CatalogError("case_exists", "该案例编号已存在，请改用发布新版本。", 409)

    try:
        session.add(Case(case_id=case_id, current_version=1))
        session.add(_version_row(case_id, 1, body))
        session.flush()
        _write_materials(session, case_id, 1, body["materials"])
        _write_algorithms(session, case_id, 1, body["algorithms"])
        session.commit()
    except IntegrityError as error:
        # 唯一可能撞的约束就是 cases 主键（并发下两个请求同时过了上面的检查）。
        session.rollback()
        raise CatalogError(
            "case_exists", "该案例编号已存在，请改用发布新版本。", 409
        ) from error
    except Exception:
        session.rollback()
        raise
    return {"case_id": case_id, "version": 1}


def publish_version(
    session: Session, actor: dict | None, case_id: str, payload: dict | None
) -> dict:
    """在已有案例下发布下一个版本，并把 current_version 拨过去。"""

    access.require_case_manager(actor)

    # 锁住案例行：两个教师同时发布时，第二个会等第一个提交后再取版本号。
    # 不加锁的话两人都算出 max(version)+1，后提交的那个撞主键。
    case = session.execute(
        select(Case).where(Case.case_id == case_id).with_for_update()
    ).scalar_one_or_none()
    if case is None:
        raise not_found()

    body = _validate(payload)
    _require_files(session, actor, body["materials"])

    version = _next_version(session, case_id)
    try:
        session.add(_version_row(case_id, version, body))
        session.flush()
        _write_materials(session, case_id, version, body["materials"])
        _write_algorithms(session, case_id, version, body["algorithms"])
        # 同一事务里拨指针；旧版本行原样保留，旧链接才仍能打开旧版。
        case.current_version = version
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise CatalogError("version_conflict", "发布冲突，请重试。", 409) from error
    except Exception:
        session.rollback()
        raise
    return {"case_id": case_id, "version": version}


def _validate(payload: dict | None) -> dict:
    """校验并规范化请求体；返回的字段都已 strip。"""

    if not isinstance(payload, dict):
        raise invalid("请求内容必须是 JSON 对象。")
    body: dict = {}
    for field in ("title", "category", "level", "description"):
        value = payload.get(field)
        if not isinstance(value, str) or not value.strip():
            raise invalid(f"{field} 不能为空。")
        body[field] = value.strip()

    materials = payload.get("materials")
    if not isinstance(materials, list) or not materials:
        raise invalid_material("materials 至少要有一项。")
    body["materials"] = [_validate_material(item) for item in materials]

    algorithms = payload.get("algorithms", [])
    if not isinstance(algorithms, list):
        raise invalid("algorithms 必须是数组。")
    # 空数组合法：阅读版不绑定算法，详情页因此只显示材料。
    body["algorithms"] = _dedupe_algorithms(
        [_validate_algorithm(item) for item in algorithms]
    )
    return body


def _validate_algorithm(item: object) -> dict:
    """一项算法绑定：两个字段都必填，且必须能在 A1 的登记目录里查到。"""

    if not isinstance(item, dict):
        raise invalid("algorithms 的每一项必须是对象。")

    algorithm_id = item.get("algorithm_id")
    algorithm_version = item.get("algorithm_version")
    if not isinstance(algorithm_id, str) or not algorithm_id.strip():
        raise invalid("algorithms 的 algorithm_id 不能为空。")
    if not isinstance(algorithm_version, str) or not algorithm_version.strip():
        raise invalid("algorithms 的 algorithm_version 不能为空。")

    algorithm_id = algorithm_id.strip()
    algorithm_version = algorithm_version.strip()
    try:
        registered = get_algorithm(algorithm_id, algorithm_version)
    except Exception as error:  # 登记目录本身坏了，不能当成"算法不存在"
        raise CatalogError(
            "algorithm_catalog_unavailable", "算法目录暂时不可用，请稍后重试。", 503
        ) from error
    if registered is None:
        raise unknown_algorithm(
            f"算法 {algorithm_id} 的版本 {algorithm_version} 未登记。"
        )
    return {"algorithm_id": algorithm_id, "algorithm_version": algorithm_version}


def _dedupe_algorithms(items: list[dict]) -> list[dict]:
    """同一版里重复声明同一个算法只留一条。四列联合主键撞了会 500，这里先折叠。"""

    seen: set[tuple[str, str]] = set()
    unique: list[dict] = []
    for item in items:
        key = (item["algorithm_id"], item["algorithm_version"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _validate_material(item: object) -> dict:
    if not isinstance(item, dict):
        raise invalid_material("materials 的每一项必须是对象。")

    kind = item.get("kind")
    if kind not in MATERIAL_KINDS:
        raise invalid_material(f"未知材料类型：{kind}")
    visibility = item.get("visibility")
    if visibility not in VISIBILITIES:
        raise invalid_material(f"未知可见范围：{visibility}")

    title = item.get("title")
    if not isinstance(title, str) or not title.strip():
        raise invalid_material("材料的 title 不能为空。")
    file_id = item.get("file_id")
    if not isinstance(file_id, str) or not file_id.strip():
        raise invalid_material("材料的 file_id 不能为空。")

    return {
        "kind": kind,
        "file_id": file_id.strip(),
        "title": title.strip(),
        "visibility": visibility,
    }


def _require_files(session: Session, actor: dict, materials: list[dict]) -> None:
    """可发布本人的文件；复用他人的材料不能扩大原有可见范围。"""
    for item in materials:
        file_id = item["file_id"]
        file = session.get(File, file_id)
        if file is not None and file.owner_id == actor["user_id"]:
            continue
        if "case.read" in actor.get("permissions", []):
            shared = session.scalars(select(Material).where(Material.file_id == file_id))
            if any(access.can_read_material(actor, m)
                   and (m.visibility == "course" or item["visibility"] == "staff")
                   for m in shared):
                continue
        raise invalid_material("材料文件不存在或不可发布。")


def _next_version(session: Session, case_id: str) -> int:
    latest = session.execute(
        select(func.max(CaseVersion.version)).where(CaseVersion.case_id == case_id)
    ).scalar_one_or_none()
    return (latest or 0) + 1


def _version_row(case_id: str, version: int, body: dict) -> CaseVersion:
    return CaseVersion(
        case_id=case_id,
        version=version,
        title=body["title"],
        category=body["category"],
        level=body["level"],
        description=body["description"],
    )


def _write_materials(
    session: Session, case_id: str, version: int, materials: list[dict]
) -> None:
    """每版材料都是新行，ID 带版本号——不复用 v1 的材料 ID。"""

    for index, item in enumerate(materials, start=1):
        session.add(
            Material(
                material_id=f"{case_id}-v{version}-m{index}",
                case_id=case_id,
                version=version,
                kind=item["kind"],
                file_id=item["file_id"],
                title=item["title"],
                visibility=item["visibility"],
            )
        )
    session.flush()


def _write_algorithms(
    session: Session, case_id: str, version: int, algorithms: list[dict]
) -> None:
    """绑定行与版本行同生共死：每版重新声明，旧版的行不改、不删。"""

    for item in algorithms:
        session.add(
            CaseAlgorithm(
                case_id=case_id,
                version=version,
                algorithm_id=item["algorithm_id"],
                algorithm_version=item["algorithm_version"],
            )
        )
    session.flush()
