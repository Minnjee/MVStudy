"""case_algorithms：案例版本与登记算法的绑定（14 号票）

Revision ID: 0008_case_algorithms
Revises: 0007_algorithms
Create Date: 2026-12-07

字段依据 docs/database.md:45：四列联合 PK；前两列 → ``case_versions``（级联删除），
后两列 → ``algorithms``（13 号票的 ``0007_algorithms``，联合 PK
``(algorithm_id, algorithm_version)``）。写方为 2 号（C2 发布），读方为 3、6（A1/A2、工具层）。

编号说明：本票原先占用 ``0007_case_algorithms``（父 ``0006_teaching``），与 13 号
``0007_algorithms`` 同日同父，两者并存会产生两个 head。经 2 号与 3 号对齐，本票改号为
``0008_case_algorithms`` 并接在 13 号之后；13 号迁移文件按其原样引入，未做任何修改。

过渡种子：``0007_algorithms`` 只建表不灌数据，而本表补了外键后，写入任何绑定都要求
``algorithms`` 里已有对应行（否则 23503）。本迁移因此把 3 号 ``registry.py`` 中已登记的
``edge/1`` 原样插入一次，用 ``ON CONFLICT DO NOTHING`` 保证幂等——3 号后续提供正式种子时，
同一键的插入不会冲突。**算法登记表的长期写方仍是 3 号**，本迁移只补齐"约束生效所必需的最小
登记行"，不下线、不修改任何登记项。
"""

from __future__ import annotations

import json

from alembic import op
import sqlalchemy as sa

revision = "0008_case_algorithms"
down_revision = "0007_algorithms"
branch_labels = None
depends_on = None


# 取自 backend/mvstudy/domains/experiments/registry.py 的 _REGISTRY[("edge", "1")]，
# 内容逐字段冻结在这里，避免迁移依赖会继续演进的运行时代码。
_SEED_ALGORITHMS = [
    {
        "algorithm_id": "edge",
        "algorithm_version": "1",
        "name": "边缘检测（本地样例）",
        "input_schema": {
            "type": "object",
            "required": ["input_file_id", "params"],
            "properties": {
                "input_file_id": {
                    "type": "string",
                    "description": "获准读取的 PNG 或 JPEG 文件编号",
                },
                "params": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "low": {"type": "integer", "minimum": 0, "maximum": 255, "default": 50},
                        "high": {"type": "integer", "minimum": 0, "maximum": 255, "default": 150},
                    },
                },
            },
        },
        "output_schema": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["file_id", "label"],
                "properties": {
                    "file_id": {"type": "string"},
                    "label": {"type": "string"},
                },
            },
        },
        "timeout_s": 30,
    }
]


def upgrade() -> None:
    bind = op.get_bind()
    for item in _SEED_ALGORITHMS:
        # ON CONFLICT 让 3 号后续的正式种子可以并存：同一 (id, version) 只保留先到的一行。
        bind.execute(
            sa.text(
                """
                INSERT INTO algorithms
                    (algorithm_id, algorithm_version, name,
                     input_schema, output_schema, timeout_s)
                VALUES
                    (:algorithm_id, :algorithm_version, :name,
                     CAST(:input_schema AS jsonb), CAST(:output_schema AS jsonb),
                     :timeout_s)
                ON CONFLICT (algorithm_id, algorithm_version) DO NOTHING
                """
            ),
            {
                "algorithm_id": item["algorithm_id"],
                "algorithm_version": item["algorithm_version"],
                "name": item["name"],
                "input_schema": json.dumps(item["input_schema"], ensure_ascii=False),
                "output_schema": json.dumps(item["output_schema"], ensure_ascii=False),
                "timeout_s": item["timeout_s"],
            },
        )

    op.create_table(
        "case_algorithms",
        sa.Column("case_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("algorithm_id", sa.Text(), nullable=False),
        sa.Column("algorithm_version", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["case_id", "version"],
            ["case_versions.case_id", "case_versions.version"],
            name="fk_case_algorithms_case_version",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["algorithm_id", "algorithm_version"],
            ["algorithms.algorithm_id", "algorithms.algorithm_version"],
            name="fk_case_algorithms_algorithm",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "case_id", "version", "algorithm_id", "algorithm_version"
        ),
    )
    op.create_index(
        "ix_case_algorithms_case_version", "case_algorithms", ["case_id", "version"]
    )


def downgrade() -> None:
    op.drop_index("ix_case_algorithms_case_version", table_name="case_algorithms")
    op.drop_table("case_algorithms")
    # 有意不清空 algorithms：该表归 13 号（3 号）所有，种子行也由 3 号的登记职责维护，
    # 本迁移只是在约束生效前补齐最小行；回滚本票不应动别人的目录数据。
