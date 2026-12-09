"""案例版本 ↔ 登记算法的绑定查询（14 号票）。

只读、**不做授权**：调用方已经各自完成身份与可见范围判定——C1 详情走
``access.require``，A1/A2 走宿主注入的 ``g.current_actor``。这里再判一次
只会产生两套结论。

为什么要有这个模块：A1 要按 ``(case_id, version)`` 列出该版绑定的算法，
A2 要判断"这个版本到底绑没绑这个算法"，而 3 号的 ``registry.py`` 里还留着一份
硬编码的 ``_CASE_ALGORITHMS``（本地样例用）。绑定既然由 2 号写入本域的
``case_algorithms``，读取就必须以本表为准，否则"发布成功但启动 404"。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CaseAlgorithm, CaseVersion


def case_version_exists(session: Session, case_id: str, version: int) -> bool:
    """该案例版本是否已发布。A1 用它区分"版本不存在"（404）与"没绑定算法"（空清单）。"""

    return session.get(CaseVersion, (case_id, version)) is not None


def list_algorithm_bindings(session: Session, case_id: str, version: int) -> list[dict]:
    """该版本绑定的算法清单，元素形如 ``{algorithm_id, algorithm_version}``。

    算法版本是文本标识，排序不改变其类型。
    """

    rows = session.execute(
        select(CaseAlgorithm).where(
            CaseAlgorithm.case_id == case_id, CaseAlgorithm.version == version
        )
    ).scalars().all()
    ordered = sorted(rows, key=lambda row: (row.algorithm_id, row.algorithm_version))
    return [
        {"algorithm_id": row.algorithm_id, "algorithm_version": row.algorithm_version}
        for row in ordered
    ]


def is_algorithm_bound(
    session: Session, case_id: str, version: int, algorithm_id: str, algorithm_version: str
) -> bool:
    """A2 的绑定判定：四列都命中才算绑过。"""

    return (
        session.get(CaseAlgorithm, (case_id, version, algorithm_id, algorithm_version))
        is not None
    )
