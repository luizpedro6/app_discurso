"""Pydantic schemas for analyzer result types.

These schemas mirror the JSON schemas defined in the design document for
PostureResult, SpeechResult, LanguageResult, and ContentResult.

Requirements: 6.1, 6.2, 6.3
"""

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Shared building blocks
# ---------------------------------------------------------------------------


class Recommendation(BaseModel):
    """A single improvement recommendation produced by any analyzer."""

    aspect: str = Field(..., description="The aspect being addressed (e.g. 'shoulder_alignment')")
    timestamp: str | None = Field(
        default=None,
        pattern=r"^\d{2}:\d{2}:\d{2}$",
        description="Reference timestamp in HH:MM:SS format, if applicable",
    )
    text: str = Field(..., description="Human-readable recommendation text")


# ---------------------------------------------------------------------------
# PostureResult
# ---------------------------------------------------------------------------


class PostureIssue(BaseModel):
    """A single postural issue detected in a video segment."""

    timestamp: str = Field(
        ...,
        pattern=r"^\d{2}:\d{2}:\d{2}$",
        description="Timestamp of the issue in HH:MM:SS format",
    )
    aspect: str = Field(
        ...,
        description="Postural aspect affected (e.g. 'shoulder_alignment', 'eye_contact')",
    )
    description: str = Field(..., description="Human-readable description of the issue")
    severity: str = Field(
        ...,
        pattern=r"^(low|medium|high)$",
        description="Severity level: 'low', 'medium', or 'high'",
    )


class PostureResult(BaseModel):
    """Result produced by the PostureAnalyzer.

    Corresponds to the PostureResult JSON schema in the design document.
    score and visible_ratio are nullable to support partial/omitted analyses.
    """

    score: int | None = Field(default=None, ge=0, le=100, description="Posture score (0–100); None when analysis was omitted")
    visible_ratio: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Fraction of frames where the presenter was visible; None when not computed",
    )
    is_partial: bool = Field(
        ...,
        description="True when visible_ratio < 0.5 (analysis based on partial data)",
    )
    issues: list[PostureIssue] = Field(
        default_factory=list,
        description="List of postural issues detected",
    )
    recommendations: list[Recommendation] = Field(
        default_factory=list,
        description="Between 3 and 5 improvement recommendations",
    )


# ---------------------------------------------------------------------------
# SpeechResult
# ---------------------------------------------------------------------------


class LongPause(BaseModel):
    """A pause longer than the configured threshold detected in the audio."""

    timestamp: str = Field(
        ...,
        pattern=r"^\d{2}:\d{2}:\d{2}$",
        description="Timestamp where the pause starts, in HH:MM:SS format",
    )
    duration_sec: float = Field(..., gt=0, description="Duration of the pause in seconds")


class SubdimensionScores(BaseModel):
    """Breakdown of the speech score into its four sub-dimensions (25 pts each)."""

    rhythm: int = Field(..., ge=0, le=25, description="Rhythm sub-score (0–25)")
    intonation: int = Field(..., ge=0, le=25, description="Intonation sub-score (0–25)")
    pauses: int = Field(..., ge=0, le=25, description="Pauses sub-score (0–25)")
    volume: int = Field(..., ge=0, le=25, description="Volume sub-score (0–25)")


class SpeechResult(BaseModel):
    """Result produced by the SpeechAnalyzer.

    Corresponds to the SpeechResult JSON schema in the design document.
    score, speech_rate_wpm and speech_rate_classification are nullable to
    support cases where audio quality was insufficient.
    """

    score: int | None = Field(default=None, ge=0, le=100, description="Speech score (0–100); None when audio quality was insufficient")
    speech_rate_wpm: float | None = Field(default=None, ge=0, description="Average speech rate in words per minute")
    speech_rate_classification: str | None = Field(
        default=None,
        pattern=r"^(slow|adequate|fast)$",
        description="Classification: 'slow' (<100 wpm), 'adequate' (100–160 wpm), 'fast' (>160 wpm)",
    )
    long_pauses: list[LongPause] = Field(
        default_factory=list,
        description="Pauses longer than 3 seconds detected in the audio",
    )
    subdimension_scores: SubdimensionScores | None = Field(
        default=None,
        description="Breakdown of the score into rhythm, intonation, pauses, and volume",
    )
    recommendations: list[Recommendation] = Field(
        default_factory=list,
        description="Between 3 and 5 improvement recommendations",
    )


# ---------------------------------------------------------------------------
# LanguageResult
# ---------------------------------------------------------------------------


class GrammarError(BaseModel):
    """A single grammar error detected in the transcription."""

    text: str = Field(..., description="The erroneous text excerpt")
    error_type: str = Field(
        ...,
        description="Type of error (e.g. 'concordancia_verbal', 'concordancia_nominal', 'regencia')",
    )
    suggestion: str = Field(..., description="Suggested correction")


class FillerWordOccurrence(BaseModel):
    """Occurrences of a filler word or phrase in the transcription."""

    word: str = Field(..., description="The filler word or phrase (e.g. 'né', 'tipo')")
    count: int = Field(..., ge=0, description="Total number of occurrences")
    timestamps: list[str] = Field(
        default_factory=list,
        description="Timestamps (HH:MM:SS) of each occurrence",
    )


class LanguageResult(BaseModel):
    """Result produced by the LanguageAnalyzer.

    Corresponds to the LanguageResult JSON schema in the design document.
    score and transcription_word_count are nullable to support cases where
    the detected language is unsupported or transcription was insufficient.
    """

    score: int | None = Field(default=None, ge=0, le=100, description="Language score (0–100); None when language is unsupported")
    transcription_word_count: int | None = Field(
        default=None,
        ge=0,
        description="Total word count of the transcription; None when transcription failed",
    )
    grammar_errors: list[GrammarError] = Field(
        default_factory=list,
        description="Grammar errors detected in the transcription",
    )
    filler_words: list[FillerWordOccurrence] = Field(
        default_factory=list,
        description="Filler words and their occurrence counts",
    )
    recommendations: list[Recommendation] = Field(
        default_factory=list,
        description="Between 3 and 5 improvement recommendations",
    )


# ---------------------------------------------------------------------------
# ContentResult
# ---------------------------------------------------------------------------


class WeakTransition(BaseModel):
    """A weak or abrupt transition between topics detected in the presentation."""

    timestamp: str = Field(
        ...,
        pattern=r"^\d{2}:\d{2}:\d{2}$",
        description="Timestamp of the weak transition in HH:MM:SS format",
    )
    description: str = Field(..., description="Description of the transition issue")


class ContentResult(BaseModel):
    """Result produced by the ContentAnalyzer.

    Corresponds to the ContentResult JSON schema in the design document.
    score and structural fields are nullable to support cases where
    transcription was insufficient for structural analysis.
    """

    score: int | None = Field(default=None, ge=0, le=100, description="Content score (0–100)")
    has_introduction: bool | None = Field(default=None, description="Whether an introduction was identified")
    has_development: bool | None = Field(default=None, description="Whether a development section was identified")
    has_conclusion: bool | None = Field(default=None, description="Whether a conclusion was identified")
    thematic_segments: int | None = Field(
        default=None,
        ge=0,
        description="Number of distinct thematic segments identified",
    )
    coherence_score: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Thematic coherence sub-score (0–100)",
    )
    clarity_score: int | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Clarity of ideas sub-score (0–100)",
    )
    recommendations: list[Recommendation] = Field(
        default_factory=list,
        description="Between 3 and 5 improvement recommendations",
    )
