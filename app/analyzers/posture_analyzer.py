"""Posture Analyzer using MediaPipe Pose and OpenCV.

Analyzes body posture in video files by extracting frames at regular intervals,
detecting pose landmarks, and evaluating multiple postural dimensions.

Uses the MediaPipe Tasks API (mediapipe >= 0.10) with PoseLandmarker.
The pose landmarker model is downloaded automatically on first use and cached
at the path configured by POSE_MODEL_PATH (default: /tmp/pose_landmarker.task).

Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6
"""

from __future__ import annotations

import logging
import os
import urllib.request
from typing import Any

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python.vision import (
    PoseLandmark,
    PoseLandmarker,
    PoseLandmarkerOptions,
    RunningMode,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# MediaPipe landmark indices (from the 33-landmark Pose model)
# ---------------------------------------------------------------------------

LEFT_SHOULDER = PoseLandmark.LEFT_SHOULDER
RIGHT_SHOULDER = PoseLandmark.RIGHT_SHOULDER
LEFT_HIP = PoseLandmark.LEFT_HIP
RIGHT_HIP = PoseLandmark.RIGHT_HIP
LEFT_WRIST = PoseLandmark.LEFT_WRIST
RIGHT_WRIST = PoseLandmark.RIGHT_WRIST
LEFT_ELBOW = PoseLandmark.LEFT_ELBOW
RIGHT_ELBOW = PoseLandmark.RIGHT_ELBOW
NOSE = PoseLandmark.NOSE

# Visibility threshold — landmarks below this are considered unreliable
_VISIBILITY_THRESHOLD = 0.5

# Default model path and download URL
_DEFAULT_MODEL_PATH = os.environ.get(
    "POSE_MODEL_PATH",
    os.path.join(os.path.expanduser("~"), ".cache", "mediapipe", "pose_landmarker_full.task"),
)
_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task"
)

# Generic recommendations used when there are fewer than 3 specific issues
_GENERIC_RECOMMENDATIONS = [
    {
        "aspect": "general_posture",
        "timestamp": None,
        "text": (
            "Mantenha uma postura ereta durante toda a apresentação. "
            "Apoie os pés no chão e distribua o peso igualmente entre os dois lados."
        ),
    },
    {
        "aspect": "eye_contact",
        "timestamp": None,
        "text": (
            "Olhe diretamente para a câmera ao falar. "
            "Isso transmite confiança e cria conexão com o público."
        ),
    },
    {
        "aspect": "shoulder_alignment",
        "timestamp": None,
        "text": (
            "Relaxe os ombros e mantenha-os nivelados. "
            "Ombros tensos ou assimétricos podem indicar nervosismo."
        ),
    },
    {
        "aspect": "hand_movement",
        "timestamp": None,
        "text": (
            "Use gestos naturais e moderados para reforçar seus pontos. "
            "Evite cruzar os braços ou esconder as mãos."
        ),
    },
    {
        "aspect": "spine_alignment",
        "timestamp": None,
        "text": (
            "Evite inclinar o tronco para frente ou para os lados. "
            "Uma coluna alinhada projeta autoridade e facilita a respiração."
        ),
    },
]


def _seconds_to_hhmmss(seconds: float) -> str:
    """Convert a float number of seconds to HH:MM:SS string."""
    total = int(seconds)
    hh = total // 3600
    mm = (total % 3600) // 60
    ss = total % 60
    return f"{hh:02d}:{mm:02d}:{ss:02d}"


def _ensure_model(model_path: str = _DEFAULT_MODEL_PATH) -> str:
    """Ensure the pose landmarker model file exists, downloading if necessary.

    Args:
        model_path: Local path where the model should be stored.

    Returns:
        The resolved model path.

    Raises:
        RuntimeError: If the model cannot be downloaded.
    """
    if os.path.exists(model_path):
        return model_path

    os.makedirs(os.path.dirname(model_path), exist_ok=True)
    logger.info("Downloading pose landmarker model to %s …", model_path)
    try:
        urllib.request.urlretrieve(_MODEL_URL, model_path)
        logger.info("Model downloaded successfully.")
    except Exception as exc:
        raise RuntimeError(
            f"Failed to download pose landmarker model from {_MODEL_URL}: {exc}"
        ) from exc
    return model_path


