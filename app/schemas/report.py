"""Pydantic schemas for Report response.

Requirements: 6.1, 6.2, 6.3
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.results import (
    ContentResult,
    LanguageResult,
    PostureResult,
    SpeechResult,
)


class ExecutiveSummary(BaseModel):
    """Executive summary with top strengths and improvement areas.

    Requirement 6.4: 3 main strengths and 3 main improvement areas.
    """

    strengths: list[str] = Field(
        ...,
        min_length=3,
        max_length=3,
        description="Top 3 strengths identified in the presentation",
    )
    improvements: list[str] = Field(
        ...,
        min_length=3,
        max_length=3,
        description="Top 3 improvement areas identified in the presentation",
    )


class ReportResponse(BaseModel):
    """Full report response returned to the client.

    Consolidates results from all available analyzers.
    Requirements: 6.1, 6.2, 6.3
    """

    id: UUID
    analysis_id: UUID

    # Aggregate scores (0–100); None when dimension was omitted
    overall_score: int = Field(..., ge=0, le=100, description="Weighted average of available dimension scores")
    posture_score: int | None = Field(default=None, ge=0, le=100, description="Posture score; None for audio-only analyses")
    speech_score: int | None = Field(default=None, ge=0, le=100, description="Speech score; None when audio quality was insufficient")
    language_score: int | None = Field(default=None, ge=0, le=100, description="Language score; None when language is unsupported")
    content_score: int | None = Field(default=None, ge=0, le=100, description="Content score")

    # Executive summary
    executive_summary: ExecutiveSummary

    # Detailed dimension results; None when dimension was omitted
    posture_result: PostureResult | None = Field(default=None)
    speech_result: SpeechResult | None = Field(default=None)
    language_result: LanguageResult | None = Field(default=None)
    content_result: ContentResult | None = Field(default=None)

    # Transcription text
    transcription: str | None = Field(default=None, description="Full audio transcription text")

    # Dimensions excluded from this report
    omitted_dimensions: list[str] = Field(
        default_factory=list,
        description="Names of dimensions excluded from the report (e.g. ['posture'] for audio-only)",
    )

    # Timestamps
    created_at: datetime
    expires_at: datetime = Field(description="Report expiry timestamp (created_at + 12 months)")

    model_config = {"from_attributes": True}


class ReportSummary(BaseModel):
    """Compact report representation used in analysis responses."""

    id: UUID
    analysis_id: UUID
    overall_score: int = Field(..., ge=0, le=100)
    posture_score: int | None = None
    speech_score: int | None = None
    language_score: int | None = None
    content_score: int | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
