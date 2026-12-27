from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class ParseJob(Base):
    __tablename__ = "resume_parse_jobs"
    __table_args__ = (
        ForeignKeyConstraint(["version_id", "user_id"], ["app.resume_versions.id",
                             "app.resume_versions.user_id"], ondelete="CASCADE"),
        UniqueConstraint("version_id", "parser_version", name="uq_parse_jobs_version_parser"),
        UniqueConstraint("id", "user_id", name="uq_parse_jobs_id_user"),
        CheckConstraint("status IN ('pending','running','completed','partial','unsupported','failed','expired')",
                        name="status"),
        CheckConstraint("attempts BETWEEN 0 AND 3", name="attempts"),
        CheckConstraint("parser_version = '1'", name="parser"),
        CheckConstraint("failure_code IS NULL OR failure_code IN ('retry','integrity','timeout','invalid')",
                        name="failure"),
        Index("ix_parse_jobs_claim", "status", "created_at"),
        {"schema": "app"},
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    version_id: Mapped[UUID] = mapped_column(Uuid)
    user_id: Mapped[UUID] = mapped_column(Uuid)
    parser_version: Mapped[str] = mapped_column(String(20), server_default="1")
    status: Mapped[str] = mapped_column(String(20), server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    lease_id: Mapped[UUID | None] = mapped_column(Uuid)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_code: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TextBlock(Base):
    __tablename__ = "resume_text_blocks"
    __table_args__ = (
        ForeignKeyConstraint(["job_id", "user_id"], ["app.resume_parse_jobs.id",
                             "app.resume_parse_jobs.user_id"], ondelete="CASCADE"),
        UniqueConstraint("job_id", "ordinal", name="uq_text_blocks_job_ordinal"),
        CheckConstraint("ordinal BETWEEN 1 AND 2000", name="ordinal"),
        CheckConstraint("char_length(content) BETWEEN 1 AND 12000", name="content"),
        CheckConstraint("kind IN ('text','paragraph','table_cell')", name="kind"),
        CheckConstraint("page IS NULL OR page BETWEEN 1 AND 100", name="page"),
        CheckConstraint("paragraph IS NULL OR paragraph BETWEEN 1 AND 100000", name="paragraph"),
        CheckConstraint("(table_no IS NULL AND row_no IS NULL AND cell_no IS NULL) OR "
                        "(table_no IS NOT NULL AND row_no IS NOT NULL AND cell_no IS NOT NULL AND table_no>0 AND row_no>0 AND cell_no>0)", name="table_ref"),
        {"schema": "app"},
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    job_id: Mapped[UUID] = mapped_column(Uuid)
    user_id: Mapped[UUID] = mapped_column(Uuid)
    ordinal: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    paragraph: Mapped[int | None] = mapped_column(Integer)
    table_no: Mapped[int | None] = mapped_column(Integer)
    row_no: Mapped[int | None] = mapped_column(Integer)
    cell_no: Mapped[int | None] = mapped_column(Integer)
