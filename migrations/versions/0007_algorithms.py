"""experiments domain：algorithms（13 号票）

Revision ID: 0007_algorithms
Revises: 0006_teaching
Create Date: 2026-12-07

字段依据 docs/database.md:44：algorithm_id + algorithm_version 联合主键，
input_schema / output_schema 为 JSONB，timeout_s 为运行上限秒。
写方为 3 号（本票），读方为 2、3、6。

case_algorithms 与 runs / run_outputs 由 20 号票的 0008_experiments_runs
建出，并通过外键引用本表。建表职责不重复。
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0007_algorithms"
down_revision = "0006_teaching"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "algorithms",
        sa.Column("algorithm_id", sa.Text(), nullable=False),
        sa.Column("algorithm_version", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("input_schema", postgresql.JSONB(), nullable=False),
        sa.Column("output_schema", postgresql.JSONB(), nullable=False),
        sa.Column("timeout_s", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("algorithm_id", "algorithm_version"),
    )


def downgrade() -> None:
    op.drop_table("algorithms")