class PostureAnalyzer:
    """Analyzes presenter posture in video files using MediaPipe PoseLandmarker.

    Uses the MediaPipe Tasks API (mediapipe >= 0.10).  The pose landmarker
    model is loaded lazily on the first call to ``_detect_landmarks``.

    Usage::

        analyzer = PostureAnalyzer()
        result = analyzer.analyze("/path/to/video.mp4")
        # result is a dict compatible with PostureResult schema
    """

    def __init__(self, model_path: str | None = None) -> None:
        self._model_path = model_path or _DEFAULT_MODEL_PATH
        self._landmarker: PoseLandmarker | None = None

    # ------------------------------------------------------------------
    # Lazy model initialisation
    # ------------------------------------------------------------------

    def _get_landmarker(self) -> PoseLandmarker:
        """Return (and lazily initialise) the PoseLandmarker instance."""
        if self._landmarker is None:
            resolved = _ensure_model(self._model_path)
            options = PoseLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=resolved),
                running_mode=RunningMode.IMAGE,
                num_poses=1,
                min_pose_detection_confidence=0.5,
                min_pose_presence_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            self._landmarker = PoseLandmarker.create_from_options(options)
        return self._landmarker

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def analyze(self, video_path: str) -> dict:
        """Orchestrate posture analysis and return a PostureResult-compatible dict.

        Args:
            video_path: Absolute or relative path to the video file.

        Returns:
            dict with keys: score, visible_ratio, is_partial, issues, recommendations.
        """
        frames = self._extract_frames(video_path)
        if not frames:
            logger.warning("No frames extracted from %s", video_path)
            return {
                "score": 0,
                "visible_ratio": 0.0,
                "is_partial": True,
                "issues": [],
                "recommendations": self._generate_feedback([]),
            }

        issues: list[dict] = []
        visible_count = 0
        dimension_scores: list[int] = []

        for timestamp_sec, frame in frames:
            landmarks = self._detect_landmarks(frame)
            if landmarks is None:
                continue

            visible_count += 1
            timestamp_str = _seconds_to_hhmmss(timestamp_sec)

            # Evaluate each dimension
            alignment_score = self._evaluate_alignment(landmarks)
            shoulder_score = self._evaluate_shoulders(landmarks)
            hands_score = self._evaluate_hands(landmarks)
            eye_score = self._evaluate_eye_contact(landmarks)

            dimension_scores.extend([alignment_score, shoulder_score, hands_score, eye_score])

            # Collect issues for low-scoring dimensions
            if alignment_score < 20:
                issues.append(
                    {
                        "timestamp": timestamp_str,
                        "aspect": "spine_alignment",
                        "description": "Inclinação lateral do tronco detectada",
                        "severity": "medium" if alignment_score >= 10 else "high",
                    }
                )

            if shoulder_score < 20:
                issues.append(
                    {
                        "timestamp": timestamp_str,
                        "aspect": "shoulder_alignment",
                        "description": "Ombros assimétricos ou tensos detectados",
                        "severity": "medium" if shoulder_score >= 10 else "high",
                    }
                )

            if eye_score < 15:
                issues.append(
                    {
                        "timestamp": timestamp_str,
                        "aspect": "eye_contact",
                        "description": "Contato visual com a câmera insuficiente",
                        "severity": "low" if eye_score >= 10 else "medium",
                    }
                )

        visible_ratio = visible_count / len(frames) if frames else 0.0
        score = self._compute_score(dimension_scores, visible_ratio)
        recommendations = self._generate_feedback(issues)

        return {
            "score": score,
            "visible_ratio": round(visible_ratio, 4),
            "is_partial": visible_ratio < 0.5,
            "issues": issues,
            "recommendations": recommendations,
        }

    # ------------------------------------------------------------------
    # Frame extraction
    # ------------------------------------------------------------------

    def _extract_frames(
        self, video_path: str, interval_sec: int = 5
    ) -> list[tuple[float, np.ndarray]]:
        """Extract one frame every *interval_sec* seconds from the video.

        Args:
            video_path: Path to the video file.
            interval_sec: Sampling interval in seconds (default 5).

        Returns:
            List of (timestamp_seconds, BGR frame array) tuples.
        """
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            logger.error("Cannot open video file: %s", video_path)
            return []

        fps = cap.get(cv2.CAP_PROP_FPS)
        if fps <= 0:
            fps = 25.0  # fallback

        frame_interval = max(1, int(fps * interval_sec))
        frames: list[tuple[float, np.ndarray]] = []
        frame_index = 0

        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if frame_index % frame_interval == 0:
                timestamp_sec = frame_index / fps
                frames.append((timestamp_sec, frame))
            frame_index += 1

        cap.release()
        logger.debug("Extracted %d frames from %s", len(frames), video_path)
        return frames

    # ------------------------------------------------------------------
    # Landmark detection
    # ------------------------------------------------------------------

    def _detect_landmarks(self, frame: np.ndarray) -> Any | None:
        """Detect pose landmarks in a single BGR frame.

        Args:
            frame: BGR image array (as returned by OpenCV).

        Returns:
            A list of NormalizedLandmark objects (33 landmarks), or None if
            no pose was detected.
        """
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        result = self._get_landmarker().detect(mp_image)
        if not result.pose_landmarks:
            return None
        # Return the first detected pose's landmark list
        return result.pose_landmarks[0]

    # ------------------------------------------------------------------
    # Dimension evaluators (0–25 each)
    # ------------------------------------------------------------------

    def _evaluate_alignment(self, landmarks: list) -> int:
        """Evaluate spine/trunk alignment based on shoulder and hip positions.

        Computes the lateral tilt of the trunk by comparing the midpoint of the
        shoulders with the midpoint of the hips.  A perfectly vertical trunk
        scores 25; larger deviations reduce the score.

        Args:
            landmarks: List of NormalizedLandmark objects (33 items).

        Returns:
            Integer score in [0, 25].
        """
        ls = landmarks[LEFT_SHOULDER]
        rs = landmarks[RIGHT_SHOULDER]
        lh = landmarks[LEFT_HIP]
        rh = landmarks[RIGHT_HIP]

        # Check visibility
        required = [ls, rs, lh, rh]
        if any(
            (lm.visibility is not None and lm.visibility < _VISIBILITY_THRESHOLD)
            for lm in required
        ):
            return 20  # neutral score when landmarks are unreliable

        shoulder_mid_x = (ls.x + rs.x) / 2
        hip_mid_x = (lh.x + rh.x) / 2

        # Lateral offset normalised by shoulder width
        shoulder_width = abs(ls.x - rs.x)
        if shoulder_width < 1e-6:
            return 20

        lateral_offset = abs(shoulder_mid_x - hip_mid_x) / shoulder_width

        # Map offset to score: 0 offset → 25, offset ≥ 0.3 → 0
        score = max(0, 25 - int(lateral_offset / 0.3 * 25))
        return min(25, score)

    def _evaluate_shoulders(self, landmarks: list) -> int:
        """Evaluate shoulder symmetry and elevation.

        Compares the vertical positions of both shoulders.  Level shoulders
        score 25; asymmetry reduces the score.

        Args:
            landmarks: List of NormalizedLandmark objects (33 items).

        Returns:
            Integer score in [0, 25].
        """
        ls = landmarks[LEFT_SHOULDER]
        rs = landmarks[RIGHT_SHOULDER]

        if any(
            (lm.visibility is not None and lm.visibility < _VISIBILITY_THRESHOLD)
            for lm in [ls, rs]
        ):
            return 20

        shoulder_height_diff = abs(ls.y - rs.y)

        # Normalise by shoulder width
        shoulder_width = abs(ls.x - rs.x)
        if shoulder_width < 1e-6:
            return 20

        relative_diff = shoulder_height_diff / shoulder_width

        # Map: 0 diff → 25, diff ≥ 0.3 → 0
        score = max(0, 25 - int(relative_diff / 0.3 * 25))
        return min(25, score)

    def _evaluate_hands(self, landmarks: list) -> int:  # noqa: ARG002
        """Evaluate hand movement quality.

        For MVP, returns a fixed score of 20 because meaningful hand-movement
        analysis requires temporal sequences across multiple frames, which is
        beyond the scope of per-frame evaluation.

        Args:
            landmarks: List of NormalizedLandmark objects (unused in MVP).

        Returns:
            Fixed integer score of 20.
        """
        return 20

    def _evaluate_eye_contact(self, landmarks: list) -> int:
        """Evaluate eye contact with the camera based on nose position.

        Estimates whether the presenter is looking at the camera by checking
        how close the nose landmark is to the horizontal centre of the frame.
        A centred nose suggests the presenter is facing the camera.

        Args:
            landmarks: List of NormalizedLandmark objects (33 items).

        Returns:
            Integer score in [0, 25].
        """
        nose = landmarks[NOSE]

        if nose.visibility is not None and nose.visibility < _VISIBILITY_THRESHOLD:
            return 20

        # Nose x is normalised [0, 1]; centre is 0.5
        nose_x = nose.x
        deviation = abs(nose_x - 0.5)  # 0 = perfect centre, 0.5 = edge

        # Map: 0 deviation → 25, deviation ≥ 0.25 → 0
        score = max(0, 25 - int(deviation / 0.25 * 25))
        return min(25, score)

    # ------------------------------------------------------------------
    # Score computation
    # ------------------------------------------------------------------

    def _compute_score(self, dimension_scores: list[int], visible_ratio: float) -> int:
        """Compute the overall posture score from per-frame dimension scores.

        Args:
            dimension_scores: List of individual dimension scores (each 0–25).
                              May be empty if no landmarks were detected.
            visible_ratio: Fraction of frames where the presenter was visible.

        Returns:
            Integer score in [0, 100].  Returns 0 when no scores are available.
        """
        if not dimension_scores:
            if visible_ratio < 0.5:
                logger.info(
                    "Partial posture analysis: visible_ratio=%.2f, no dimension scores",
                    visible_ratio,
                )
            return 0

        avg = sum(dimension_scores) / len(dimension_scores)

        # Each dimension is 0–25; scale to 0–100
        score = int(round(avg / 25 * 100))
        score = max(0, min(100, score))

        if visible_ratio < 0.5:
            logger.info(
                "Partial posture analysis: visible_ratio=%.2f, score=%d",
                visible_ratio,
                score,
            )

        return score

    # ------------------------------------------------------------------
    # Feedback generation
    # ------------------------------------------------------------------

    def _generate_feedback(self, issues: list[dict]) -> list[dict]:
        """Generate between 3 and 5 improvement recommendations.

        Converts detected issues into actionable recommendations.  If fewer
        than 3 issues were found, generic recommendations are appended to
        reach the minimum of 3.  The list is capped at 5 items.

        Args:
            issues: List of issue dicts with keys: timestamp, aspect,
                    description, severity.

        Returns:
            List of recommendation dicts with keys: aspect, timestamp, text.
            Always contains between 3 and 5 items.
        """
        recommendations: list[dict] = []

        # Deduplicate issues by aspect, keeping the first occurrence
        seen_aspects: set[str] = set()
        for issue in issues:
            aspect = issue["aspect"]
            if aspect in seen_aspects:
                continue
            seen_aspects.add(aspect)
            recommendations.append(
                {
                    "aspect": aspect,
                    "timestamp": issue.get("timestamp"),
                    "text": _ASPECT_FEEDBACK.get(
                        aspect,
                        f"Atenção ao aspecto '{aspect}' identificado em {issue.get('timestamp', 'N/A')}.",
                    ),
                }
            )
            if len(recommendations) >= 5:
                break

        # Pad with generic recommendations if needed
        generic_iter = iter(_GENERIC_RECOMMENDATIONS)
        while len(recommendations) < 3:
            try:
                generic = next(generic_iter)
                if generic["aspect"] not in seen_aspects:
                    recommendations.append(generic)
                    seen_aspects.add(generic["aspect"])
            except StopIteration:
                # Fallback: add a practice recommendation
                recommendations.append(
                    {
                        "aspect": "general_posture",
                        "timestamp": None,
                        "text": "Pratique sua apresentação em frente ao espelho para identificar hábitos posturais.",
                    }
                )
                break

        return recommendations[:5]


# ---------------------------------------------------------------------------
# Aspect-specific feedback texts
# ---------------------------------------------------------------------------

_ASPECT_FEEDBACK: dict[str, str] = {
    "spine_alignment": (
        "Mantenha a coluna ereta e o tronco alinhado verticalmente. "
        "Evite inclinar o corpo para os lados durante a apresentação."
    ),
    "shoulder_alignment": (
        "Mantenha os ombros nivelados e relaxados. "
        "Ombros assimétricos podem transmitir tensão ao público."
    ),
    "eye_contact": (
        "Olhe diretamente para a câmera ao falar. "
        "Isso cria conexão com o público e transmite confiança."
    ),
    "hand_movement": (
        "Use gestos naturais e moderados para reforçar seus pontos. "
        "Evite movimentos excessivos ou cruzar os braços."
    ),
    "general_posture": (
        "Mantenha uma postura ereta e aberta durante toda a apresentação. "
        "Apoie os pés no chão e distribua o peso igualmente."
    ),
}
