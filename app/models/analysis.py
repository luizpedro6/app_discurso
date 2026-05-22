"""
Analysis model — tracks a single media upload and its processing pipeline.

Requirements: 7.1, 7.6, 8.2
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Float, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class MediaType(str, enum.Enum):
    """Type of media file submitted for analysis."""

    VIDEO = "video"
    AUDIO = "audio"


class AnalysisStatus(str, enum.Enum):
    """Processing pipeline state for an analysis job."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class Analysis(Base):
    """Represents a single media upload and its analysis lifecycle.

    Attributes:
        id: Primary key (UUID v4).
        user_id: Foreign key referencing the owning :class:`User`.
        media_type: Whether the uploaded file is a video or audio-only file.
        original_filename: The filename as provided by the client at upload
            time (used for display in the history list).
        storage_key: Object-storage key (S3-compatible) where the raw media
            file is stored.
        topic: Optional presentation topic/objective supplied by the user
            before upload; used by the Content Analyzer to contextualise the
            coherence evaluation (Requirement 5.6).
        duration_seconds: Duration of the media file in seconds, probed by
            ``ffprobe`` during upload validation.
        status: Current state of the processing pipeline.
        created_at: UTC timestamp when the analysis record was created.
        completed_at: UTC timestamp when the pipeline finished (successfully
            or with failure); ``None`` while still processing.
        error_message: Human-readable description of the failure when
            ``status == "failed"``; ``None`` otherwise.
    """

    __tablename__ = "analyses"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    media_type: Mapped[MediaType] = mapped_column(
        Enum(MediaType, name="media_type_enum", create_type=True),
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(
        String(512),
        nullable=False,
    )
    storage_key: Mapped[str] = mapped_column(
        String(1024),
        nullable=False,
    )
    topic: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        default=None,
    )
    duration_seconds: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )
    status: Mapped[AnalysisStatus] = mapped_column(
        Enum(AnalysisStatus, name="analysis_status_enum", create_type=True),
        nullable=False,
        default=AnalysisStatus.PENDING,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        default=None,
    )

    # Relationships
    user: Mapped["User"] = relationship(  # noqa: F821
        "User",
        back_populates="analyses",
        lazy="select",
    )
    report: Mapped["Report | None"] = relationship(  # noqa: F821
        "Report",
        back_populates="analysis",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="select",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<Analysis id={self.id} user_id={self.user_id} "
            f"status={self.status.value!r}>"
        )
