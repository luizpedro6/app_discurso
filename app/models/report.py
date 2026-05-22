"""
Report model — stores the consolidated analysis results for a single Analysis.

Requirements: 6.1, 6.2, 6.3, 6.4, 6.6, 6.8, 7.1, 7.6, 8.2
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Report(Base):
    """Consolidated analysis report generated after all analyzer workers finish.

    Scores follow the 0–100 integer scale defined in the requirements.
    ``None`` scores indicate that the corresponding dimension was omitted
    (e.g. posture is always ``None`` for audio-only analyses).

    Attributes:
        id: Primary key (UUID v4).
        analysis_id: Foreign key referencing the parent :class:`Analysis`.
        overall_score: Weighted average of available dimension scores,
            rounded to the nearest integer (Requirement 6.2).
        posture_score: Score for the posture dimension (0–100); ``None``
            when the analysis was performed in audio-only mode or when the
            posture analyzer failed (Requirements 2.3, 2.7).
        speech_score: Score for the speech/oratory dimension (0–100); ``None``
            when audio quality was insufficient or no audio track was present
            (Requirements 3.4, 3.6, 3.7).
        language_score: Score for the language/grammar dimension (0–100);
            ``None`` when the detected language is unsupported (Requirement 4.5).
        content_score: Score for the content dimension (0–100) (Requirement 5.4).
        executive_summary: JSON object with keys ``strengths`` (list of str)
            and ``improvements`` (list of str), each containing 3 items
            (Requirement 6.4).
        posture_result: Full ``PostureResult`` JSON payload; ``None`` when
            posture was omitted.
        speech_result: Full ``SpeechResult`` JSON payload; ``None`` when
            speech was omitted.
        language_result: Full ``LanguageResult`` JSON payload; ``None`` when
            language was omitted.
        content_result: Full ``ContentResult`` JSON payload; ``None`` when
            content was omitted.
        transcription: Plain-text transcription of the audio track; ``None``
            when transcription could not be generated.
        omitted_dimensions: List of dimension names that were excluded from
            the report (e.g. ``["posture"]`` for audio-only analyses).
        created_at: UTC timestamp when the report was persisted.
        expires_at: UTC timestamp after which the report may be purged;
            set to ``created_at + 12 months`` (Requirement 7.6).
    """

    __tablename__ = "reports"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("analyses.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,  # one-to-one with Analysis
        index=True,
    )

    # ── Aggregate scores ──────────────────────────────────────────────────────
    overall_score: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    posture_score: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    speech_score: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    language_score: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    content_score: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )

    # ── Structured JSON payloads ──────────────────────────────────────────────
    executive_summary: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
    )
    posture_result: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    speech_result: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    language_result: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )
    content_result: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
        default=None,
    )

    # ── Text fields ───────────────────────────────────────────────────────────
    transcription: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        default=None,
    )
    omitted_dimensions: Mapped[list[str]] = mapped_column(
        ARRAY(Text),
        nullable=False,
        default=list,
    )

    # ── Timestamps ────────────────────────────────────────────────────────────
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    analysis: Mapped["Analysis"] = relationship(  # noqa: F821
        "Analysis",
        back_populates="report",
        lazy="select",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"<Report id={self.id} analysis_id={self.analysis_id} "
            f"overall_score={self.overall_score}>"
        )
