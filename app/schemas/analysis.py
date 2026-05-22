"""Pydantic schemas for Analysis request/response."""

from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field


class MediaType(str, Enum):
    """Supported media types for analysis."""

    VIDEO = "video"
    AUDIO = "audio"


class AnalysisStatus(str, Enum):
    """Possible statuses for an analysis job."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class AnalysisCreate(BaseModel):
    """Schema for creating a new analysis (upload request metadata)."""

    media_type: MediaType = Field(
        ...,
        description="Type of media being uploaded: 'video' or 'audio'",
    )
    topic: str | None = Field(
        default=None,
        max_length=500,
        description="Optional topic or objective of the presentation",
    )


class AnalysisResponse(BaseModel):
    """Schema for a single analysis response (status or completed report link)."""

    id: UUID
    user_id: UUID
    media_type: MediaType
    original_filename: str
    topic: str | None
    duration_seconds: float | None
    status: AnalysisStatus
    created_at: datetime
    completed_at: datetime | None
    error_message: str | None

    model_config = {"from_attributes": True}


class AnalysisListItem(BaseModel):
    """Compact analysis representation used in history listing."""

    id: UUID
    media_type: MediaType
    original_filename: str
    overall_score: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Overall score (0–100), available when status is 'completed'",
    )
    status: AnalysisStatus
    created_at: datetime

    model_config = {"from_attributes": True}
