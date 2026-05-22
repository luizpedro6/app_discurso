"""
User model — stores account credentials and deletion state.

Requirements: 7.1, 7.6, 8.2, 8.4, 8.5
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class User(Base):
    """Registered user account.

    Attributes:
        id: Primary key (UUID v4).
        email: Unique e-mail address used for authentication.
        hashed_password: bcrypt hash of the user's password.
        created_at: Timestamp of account creation (UTC, server-side default).
        deletion_requested_at: When the user requested account deletion;
            ``None`` while the account is active.  A Celery task will
            permanently remove all associated data within 30 days of this
            timestamp (Requirement 8.4).
    """

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
    )
    email: Mapped[str] = mapped_column(
        String(320),  # RFC 5321 maximum e-mail length
        unique=True,
        nullable=False,
        index=True,
    )
    hashed_password: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    deletion_requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    # Relationships
    analyses: Mapped[list["Analysis"]] = relationship(  # noqa: F821
        "Analysis",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="select",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<User id={self.id} email={self.email!r}>"
