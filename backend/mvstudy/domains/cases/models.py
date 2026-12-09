"""2 号域模型：案例目录、案例版本、材料、算法绑定。

字段、约束以 docs/database.md「案例、材料、算法」为准。
本域独占写入：cases、case_versions、materials、case_algorithms。
``algorithms`` 表由 13 号票负责（当前是 registry.py 的内存登记目录），
本域不建，见 CaseAlgorithm 的说明。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from mvstudy.db import Base

MATERIAL_KINDS = (
    "lecture",
    "code",
    "dataset",
    "exercise",
    "answer",
    "reference",
    "image",
    "annotation",
    "curve",
)
VISIBILITIES = ("course", "staff")

_KIND_SQL = ", ".join(f"'{kind}'" for kind in MATERIAL_KINDS)
_VISIBILITY_SQL = ", ".join(f"'{scope}'" for scope in VISIBILITIES)


class Case(Base):
    """案例主体：只保留最新已发布版本号，正文在 case_versions。

    (case_id, current_version) 指向 case_versions，与 case_versions.case_id
    构成互相引用，建表时用 use_alter 延后补外键；同时声明可延迟检查，
    使「先写 cases 再写 case_versions」在同一事务内合法。
    """

    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint("current_version >= 1", name="ck_cases_current_version"),
        ForeignKeyConstraint(
            ["case_id", "current_version"],
            ["case_versions.case_id", "case_versions.version"],
            name="fk_cases_current_version",
            use_alter=True,
            deferrable=True,
            initially="DEFERRED",
        ),
    )

    case_id: Mapped[str] = mapped_column(Text, primary_key=True)
    current_version: Mapped[int] = mapped_column(Integer, nullable=False)


class CaseVersion(Base):
    """一次发布产生的版本；已发布内容保留，不改写。"""

    __tablename__ = "case_versions"
    __table_args__ = (
        CheckConstraint("version >= 1", name="ck_case_versions_version"),
        Index("ix_case_versions_category_level", "category", "level"),
    )

    case_id: Mapped[str] = mapped_column(
        ForeignKey("cases.case_id", name="fk_case_versions_case"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Material(Base):
    """案例某一版本下的一份材料：讲义、代码、数据、习题、答案、参考实现等。

    字节在受控文件存储里，本表只存 file_id 引用与可见范围。
    """

    __tablename__ = "materials"
    __table_args__ = (
        ForeignKeyConstraint(
            ["case_id", "version"],
            ["case_versions.case_id", "case_versions.version"],
            name="fk_materials_case_version",
        ),
        CheckConstraint(f"kind IN ({_KIND_SQL})", name="ck_materials_kind"),
        CheckConstraint(f"visibility IN ({_VISIBILITY_SQL})", name="ck_materials_visibility"),
        Index("ix_materials_case_version", "case_id", "version"),
    )

    material_id: Mapped[str] = mapped_column(Text, primary_key=True)
    case_id: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    file_id: Mapped[str] = mapped_column(
        ForeignKey("files.file_id", name="fk_materials_file"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    visibility: Mapped[str] = mapped_column(Text, nullable=False)


class CaseAlgorithm(Base):
    """按案例版本保存算法绑定；两个复合外键与迁移保持一致。"""

    __tablename__ = "case_algorithms"
    __table_args__ = (
        ForeignKeyConstraint(
            ["case_id", "version"],
            ["case_versions.case_id", "case_versions.version"],
            name="fk_case_algorithms_case_version",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["algorithm_id", "algorithm_version"],
            ["algorithms.algorithm_id", "algorithms.algorithm_version"],
            name="fk_case_algorithms_algorithm",
            ondelete="RESTRICT",
        ),
        Index("ix_case_algorithms_case_version", "case_id", "version"),
    )

    case_id: Mapped[str] = mapped_column(Text, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    algorithm_id: Mapped[str] = mapped_column(Text, primary_key=True)
    algorithm_version: Mapped[str] = mapped_column(Text, primary_key=True)
