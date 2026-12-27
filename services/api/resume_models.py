from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Resume(Base):
    __tablename__ = "resumes"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_resumes_id_user_id"),
        Index("ix_resumes_user_created", "user_id", "created_at"),
        {"schema": "app"},
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("app.users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ResumeVersion(Base):
    __tablename__ = "resume_versions"
    __table_args__ = (
        ForeignKeyConstraint(["resume_id", "user_id"], ["app.resumes.id", "app.resumes.user_id"],
                             ondelete="CASCADE"),
        UniqueConstraint("id", "user_id", name="uq_resume_versions_id_user"),
        UniqueConstraint("object_key", name="uq_resume_versions_object_key"),
        UniqueConstraint("user_id", "sha256", name="uq_resume_versions_user_hash"),
        CheckConstraint("octet_length(sha256)=32", name="digest"),
        CheckConstraint("byte_size BETWEEN 1 AND 10485760", name="size"),
        CheckConstraint("media_type IN ('application/pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document')", name="media"),
        CheckConstraint("status IN ('quarantined','scanning','clean','rejected','failed')", name="status"),
        CheckConstraint("attempts BETWEEN 0 AND 3", name="attempts"),
        Index("ix_resume_versions_scan", "status", "created_at"),
        {"schema": "app"},
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))
    resume_id: Mapped[UUID] = mapped_column(Uuid)
    user_id: Mapped[UUID] = mapped_column(Uuid)
    object_key: Mapped[UUID] = mapped_column(Uuid)
    sha256: Mapped[bytes] = mapped_column(LargeBinary)
    byte_size: Mapped[int] = mapped_column(Integer)
    media_type: Mapped[str] = mapped_column(String(150))
    status: Mapped[str] = mapped_column(String(20), server_default="quarantined")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    lease_id: Mapped[UUID | None] = mapped_column(Uuid)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
