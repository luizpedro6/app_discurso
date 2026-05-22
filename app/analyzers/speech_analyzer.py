"""Speech Analyzer — analyzes acoustic characteristics of audio/video presentations.

Evaluates rhythm, intonation, pauses, and volume using librosa.
Supports both audio files and video files (audio is extracted via ffmpeg).

Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7
"""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile
from typing import Any

import librosa
import numpy as np

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".webm"}
AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".aac"}

# Speech rate thresholds (words per minute)
WPM_SLOW_THRESHOLD = 100
WPM_FAST_THRESHOLD = 160

# Audio quality threshold (SNR in dB)
SNR_MIN_DB = 10.0

# Pause detection threshold (seconds)
DEFAULT_PAUSE_THRESHOLD_SEC = 3.0

# Scoring constants
MAX_SUBDIMENSION_SCORE = 25  # each of 4 subdimensions contributes up to 25 pts

# Volume scoring: target RMS range (linear amplitude, roughly -20 to -6 dBFS)
VOLUME_RMS_LOW = 0.01   # below this → too quiet
VOLUME_RMS_HIGH = 0.35  # above this → too loud
VOLUME_RMS_IDEAL_LOW = 0.04
VOLUME_RMS_IDEAL_HIGH = 0.20

# Intonation scoring: pitch std-dev thresholds (Hz)
PITCH_STD_GOOD = 40.0   # std-dev above this → good variation
PITCH_STD_GREAT = 80.0  # std-dev above this → excellent variation


# ---------------------------------------------------------------------------
# SpeechAnalyzer
# ---------------------------------------------------------------------------


