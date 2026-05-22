"""Unit tests for ReportGenerator.

Tests cover:
- _compute_overall_score: arithmetic mean, rounding, clamping, None handling
- _build_executive_summary: strengths/improvements split, generic padding
- generate: happy path, all-None scores → failed, omitted_dimensions, expires_at
- export_pdf: returns non-empty bytes
- export_json: correct keys and values

Requirements: 6.1, 6.2, 6.3, 6.4, 6.6, 6.7, 6.8, 6.9
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.services.report_generator import ReportGenerator


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_report(**kwargs):
    """Return a minimal mock Report with sensible defaults."""
    defaults = dict(
        id=uuid.uuid4(),
        analysis_id=uuid.uuid4(),
        overall_score=75,
        posture_score=80,
        speech_score=70,
        language_score=65,
        content_score=85,
        executive_summary={
            "strengths": ["A", "B", "C"],
            "improvements": ["X", "Y", "Z"],
        },
        posture_result={"score": 80, "recommendations": [{"text": "Keep shoulders level."}]},
        speech_result=None,
        language_result=None,
        content_result=None,
        transcription="Sample transcription text.",
        omitted_dimensions=["speech", "language"],
        created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        expires_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )
    defaults.update(kwargs)
    report = MagicMock()
    for k, v in defaults.items():
        setattr(report, k, v)
    return report


# ---------------------------------------------------------------------------
# _compute_overall_score
# ---------------------------------------------------------------------------


class TestComputeOverallScore:
    def setup_method(self):
        self.gen = ReportGenerator()

    def test_single_score(self):
        assert self.gen._compute_overall_score({"posture_score": 80}) == 80

    def test_all_four_scores_exact_mean(self):
        results = {
            "posture_score": 60,
            "speech_score": 70,
            "language_score": 80,
            "content_score": 90,
        }
        # mean = 75.0
        assert self.gen._compute_overall_score(results) == 75

    def test_rounding_up(self):
        # mean = 75.5 → rounds to 76
        results = {
            "posture_score": 75,
            "speech_score": 76,
        }
        assert self.gen._compute_overall_score(results) == 76

    def test_none_scores_excluded(self):
        results = {
            "posture_score": None,
            "speech_score": 60,
            "language_score": None,
            "content_score": 80,
        }
        # mean of [60, 80] = 70
        assert self.gen._compute_overall_score(results) == 70

    def test_all_none_returns_zero(self):
        results = {
            "posture_score": None,
            "speech_score": None,
            "language_score": None,
            "content_score": None,
        }
        assert self.gen._compute_overall_score(results) == 0

    def test_empty_dict_returns_zero(self):
        assert self.gen._compute_overall_score({}) == 0

    def test_score_clamped_to_100(self):
        # Artificially pass a value > 100 to verify clamping
        assert self.gen._compute_overall_score({"posture_score": 150}) == 100

    def test_score_clamped_to_0(self):
        assert self.gen._compute_overall_score({"posture_score": -10}) == 0

    def test_audio_mode_no_posture(self):
        """In audio mode posture_score is None; mean uses only 3 dimensions."""
        results = {
            "posture_score": None,
            "speech_score": 70,
            "language_score": 80,
            "content_score": 90,
        }
        # mean of [70, 80, 90] = 80
        assert self.gen._compute_overall_score(results) == 80


# ---------------------------------------------------------------------------
# _build_executive_summary
# ---------------------------------------------------------------------------


class TestBuildExecutiveSummary:
    def setup_method(self):
        self.gen = ReportGenerator()

    def test_returns_three_strengths_and_three_improvements(self):
        results = {
            "posture_score": 80,
            "speech_score": 75,
            "language_score": 50,
            "content_score": 40,
        }
        summary = self.gen._build_executive_summary(results)
        assert len(summary["strengths"]) == 3
        assert len(summary["improvements"]) == 3

    def test_high_scores_become_strengths(self):
        results = {"posture_score": 90, "speech_score": 85, "language_score": 70}
        summary = self.gen._build_executive_summary(results)
        # All three are >= 70, so they should appear in strengths
        assert len([s for s in summary["strengths"] if "/100" in s]) == 3

    def test_low_scores_become_improvements(self):
        results = {"posture_score": 30, "speech_score": 45, "language_score": 60}
        summary = self.gen._build_executive_summary(results)
        # All three are < 70, so they should appear in improvements
        assert len([s for s in summary["improvements"] if "/100" in s]) == 3

    def test_generic_padding_when_no_scores(self):
        summary = self.gen._build_executive_summary({})
        assert len(summary["strengths"]) == 3
        assert len(summary["improvements"]) == 3

    def test_none_scores_ignored(self):
        results = {"posture_score": None, "speech_score": 80}
        summary = self.gen._build_executive_summary(results)
        assert len(summary["strengths"]) == 3
        assert len(summary["improvements"]) == 3

    def test_boundary_score_70_is_strength(self):
        results = {"posture_score": 70}
        summary = self.gen._build_executive_summary(results)
        # 70 >= 70 → strength
        assert any("70/100" in s for s in summary["strengths"])

    def test_boundary_score_69_is_improvement(self):
        results = {"posture_score": 69}
        summary = self.gen._build_executive_summary(results)
        assert any("69/100" in s for s in summary["improvements"])


# ---------------------------------------------------------------------------
# generate
# ---------------------------------------------------------------------------


class TestGenerate:
    def setup_method(self):
        self.gen = ReportGenerator()

    def _make_db(self, analysis=None):
        db = MagicMock()
        db.get.return_value = analysis
        db.refresh.side_effect = lambda obj: None
        return db

    def _make_analysis(self):
        analysis = MagicMock()
        analysis.status = "processing"
        analysis.completed_at = None
        return analysis

    def test_returns_none_when_all_scores_none(self):
        analysis = self._make_analysis()
        db = self._make_db(analysis)
        results = {
            "posture_score": None,
            "speech_score": None,
            "language_score": None,
            "content_score": None,
        }
        result = self.gen.generate(str(uuid.uuid4()), results, db)
        assert result is None

    def test_marks_analysis_failed_when_all_scores_none(self):
        from app.models.analysis import AnalysisStatus

        analysis = self._make_analysis()
        db = self._make_db(analysis)
        results = {"posture_score": None, "speech_score": None}
        self.gen.generate(str(uuid.uuid4()), results, db)
        assert analysis.status == AnalysisStatus.FAILED
        assert analysis.error_message is not None

    def test_returns_report_when_scores_available(self):
        analysis = self._make_analysis()
        db = self._make_db(analysis)
        results = {"posture_score": 80, "speech_score": 70}

        # Patch Report so we don't need a real DB
        with patch("app.services.report_generator.Report") as MockReport:
            mock_report = MagicMock()
            MockReport.return_value = mock_report
            result = self.gen.generate(str(uuid.uuid4()), results, db)

        assert result is mock_report
        db.add.assert_called_once()
        db.commit.assert_called_once()

    def test_omitted_dimensions_populated(self):
        analysis = self._make_analysis()
        db = self._make_db(analysis)
        results = {
            "posture_score": None,
            "speech_score": 70,
            "language_score": None,
            "content_score": 85,
        }

        captured_kwargs = {}

        def capture_report(**kwargs):
            captured_kwargs.update(kwargs)
            return MagicMock()

        with patch("app.services.report_generator.Report", side_effect=capture_report):
            self.gen.generate(str(uuid.uuid4()), results, db)

        assert set(captured_kwargs["omitted_dimensions"]) == {"posture", "language"}

    def test_expires_at_is_365_days_after_created_at(self):
        analysis = self._make_analysis()
        db = self._make_db(analysis)
        results = {"posture_score": 80}

        captured_kwargs = {}

        def capture_report(**kwargs):
            captured_kwargs.update(kwargs)
            return MagicMock()

        with patch("app.services.report_generator.Report", side_effect=capture_report):
            self.gen.generate(str(uuid.uuid4()), results, db)

        delta = captured_kwargs["expires_at"] - captured_kwargs["created_at"]
        assert delta.days == 365

    def test_analysis_status_set_to_completed(self):
        from app.models.analysis import AnalysisStatus

        analysis = self._make_analysis()
        db = self._make_db(analysis)
        results = {"posture_score": 80}

        with patch("app.services.report_generator.Report"):
            self.gen.generate(str(uuid.uuid4()), results, db)

        assert analysis.status == AnalysisStatus.COMPLETED
        assert analysis.completed_at is not None


# ---------------------------------------------------------------------------
# export_pdf
# ---------------------------------------------------------------------------


class TestExportPdf:
    def setup_method(self):
        self.gen = ReportGenerator()

    def test_returns_bytes(self):
        report = _make_report()
        pdf = self.gen.export_pdf(report)
        assert isinstance(pdf, bytes)
        assert len(pdf) > 0

    def test_pdf_starts_with_pdf_magic_bytes(self):
        report = _make_report()
        pdf = self.gen.export_pdf(report)
        assert pdf[:4] == b"%PDF"

    def test_pdf_with_all_none_results(self):
        report = _make_report(
            posture_result=None,
            speech_result=None,
            language_result=None,
            content_result=None,
            omitted_dimensions=["posture", "speech", "language", "content"],
        )
        pdf = self.gen.export_pdf(report)
        assert isinstance(pdf, bytes)
        assert len(pdf) > 0

    def test_pdf_with_recommendations(self):
        report = _make_report(
            posture_result={
                "score": 80,
                "recommendations": [
                    {"aspect": "shoulders", "text": "Keep shoulders level."},
                    {"aspect": "eye_contact", "text": "Maintain eye contact."},
                ],
            }
        )
        pdf = self.gen.export_pdf(report)
        assert isinstance(pdf, bytes)


# ---------------------------------------------------------------------------
# export_json
# ---------------------------------------------------------------------------


class TestExportJson:
    def setup_method(self):
        self.gen = ReportGenerator()

    def test_returns_dict(self):
        report = _make_report()
        result = self.gen.export_json(report)
        assert isinstance(result, dict)

    def test_contains_required_keys(self):
        report = _make_report()
        result = self.gen.export_json(report)
        required_keys = {
            "id",
            "analysis_id",
            "overall_score",
            "posture_score",
            "speech_score",
            "language_score",
            "content_score",
            "executive_summary",
            "posture_result",
            "speech_result",
            "language_result",
            "content_result",
            "transcription",
            "omitted_dimensions",
            "created_at",
            "expires_at",
        }
        assert required_keys.issubset(result.keys())

    def test_id_is_string(self):
        report = _make_report()
        result = self.gen.export_json(report)
        assert isinstance(result["id"], str)
        assert isinstance(result["analysis_id"], str)

    def test_scores_preserved(self):
        report = _make_report(
            overall_score=75,
            posture_score=80,
            speech_score=70,
            language_score=65,
            content_score=85,
        )
        result = self.gen.export_json(report)
        assert result["overall_score"] == 75
        assert result["posture_score"] == 80
        assert result["speech_score"] == 70
        assert result["language_score"] == 65
        assert result["content_score"] == 85

    def test_none_scores_preserved_as_none(self):
        report = _make_report(posture_score=None, speech_score=None)
        result = self.gen.export_json(report)
        assert result["posture_score"] is None
        assert result["speech_score"] is None

    def test_timestamps_are_iso_strings(self):
        report = _make_report()
        result = self.gen.export_json(report)
        assert isinstance(result["created_at"], str)
        assert isinstance(result["expires_at"], str)
        # Verify they are valid ISO format
        datetime.fromisoformat(result["created_at"])
        datetime.fromisoformat(result["expires_at"])
