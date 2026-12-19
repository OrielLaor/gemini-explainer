"""ORM classes of the system's database: users and their uploads."""

import uuid
from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    """Return the current time in UTC."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base class of all the ORM classes."""


class UploadStatus(StrEnum):
    """The stages an upload goes through."""

    PENDING = "pending"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


class User(Base):
    """A person who uploads files for explanation."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)

    # Deleting a user also deletes all their uploads
    uploads: Mapped[list["Upload"]] = relationship(
        back_populates="user", cascade="all, delete"
    )


class Upload(Base):
    """An uploaded file, with the metadata of its processing."""

    __tablename__ = "uploads"

    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String(255))
    upload_time: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    # Empty until the Explainer finishes with the upload
    finish_time: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default=UploadStatus.PENDING)
    # Set only when the status is "failed"
    error_message: Mapped[str | None] = mapped_column(Text)
    # Empty for an anonymous upload
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    # None for an anonymous upload
    user: Mapped["User | None"] = relationship(back_populates="uploads")

    __table_args__ = (
        CheckConstraint(status.in_(list(UploadStatus)), name="valid_status"),
    )