class SpeechAnalyzer:
    """Analyzes speech characteristics from audio or video files.

    Methods follow the interface defined in the design document.
    """

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _extract_audio(self, media_path: str) -> str:
        """Extract audio from a video file or return the path unchanged for audio.

        For video files (mp4/mov/avi/webm), uses ffmpeg to extract audio as a
        temporary WAV file.  For audio files, returns *media_path* as-is.

        Args:
            media_path: Absolute or relative path to the media file.

        Returns:
            Path to a WAV audio file (may be a temporary file for video inputs).

        Raises:
            FileNotFoundError: If *media_path* does not exist.
            RuntimeError: If ffmpeg fails to extract audio.
            ValueError: If the file has no audio track (ffmpeg exits with error).
        """
        if not os.path.exists(media_path):
            raise FileNotFoundError(f"Media file not found: {media_path}")

        ext = os.path.splitext(media_path)[1].lower()

        if ext in AUDIO_EXTENSIONS:
            return media_path

        if ext in VIDEO_EXTENSIONS:
            tmp_fd, tmp_path = tempfile.mkstemp(suffix=".wav")
            os.close(tmp_fd)
            try:
                result = subprocess.run(
                    [
                        "ffmpeg",
                        "-y",           # overwrite output
                        "-i", media_path,
                        "-vn",          # no video
                        "-acodec", "pcm_s16le",
                        "-ar", "22050",
                        "-ac", "1",     # mono
                        tmp_path,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
                if result.returncode != 0:
                    os.unlink(tmp_path)
                    stderr = result.stderr
                    if "no audio" in stderr.lower() or "does not contain any stream" in stderr.lower():
                        raise ValueError(f"No audio track found in video: {media_path}")
                    raise RuntimeError(
                        f"ffmpeg failed to extract audio from {media_path}.\n"
                        f"stderr: {stderr}"
                    )
                return tmp_path
            except Exception:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
                raise

        # Unknown extension — attempt to treat as audio
        logger.warning("Unknown file extension '%s'; treating as audio.", ext)
        return media_path

    def _check_audio_quality(self, audio: np.ndarray, sr: int) -> float:
        """Estimate Signal-to-Noise Ratio (SNR) in dB using librosa.

        Uses a simple energy-based SNR estimate:
        - Signal power: RMS of the full signal.
        - Noise power: RMS of the quietest 10% of frames (estimated noise floor).

        Args:
            audio: Audio time-series as a 1-D numpy array.
            sr: Sample rate in Hz.

        Returns:
            Estimated SNR in dB.  Returns 0.0 for silent or near-silent audio.
        """
        if audio is None or len(audio) == 0:
            return 0.0

        # Compute short-time RMS energy
        frame_length = int(sr * 0.025)  # 25 ms frames
        hop_length = int(sr * 0.010)    # 10 ms hop

        rms = librosa.feature.rms(
            y=audio,
            frame_length=max(frame_length, 1),
            hop_length=max(hop_length, 1),
        )[0]

        if len(rms) == 0 or np.max(rms) == 0:
            return 0.0

        # Signal power: mean of top 50% of frames (speech-dominant)
        sorted_rms = np.sort(rms)
        half = max(len(sorted_rms) // 2, 1)
        signal_rms = np.mean(sorted_rms[half:])

        # Noise floor: mean of bottom 10% of frames
        noise_frames = max(len(sorted_rms) // 10, 1)
        noise_rms = np.mean(sorted_rms[:noise_frames])

        if noise_rms <= 0:
            return 60.0  # effectively noiseless

        snr_db = 20.0 * np.log10(signal_rms / noise_rms)
        return float(snr_db)

    def _compute_speech_rate(self, audio: np.ndarray, sr: int) -> dict[str, Any]:
        """Estimate words per minute using onset detection as a syllable proxy.

        Uses librosa onset detection to count syllable-like events, then
        converts to an estimated WPM (assuming ~1.5 syllables per word on
        average for Portuguese/English).

        Args:
            audio: Audio time-series as a 1-D numpy array.
            sr: Sample rate in Hz.

        Returns:
            Dict with keys:
                - ``wpm`` (float): Estimated words per minute.
                - ``classification`` (str): ``"slow"``, ``"adequate"``, or ``"fast"``.
        """
        if audio is None or len(audio) == 0:
            return {"wpm": 0.0, "classification": "slow"}

        duration_sec = len(audio) / sr
        if duration_sec <= 0:
            return {"wpm": 0.0, "classification": "slow"}

        # Detect onsets (proxy for syllable boundaries)
        onset_frames = librosa.onset.onset_detect(
            y=audio,
            sr=sr,
            units="frames",
            backtrack=True,
        )
        num_onsets = len(onset_frames)

        # Estimate syllables per second, then convert to WPM
        # Average syllables per word ≈ 1.5 (conservative estimate)
        syllables_per_word = 1.5
        syllables_per_sec = num_onsets / duration_sec
        wpm = (syllables_per_sec / syllables_per_word) * 60.0

        if wpm < WPM_SLOW_THRESHOLD:
            classification = "slow"
        elif wpm <= WPM_FAST_THRESHOLD:
            classification = "adequate"
        else:
            classification = "fast"

        return {"wpm": float(wpm), "classification": classification}

    def _analyze_intonation(self, audio: np.ndarray, sr: int) -> int:
        """Analyze pitch variation to score intonation (0–25).

        Uses ``librosa.yin`` to extract fundamental frequency (F0) and scores
        based on the standard deviation of voiced frames.  More variation
        (up to a point) indicates better intonation.

        Args:
            audio: Audio time-series as a 1-D numpy array.
            sr: Sample rate in Hz.

        Returns:
            Integer score in [0, 25].
        """
        if audio is None or len(audio) == 0:
            return 0

        try:
            # YIN pitch estimation
            fmin = librosa.note_to_hz("C2")   # ~65 Hz
            fmax = librosa.note_to_hz("C7")   # ~2093 Hz

            f0 = librosa.yin(
                audio,
                fmin=fmin,
                fmax=fmax,
                sr=sr,
            )

            # Keep only voiced frames (non-zero, non-NaN pitch values)
            voiced = f0[(f0 > 0) & np.isfinite(f0)]

            if len(voiced) < 10:
                # Not enough voiced frames to assess intonation
                return 5

            pitch_std = float(np.std(voiced))

            # Score based on std-dev of pitch
            if pitch_std < 10.0:
                score = 5   # monotone
            elif pitch_std < PITCH_STD_GOOD:
                # Linear interpolation between 5 and 18
                score = int(5 + (pitch_std - 10.0) / (PITCH_STD_GOOD - 10.0) * 13)
            elif pitch_std < PITCH_STD_GREAT:
                # Linear interpolation between 18 and 25
                score = int(18 + (pitch_std - PITCH_STD_GOOD) / (PITCH_STD_GREAT - PITCH_STD_GOOD) * 7)
            else:
                # Very high variation — still good but cap at 25
                score = 25

        except Exception as exc:
            logger.warning("Intonation analysis failed: %s", exc)
            score = 5

        return max(0, min(MAX_SUBDIMENSION_SCORE, int(score)))

    def _detect_long_pauses(
        self,
        audio: np.ndarray,
        sr: int,
        threshold_sec: float = DEFAULT_PAUSE_THRESHOLD_SEC,
    ) -> list[dict[str, Any]]:
        """Detect silences longer than *threshold_sec* seconds.

        Uses ``librosa.effects.split`` to find non-silent intervals, then
        identifies gaps between them that exceed the threshold.

        Args:
            audio: Audio time-series as a 1-D numpy array.
            sr: Sample rate in Hz.
            threshold_sec: Minimum pause duration in seconds to report.

        Returns:
            List of dicts with keys:
                - ``timestamp`` (str): Start of the pause in ``HH:MM:SS`` format.
                - ``duration_sec`` (float): Duration of the pause in seconds.
        """
        if audio is None or len(audio) == 0:
            return []

        try:
            # Split audio into non-silent intervals
            # top_db=30 means frames 30 dB below peak are considered silent
            intervals = librosa.effects.split(audio, top_db=30)
        except Exception as exc:
            logger.warning("Pause detection failed: %s", exc)
            return []

        pauses: list[dict[str, Any]] = []

        # Check gap before first interval
        if len(intervals) > 0 and intervals[0][0] > 0:
            gap_start_sample = 0
            gap_end_sample = intervals[0][0]
            gap_duration = (gap_end_sample - gap_start_sample) / sr
            if gap_duration >= threshold_sec:
                pauses.append({
                    "timestamp": _seconds_to_hhmmss(gap_start_sample / sr),
                    "duration_sec": float(gap_duration),
                })

        # Check gaps between consecutive intervals
        for i in range(len(intervals) - 1):
            gap_start_sample = intervals[i][1]
            gap_end_sample = intervals[i + 1][0]
            gap_duration = (gap_end_sample - gap_start_sample) / sr
            if gap_duration >= threshold_sec:
                pauses.append({
                    "timestamp": _seconds_to_hhmmss(gap_start_sample / sr),
                    "duration_sec": float(gap_duration),
                })

        return pauses

    def _analyze_volume(self, audio: np.ndarray) -> int:
        """Analyze average RMS volume and return a score (0–25).

        Penalizes audio that is too quiet or too loud; rewards audio in the
        ideal RMS range.

        Args:
            audio: Audio time-series as a 1-D numpy array.

        Returns:
            Integer score in [0, 25].
        """
        if audio is None or len(audio) == 0:
            return 0

        rms = float(np.sqrt(np.mean(audio ** 2)))

        if rms <= 0:
            return 0

        if rms < VOLUME_RMS_LOW:
            # Very quiet — score 0–8
            score = int((rms / VOLUME_RMS_LOW) * 8)
        elif rms < VOLUME_RMS_IDEAL_LOW:
            # Quiet but acceptable — score 8–18
            score = int(8 + (rms - VOLUME_RMS_LOW) / (VOLUME_RMS_IDEAL_LOW - VOLUME_RMS_LOW) * 10)
        elif rms <= VOLUME_RMS_IDEAL_HIGH:
            # Ideal range — score 18–25
            score = int(18 + (rms - VOLUME_RMS_IDEAL_LOW) / (VOLUME_RMS_IDEAL_HIGH - VOLUME_RMS_IDEAL_LOW) * 7)
        elif rms <= VOLUME_RMS_HIGH:
            # Loud but acceptable — score 12–18
            score = int(18 - (rms - VOLUME_RMS_IDEAL_HIGH) / (VOLUME_RMS_HIGH - VOLUME_RMS_IDEAL_HIGH) * 6)
        else:
            # Too loud — score 0–12
            score = max(0, int(12 - (rms - VOLUME_RMS_HIGH) * 20))

        return max(0, min(MAX_SUBDIMENSION_SCORE, int(score)))

    def _compute_score(
        self,
        rhythm: int,
        intonation: int,
        pauses: int,
        volume: int,
    ) -> int:
        """Compute the overall speech score as the sum of four sub-dimensions.

        Each sub-dimension contributes 0–25 points, for a total of 0–100.

        Args:
            rhythm: Rhythm sub-score (0–25).
            intonation: Intonation sub-score (0–25).
            pauses: Pauses sub-score (0–25).
            volume: Volume sub-score (0–25).

        Returns:
            Integer total score in [0, 100].
        """
        total = rhythm + intonation + pauses + volume
        return max(0, min(100, int(total)))

    def _compute_rhythm_score(self, speech_rate: dict[str, Any]) -> int:
        """Convert speech rate classification to a rhythm sub-score (0–25).

        Args:
            speech_rate: Dict returned by ``_compute_speech_rate``.

        Returns:
            Integer score in [0, 25].
        """
        classification = speech_rate.get("classification", "slow")
        wpm = speech_rate.get("wpm", 0.0)

        if classification == "adequate":
            # Full score for adequate rate; bonus for being near the center
            center = (WPM_SLOW_THRESHOLD + WPM_FAST_THRESHOLD) / 2.0  # 130
            distance = abs(wpm - center)
            max_distance = (WPM_FAST_THRESHOLD - WPM_SLOW_THRESHOLD) / 2.0  # 30
            score = int(25 - (distance / max_distance) * 5)
        elif classification == "slow":
            # Penalize proportionally to how slow
            if wpm <= 0:
                score = 0
            else:
                score = int((wpm / WPM_SLOW_THRESHOLD) * 15)
        else:  # fast
            # Penalize proportionally to how fast
            excess = wpm - WPM_FAST_THRESHOLD
            score = max(0, int(20 - excess / 10))

        return max(0, min(MAX_SUBDIMENSION_SCORE, int(score)))

    def _compute_pauses_score(
        self,
        long_pauses: list[dict[str, Any]],
        audio_duration_sec: float,
    ) -> int:
        """Score the use of pauses (0–25).

        A few long pauses are acceptable; too many penalize the score.

        Args:
            long_pauses: List of detected long pauses.
            audio_duration_sec: Total audio duration in seconds.

        Returns:
            Integer score in [0, 25].
        """
        num_pauses = len(long_pauses)

        if num_pauses == 0:
            return 25
        elif num_pauses == 1:
            return 22
        elif num_pauses == 2:
            return 18
        elif num_pauses <= 4:
            return 12
        elif num_pauses <= 7:
            return 6
        else:
            return max(0, int(25 - num_pauses * 3))

    def _generate_feedback(
        self,
        speech_rate: dict[str, Any],
        long_pauses: list[dict[str, Any]],
        intonation_score: int,
        volume_score: int,
    ) -> list[dict[str, Any]]:
        """Generate 3–5 improvement recommendations based on analysis results.

        Args:
            speech_rate: Dict from ``_compute_speech_rate``.
            long_pauses: List of detected long pauses.
            intonation_score: Intonation sub-score (0–25).
            volume_score: Volume sub-score (0–25).

        Returns:
            List of 3–5 recommendation dicts compatible with the
            ``Recommendation`` schema (keys: ``aspect``, ``timestamp``, ``text``).
        """
        recommendations: list[dict[str, Any]] = []

        # Rhythm recommendation
        classification = speech_rate.get("classification", "slow")
        wpm = speech_rate.get("wpm", 0.0)
        if classification == "slow":
            recommendations.append({
                "aspect": "speech_rate",
                "timestamp": None,
                "text": (
                    f"Sua velocidade de fala está lenta ({wpm:.0f} ppm). "
                    "Tente aumentar o ritmo para entre 100 e 160 palavras por minuto "
                    "para manter o engajamento do público."
                ),
            })
        elif classification == "fast":
            recommendations.append({
                "aspect": "speech_rate",
                "timestamp": None,
                "text": (
                    f"Sua velocidade de fala está rápida ({wpm:.0f} ppm). "
                    "Reduza o ritmo para entre 100 e 160 palavras por minuto "
                    "para garantir que o público acompanhe o conteúdo."
                ),
            })
        else:
            recommendations.append({
                "aspect": "speech_rate",
                "timestamp": None,
                "text": (
                    f"Sua velocidade de fala está adequada ({wpm:.0f} ppm). "
                    "Continue mantendo esse ritmo equilibrado durante toda a apresentação."
                ),
            })

        # Intonation recommendation
        if intonation_score < 10:
            recommendations.append({
                "aspect": "intonation",
                "timestamp": None,
                "text": (
                    "Sua entonação está muito monótona. Varie o tom de voz para enfatizar "
                    "pontos importantes e manter o interesse do público."
                ),
            })
        elif intonation_score < 18:
            recommendations.append({
                "aspect": "intonation",
                "timestamp": None,
                "text": (
                    "Sua entonação pode ser melhorada. Pratique variar o pitch ao destacar "
                    "ideias-chave e ao fazer perguntas retóricas."
                ),
            })
        else:
            recommendations.append({
                "aspect": "intonation",
                "timestamp": None,
                "text": (
                    "Sua variação de entonação está boa. Continue usando variações de tom "
                    "para tornar a apresentação mais dinâmica."
                ),
            })

        # Pauses recommendation
        if len(long_pauses) > 3:
            first_pause = long_pauses[0]
            recommendations.append({
                "aspect": "pauses",
                "timestamp": first_pause.get("timestamp"),
                "text": (
                    f"Foram detectadas {len(long_pauses)} pausas longas (>3s). "
                    "Reduza as pausas excessivas para manter o fluxo da apresentação. "
                    "Pausas curtas (1–2s) são naturais e ajudam na compreensão."
                ),
            })
        elif len(long_pauses) > 0:
            recommendations.append({
                "aspect": "pauses",
                "timestamp": long_pauses[0].get("timestamp"),
                "text": (
                    "Foram detectadas algumas pausas longas. "
                    "Pausas estratégicas podem ser eficazes, mas certifique-se de que "
                    "não interrompem o raciocínio do público."
                ),
            })
        else:
            recommendations.append({
                "aspect": "pauses",
                "timestamp": None,
                "text": (
                    "Não foram detectadas pausas excessivamente longas. "
                    "Lembre-se de usar pausas curtas intencionais para dar ênfase "
                    "a pontos importantes."
                ),
            })

        # Volume recommendation
        if volume_score < 10:
            recommendations.append({
                "aspect": "volume",
                "timestamp": None,
                "text": (
                    "O volume da sua voz está muito baixo ou muito alto. "
                    "Ajuste o volume para um nível confortável e consistente, "
                    "garantindo que todos no público possam ouvir claramente."
                ),
            })
        elif volume_score < 18:
            recommendations.append({
                "aspect": "volume",
                "timestamp": None,
                "text": (
                    "O volume da sua voz pode ser melhorado. "
                    "Tente manter um volume consistente e projetar a voz "
                    "de forma clara durante toda a apresentação."
                ),
            })
        else:
            recommendations.append({
                "aspect": "volume",
                "timestamp": None,
                "text": (
                    "O volume da sua voz está adequado. "
                    "Continue projetando a voz de forma clara e consistente."
                ),
            })

        # Ensure between 3 and 5 recommendations
        recommendations = recommendations[:5]
        while len(recommendations) < 3:
            recommendations.append({
                "aspect": "general",
                "timestamp": None,
                "text": (
                    "Pratique sua apresentação regularmente para desenvolver "
                    "maior confiança e naturalidade na comunicação oral."
                ),
            })

        return recommendations

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def analyze(self, audio_path: str) -> dict[str, Any]:
        """Orchestrate the full speech analysis pipeline.

        Extracts audio (if needed), checks quality, computes all sub-scores,
        and returns a dict compatible with the ``SpeechResult`` schema.

        Args:
            audio_path: Path to an audio or video file.

        Returns:
            Dict compatible with ``SpeechResult``:

            On success::

                {
                    "score": int,
                    "speech_rate_wpm": float,
                    "speech_rate_classification": str,
                    "long_pauses": [...],
                    "subdimension_scores": {
                        "rhythm": int,
                        "intonation": int,
                        "pauses": int,
                        "volume": int,
                    },
                    "recommendations": [...],
                }

            When audio quality is insufficient (SNR < 10 dB)::

                {"score": None, "audio_quality_insufficient": True}

            When no audio track is found::

                {"score": None, "no_audio_track": True}
        """
        extracted_path: str | None = None
        is_temp_file = False

        try:
            # Step 1: Extract audio from video if necessary
            try:
                extracted_path = self._extract_audio(audio_path)
                is_temp_file = (extracted_path != audio_path)
            except ValueError:
                # No audio track in the video
                logger.info("No audio track found in: %s", audio_path)
                return {"score": None, "no_audio_track": True}
            except RuntimeError as exc:
                stderr_msg = str(exc).lower()
                if "no audio" in stderr_msg or "audio" in stderr_msg:
                    return {"score": None, "no_audio_track": True}
                raise

            # Step 2: Load audio with librosa
            try:
                audio, sr = librosa.load(extracted_path, sr=None, mono=True)
            except Exception as exc:
                logger.error("Failed to load audio from %s: %s", extracted_path, exc)
                return {"score": None, "no_audio_track": True}

            if audio is None or len(audio) == 0:
                return {"score": None, "no_audio_track": True}

            # Step 3: Check audio quality (SNR)
            snr_db = self._check_audio_quality(audio, sr)
            logger.debug("Estimated SNR: %.1f dB for %s", snr_db, audio_path)

            if snr_db < SNR_MIN_DB:
                logger.info(
                    "Audio quality insufficient (SNR=%.1f dB < %.1f dB): %s",
                    snr_db,
                    SNR_MIN_DB,
                    audio_path,
                )
                return {"score": None, "audio_quality_insufficient": True}

            # Step 4: Compute all sub-analyses
            speech_rate = self._compute_speech_rate(audio, sr)
            intonation_score = self._analyze_intonation(audio, sr)
            long_pauses = self._detect_long_pauses(audio, sr)
            volume_score = self._analyze_volume(audio)

            # Step 5: Compute sub-dimension scores
            rhythm_score = self._compute_rhythm_score(speech_rate)
            audio_duration_sec = len(audio) / sr
            pauses_score = self._compute_pauses_score(long_pauses, audio_duration_sec)

            # Step 6: Compute overall score
            total_score = self._compute_score(
                rhythm=rhythm_score,
                intonation=intonation_score,
                pauses=pauses_score,
                volume=volume_score,
            )

            # Step 7: Generate recommendations
            recommendations = self._generate_feedback(
                speech_rate=speech_rate,
                long_pauses=long_pauses,
                intonation_score=intonation_score,
                volume_score=volume_score,
            )

            return {
                "score": total_score,
                "speech_rate_wpm": speech_rate["wpm"],
                "speech_rate_classification": speech_rate["classification"],
                "long_pauses": long_pauses,
                "subdimension_scores": {
                    "rhythm": rhythm_score,
                    "intonation": intonation_score,
                    "pauses": pauses_score,
                    "volume": volume_score,
                },
                "recommendations": recommendations,
            }

        finally:
            # Clean up temporary WAV file extracted from video
            if is_temp_file and extracted_path and os.path.exists(extracted_path):
                try:
                    os.unlink(extracted_path)
                except OSError as exc:
                    logger.warning("Failed to delete temp file %s: %s", extracted_path, exc)


# ---------------------------------------------------------------------------
# Utility functions
# ---------------------------------------------------------------------------


def _seconds_to_hhmmss(seconds: float) -> str:
    """Convert a duration in seconds to ``HH:MM:SS`` format.

    Args:
        seconds: Non-negative number of seconds.

    Returns:
        String in ``HH:MM:SS`` format (e.g. ``"00:05:30"``).
    """
    seconds = max(0.0, float(seconds))
    total_seconds = int(seconds)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"
