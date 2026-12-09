"""C1：案例列表与指定版本详情。

只读。可见范围一律走 ``access.py``，不在这里再写一遍 if；
材料字节一律走 1 号 F1 的 ``read_bytes()``。

两条容易踩的红线：

1. 列表只读 ``current_version``，详情永远按 URL 里的 version 取——
   旧链接必须还能打开旧版（12 号票验收的核心）。
2. ``read_bytes()`` 只校验文件存在、**不校验身份**，所以必须先过
   ``can_read_material()`` 再调它；不可见与不存在统一 404，不泄露存在性。
"""

from __future__ import annotations

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from mvstudy.domains.platform import File, read_bytes

from . import access
from .bindings import list_algorithm_bindings
from .content import parse_material
from .errors import not_found
from .models import MATERIAL_KINDS, Case, CaseVersion, Material

DEFAULT_LIMIT = 50
READ_PERMISSION = "case.read"
# 材料展示顺序：讲义 → 代码 → 数据 → 习题 → 答案 → 参考实现 → 图 → 标注 → 曲线。
# 直接用 kind 字母序会把 answer 排到第一个，教师打开详情先看到答案，很怪。
_KIND_ORDER = {kind: index for index, kind in enumerate(MATERIAL_KINDS)}


def list_cases(
    session: Session,
    actor: dict | None,
    *,
    keyword: str | None = None,
    category: str | None = None,
    level: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> list[dict]:
    """案例列表：一条案例只出现一次，封面数据取它当前已发布的版本。"""

    access.require(actor, READ_PERMISSION)

    stmt = select(Case, CaseVersion).join(
        CaseVersion,
        and_(
            CaseVersion.case_id == Case.case_id,
            CaseVersion.version == Case.current_version,
        ),
    )
    if category:
        stmt = stmt.where(CaseVersion.category == category)
    if level:
        stmt = stmt.where(CaseVersion.level == level)
    if keyword and keyword.strip():
        pattern = _keyword_pattern(keyword)
        stmt = stmt.where(
            or_(
                CaseVersion.title.ilike(pattern, escape="\\"),
                CaseVersion.description.ilike(pattern, escape="\\"),
                CaseVersion.category.ilike(pattern, escape="\\"),
            )
        )

    rows = session.execute(
        stmt.order_by(CaseVersion.published_at.desc(), Case.case_id).limit(_clamp_limit(limit))
    ).all()
    return [
        {
            "case_id": case.case_id,
            "version": version.version,
            "title": version.title,
            "category": version.category,
            "level": version.level,
        }
        for case, version in rows
    ]


def read_case(session: Session, actor: dict | None, case_id: str, version: int) -> dict:
    """案例详情：按指定版本取，不跟随 current_version。

    这就是"旧链接永远旧版本"的实现点：即便案例已经发到 v3，
    请求 v1 仍然返回 v1 的标题、描述与材料清单。
    """

    access.require(actor, READ_PERMISSION)

    row = session.get(CaseVersion, (case_id, version))
    if row is None:
        raise not_found()

    materials = (
        session.execute(
            select(Material).where(Material.case_id == case_id, Material.version == version)
        )
        .scalars()
        .all()
    )

    # 与列表下载共用同一判定函数，保证两处结论一致。
    visible = access.visible_materials(actor, materials)
    visible.sort(key=lambda item: (_KIND_ORDER.get(item.kind, len(_KIND_ORDER)), item.material_id))
    return {
        "case_id": case_id,
        "version": version,
        "title": row.title,
        "category": row.category,
        "level": row.level,
        "description": row.description,
        "materials": [
            {
                "material_id": item.material_id,
                "kind": item.kind,
                "file_id": item.file_id,
                "title": item.title,
                "visibility": item.visibility,
            }
            for item in visible
        ],
        # 绑定按版本读：升级后的新版本有自己的绑定，旧版本仍返回旧算法版本。
        "algorithms": list_algorithm_bindings(session, case_id, version),
    }


def read_material(
    session: Session,
    actor: dict | None,
    case_id: str,
    version: int,
    material_id: str,
    *,
    base_dir: str | None = None,
) -> dict:
    """单份材料的解析结果（讲义章节 / notebook 单元格 / 纯文本）。

    材料不存在、属于别的版本、或当前身份读不到，三种情况都返回 404，
    调用方无法据此判断"这份材料到底存不存在"。
    """

    access.require(actor, READ_PERMISSION)

    material = session.execute(
        select(Material).where(
            Material.material_id == material_id,
            Material.case_id == case_id,
            Material.version == version,
        )
    ).scalar_one_or_none()
    if material is None or not access.can_read_material(actor, material):
        raise not_found()

    meta = session.get(File, material.file_id)
    if meta is None:
        return _unavailable(material, "文件缺失")

    try:
        # 身份已在上面校验过；read_bytes 本身不看身份。
        raw = read_bytes(session, material.file_id, base_dir=base_dir)
    except (FileNotFoundError, ValueError):
        # 元信息在库里、字节被移走或 storage_key 损坏：同样按缺件降级。
        return _unavailable(material, "文件缺失")

    return {
        "material_id": material.material_id,
        "kind": material.kind,
        "title": material.title,
        "media_type": meta.media_type,
        **parse_material(raw, material.kind, meta.media_type),
    }


def _unavailable(material: Material, reason: str) -> dict:
    return {
        "material_id": material.material_id,
        "kind": material.kind,
        "title": material.title,
        "available": False,
        "reason": reason,
    }


def _clamp_limit(limit: int) -> int:
    """列表最多 50 条；非法值退回默认，不抛 500。"""

    try:
        value = int(limit)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return min(max(value, 1), DEFAULT_LIMIT)


def _keyword_pattern(keyword: str) -> str:
    """把用户输入转成 LIKE 模式，并转义 `%` `_` `\\`。

    不转义的话搜 ``100%`` 会变成"匹配任何内容"，关键词筛选就失真了。
    """

    escaped = (
        keyword.strip()
        .replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )
    return f"%{escaped}%"
