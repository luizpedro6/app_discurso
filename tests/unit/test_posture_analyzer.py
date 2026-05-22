"""Unit tests for PostureAnalyzer.

Tests cover: score computation, feedback generation, frame extraction edge cases,
and dimension evaluators.

Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from app.analyzers.posture_analyzer import PostureAnalyzer, _seconds_to_hhmmss
from mediapipe.tasks.python.vision import PoseLandmark


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_landmark(x: float, y: float, z: float = 0.0, visibility: float = 1.0):
    """Create a mock NormalizedLandmark."""
    lm = MagicMock()
    lm.x = x
    lm.y = y
    lm.z = z
    lm.visibility = visibility
    return lm


def _make_landmarks_list(
    left_shoulder=(0.3, 0.3, 0.0, 1.0),
    right_shoulder=(0.7, 0.3, 0.0, 1.0),
    left_hip=(0.3, 0.6, 0.0, 1.0),
    right_hip=(0.7, 0.6, 0.0, 1.0),
    left_wrist=(0.2, 0.7, 0.0, 1.0),
    right_wrist=(0.8, 0.7, 0.0, 1.0),
    left_elbow=(0.25, 0.55, 0.0, 1.0),
    right_elbow=(0.75, 0.55, 0.0, 1.0),
    nose=(0.5, 0.15, 0.0, 1.0),
) -> list:
    """Build a list of 33 mock NormalizedLandmark objects.

    Each tuple is (x, y, z, visibility).
    """
    # Build 33 default landmarks (centred, invisible)
    landmarks = [_make_landmark(0.5, 0.5, 0.0, 0.0) for _ in range(33)]

    def _set(idx_enum, coords):
        idx = int(idx_enum)
        landmarks[idx] = _make_landmark(*coords)

    _set(PoseLandmark.LEFT_SHOULDER, left_shoulder)
    _set(PoseLandmark.RIGHT_SHOULDER, right_shoulder)
    _set(PoseLandmark.LEFT_HIP, left_hip)
    _set(PoseLandmark.RIGHT_HIP, right_hip)
    _set(PoseLandmark.LEFT_WRIST, left_wrist)
    _set(PoseLandmark.RIGHT_WRIST, right_wrist)
    _set(PoseLandmark.LEFT_ELBOW, left_elbow)
    _set(PoseLandmark.RIGHT_ELBOW, right_elbow)
    _set(PoseLandmark.NOSE, nose)

    return landmarks


# ---------------------------------------------------------------------------
# _seconds_to_hhmmss
# ---------------------------------------------------------------------------


class TestSecondsToHhmmss:
    def test_zero(self):
        assert _seconds_to_hhmmss(0) == "00:00:00"

    def test_under_one_minute(self):
        assert _seconds_to_hhmmss(45) == "00:00:45"

    def test_one_minute(self):
        assert _seconds_to_hhmmss(60) == "00:01:00"

    def test_one_hour(self):
        assert _seconds_to_hhmmss(3600) == "01:00:00"

    def test_complex(self):
        assert _seconds_to_hhmmss(3723) == "01:02:03"

    def test_float_truncated(self):
        # Float seconds should be truncated, not rounded
        assert _seconds_to_hhmmss(59.9) == "00:00:59"


# ---------------------------------------------------------------------------
# _compute_score
# ---------------------------------------------------------------------------


class TestComputeScore:
    def setup_method(self):
        self.analyzer = PostureAnalyzer()

    def test_empty_scores_returns_zero(self):
        assert self.analyzer._compute_score([], 0.0) == 0

    def test_empty_scores_partial_visible_returns_zero(self):
        assert self.analyzer._compute_score([], 0.3) == 0

    def test_perfect_scores_returns_100(self):
        # All 25s → average 25 → scaled to 100
        scores = [25, 25, 25, 25]
        result = self.analyzer._compute_score(scores, 1.0)
        assert result == 100

    def test_zero_scores_returns_zero(self):
        scores = [0, 0, 0, 0]
        result = self.analyzer._compute_score(scores, 1.0)
        assert result == 0

    def test_mixed_scores_in_bounds(self):
        scores = [20, 15, 20, 20]
        result = self.analyzer._compute_score(scores, 1.0)
        assert 0 <= result <= 100
        assert isinstance(result, int)

    def test_score_is_integer(self):
        scores = [13, 17, 20, 22]
        result = self.analyzer._compute_score(scores, 0.8)
        assert isinstance(result, int)

    def test_partial_visible_still_computes_score(self):
        # visible_ratio < 0.5 should still return a score (just logs a warning)
        scores = [20, 20, 20, 20]
        result = self.analyzer._compute_score(scores, 0.3)
        assert 0 <= result <= 100

    def test_single_score(self):
        result = self.analyzer._compute_score([25], 1.0)
        assert result == 100

    def test_score_bounds_always_respected(self):
        # Even with extreme inputs, score must stay in [0, 100]
        for scores in [[0], [25], [12], [0, 25, 0, 25]]:
            result = self.analyzer._compute_score(scores, 1.0)
            assert 0 <= result <= 100


# ---------------------------------------------------------------------------
# _generate_feedback
# ---------------------------------------------------------------------------


class TestGenerateFeedback:
    def setup_method(self):
        self.analyzer = PostureAnalyzer()

    def test_empty_issues_returns_at_least_3(self):
        result = self.analyzer._generate_feedback([])
        assert len(result) >= 3

    def test_empty_issues_returns_at_most_5(self):
        result = self.analyzer._generate_feedback([])
        assert len(result) <= 5

    def test_one_issue_padded_to_3(self):
        issues = [
            {
                "timestamp": "00:01:00",
                "aspect": "spine_alignment",
                "description": "Inclinação detectada",
                "severity": "medium",
            }
        ]
        result = self.analyzer._generate_feedback(issues)
        assert len(result) >= 3

    def test_three_issues_returns_3_to_5(self):
        issues = [
            {"timestamp": "00:01:00", "aspect": "spine_alignment", "description": "x", "severity": "low"},
            {"timestamp": "00:02:00", "aspect": "shoulder_alignment", "description": "x", "severity": "medium"},
            {"timestamp": "00:03:00", "aspect": "eye_contact", "description": "x", "severity": "high"},
        ]
        result = self.analyzer._generate_feedback(issues)
        assert 3 <= len(result) <= 5

    def test_many_issues_capped_at_5(self):
        issues = [
            {"timestamp": f"00:0{i}:00", "aspect": f"aspect_{i}", "description": "x", "severity": "low"}
            for i in range(10)
        ]
        result = self.analyzer._generate_feedback(issues)
        assert len(result) <= 5

    def test_each_recommendation_has_required_keys(self):
        result = self.analyzer._generate_feedback([])
        for rec in result:
            assert "aspect" in rec
            assert "timestamp" in rec
            assert "text" in rec

    def test_duplicate_aspects_deduplicated(self):
        issues = [
            {"timestamp": "00:01:00", "aspect": "spine_alignment", "description": "x", "severity": "low"},
            {"timestamp": "00:02:00", "aspect": "spine_alignment", "description": "y", "severity": "medium"},
        ]
        result = self.analyzer._generate_feedback(issues)
        aspects = [r["aspect"] for r in result]
        assert aspects.count("spine_alignment") == 1


# ---------------------------------------------------------------------------
# _evaluate_alignment
# ---------------------------------------------------------------------------


class TestEvaluateAlignment:
    def setup_method(self):
        self.analyzer = PostureAnalyzer()

    def test_perfect_alignment_scores_25(self):
        # Shoulders and hips perfectly centred (same midpoint x)
        lm = _make_landmarks_list(
            left_shoulder=(0.3, 0.3, 0.0, 1.0),
            right_shoulder=(0.7, 0.3, 0.0, 1.0),
            left_hip=(0.3, 0.6, 0.0, 1.0),
            right_hip=(0.7, 0.6, 0.0, 1.0),
        )
        score = self.analyzer._evaluate_alignment(lm)
        assert score == 25

    def test_score_in_bounds(self):
        lm = _make_landmarks_list()
        score = self.analyzer._evaluate_alignment(lm)
        assert 0 <= score <= 25

    def test_low_visibility_returns_neutral(self):
        lm = _make_landmarks_list(
            left_shoulder=(0.3, 0.3, 0.0, 0.1),  # low visibility
        )
        score = self.analyzer._evaluate_alignment(lm)
        assert score == 20  # neutral fallback


# ---------------------------------------------------------------------------
# _evaluate_shoulders
# ---------------------------------------------------------------------------


class TestEvaluateShoulders:
    def setup_method(self):
        self.analyzer = PostureAnalyzer()

    def test_level_shoulders_score_25(self):
        lm = _make_landmarks_list(
            left_shoulder=(0.3, 0.3, 0.0, 1.0),
            right_shoulder=(0.7, 0.3, 0.0, 1.0),  # same y
        )
        score = self.analyzer._evaluate_shoulders(lm)
        assert score == 25

    def test_score_in_bounds(self):
        lm = _make_landmarks_list()
        score = self.analyzer._evaluate_shoulders(lm)
        assert 0 <= score <= 25

    def test_low_visibility_returns_neutral(self):
        lm = _make_landmarks_list(
            left_shoulder=(0.3, 0.3, 0.0, 0.1),
        )
        score = self.analyzer._evaluate_shoulders(lm)
        assert score == 20


# ---------------------------------------------------------------------------
# _evaluate_hands
# ---------------------------------------------------------------------------


class TestEvaluateHands:
    def setup_method(self):
        self.analyzer = PostureAnalyzer()

    def test_returns_fixed_20(self):
        lm = _make_landmarks_list()
        assert self.analyzer._evaluate_hands(lm) == 20

    def test_returns_int(self):
        lm = _make_landmarks_list()
        assert isinstance(self.analyzer._evaluate_hands(lm), int)


# ---------------------------------------------------------------------------
# _evaluate_eye_contact
# ---------------------------------------------------------------------------


class TestEvaluateEyeContact:
    def setup_method(self):
        self.analyzer = PostureAnalyzer()

    def test_centred_nose_scores_25(self):
        lm = _make_landmarks_list(nose=(0.5, 0.15, 0.0, 1.0))
        score = self.analyzer._evaluate_eye_contact(lm)
        assert score == 25

    def test_score_in_bounds(self):
        lm = _make_landmarks_list()
        score = self.analyzer._evaluate_eye_contact(lm)
        assert 0 <= score <= 25

    def test_low_visibility_returns_neutral(self):
        lm = _make_landmarks_list(nose=(0.5, 0.15, 0.0, 0.1))
        score = self.analyzer._evaluate_eye_contact(lm)
        assert score == 20

    def test_edge_nose_scores_low(self):
        # Nose at x=0.0 → deviation=0.5 → score=0
        lm = _make_landmarks_list(nose=(0.0, 0.15, 0.0, 1.0))
        score = self.analyzer._evaluate_eye_contact(lm)
        assert score == 0


# ---------------------------------------------------------------------------
# analyze — integration with mocked OpenCV and MediaPipe
# ---------------------------------------------------------------------------


class TestAnalyze:
    def setup_method(self):
        self.analyzer = PostureAnalyzer()

    def test_analyze_no_frames_returns_zero_score(self):
        with patch.object(self.analyzer, "_extract_frames", return_value=[]):
            result = self.analyzer.analyze("/fake/video.mp4")
        assert result["score"] == 0
        assert result["visible_ratio"] == 0.0
        assert result["is_partial"] is True
        assert 3 <= len(result["recommendations"]) <= 5

    def test_analyze_no_landmarks_detected(self):
        fake_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        frames = [(0.0, fake_frame), (5.0, fake_frame)]
        with patch.object(self.analyzer, "_extract_frames", return_value=frames):
            with patch.object(self.analyzer, "_detect_landmarks", return_value=None):
                result = self.analyzer.analyze("/fake/video.mp4")
        assert result["score"] == 0
        assert result["visible_ratio"] == 0.0
        assert result["is_partial"] is True

    def test_analyze_with_landmarks_returns_valid_result(self):
        fake_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        frames = [(0.0, fake_frame), (5.0, fake_frame)]
        lm = _make_landmarks_list()

        with patch.object(self.analyzer, "_extract_frames", return_value=frames):
            with patch.object(self.analyzer, "_detect_landmarks", return_value=lm):
                result = self.analyzer.analyze("/fake/video.mp4")

        assert 0 <= result["score"] <= 100
        assert isinstance(result["score"], int)
        assert 0.0 <= result["visible_ratio"] <= 1.0
        assert isinstance(result["is_partial"], bool)
        assert isinstance(result["issues"], list)
        assert 3 <= len(result["recommendations"]) <= 5

    def test_analyze_result_has_all_required_keys(self):
        with patch.object(self.analyzer, "_extract_frames", return_value=[]):
            result = self.analyzer.analyze("/fake/video.mp4")
        assert set(result.keys()) == {"score", "visible_ratio", "is_partial", "issues", "recommendations"}

    def test_analyze_partial_when_low_visibility(self):
        fake_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        # 1 visible out of 4 frames → visible_ratio = 0.25 < 0.5 → is_partial
        frames = [(float(i * 5), fake_frame) for i in range(4)]
        call_count = 0

        def mock_detect(frame):
            nonlocal call_count
            call_count += 1
            return _make_landmarks_list() if call_count == 1 else None

        with patch.object(self.analyzer, "_extract_frames", return_value=frames):
            with patch.object(self.analyzer, "_detect_landmarks", side_effect=mock_detect):
                result = self.analyzer.analyze("/fake/video.mp4")

        assert result["is_partial"] is True

    def test_analyze_full_visibility_not_partial(self):
        fake_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        frames = [(float(i * 5), fake_frame) for i in range(4)]
        lm = _make_landmarks_list()

        with patch.object(self.analyzer, "_extract_frames", return_value=frames):
            with patch.object(self.analyzer, "_detect_landmarks", return_value=lm):
                result = self.analyzer.analyze("/fake/video.mp4")

        assert result["is_partial"] is False
        assert result["visible_ratio"] == 1.0
