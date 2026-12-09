"""算法登记表的元数据；运行时 A1 仍使用 registry 的登记定义。"""

from sqlalchemy import Integer, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mvstudy.db import Base


class Algorithm(Base):
    __tablename__ = "algorithms"

    algorithm_id: Mapped[str] = mapped_column(Text, primary_key=True)
    algorithm_version: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    input_schema: Mapped[dict] = mapped_column(JSONB, nullable=False)
    output_schema: Mapped[dict] = mapped_column(JSONB, nullable=False)
    timeout_s: Mapped[int] = mapped_column(Integer, nullable=False)
