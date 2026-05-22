"""Language Analyzer — transcription, grammar errors, and filler word detection.

Uses OpenAI Whisper for transcription and GPT for grammar error detection.

Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9
"""

from __future__ import annotations

import logging
import re
from typing import Any

from faster_whisper import WhisperModel
import openai

from app.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Supported languages for language analysis
SUPPORTED_LANGUAGES = {"pt", "en", "es"}

# Filler words to detect (primarily Portuguese, but also common in other languages)
FILLER_WORDS = [
    "né",
    "tipo",
    "então",
    "basicamente",
    "certo",
    "ok",
    "ah",
    "eh",
    "hm",
]

# Score deduction constants
DEDUCTION_PER_GRAMMAR_ERROR = 5
MAX_GRAMMAR_DEDUCTION = 40
DEDUCTION_PER_FILLER_OCCURRENCE = 2
MAX_FILLER_DEDUCTION = 30

# Minimum word count for a complete analysis
MIN_WORD_COUNT = 50

# Feedback count bounds
MIN_FEEDBACK = 3
MAX_FEEDBACK = 5


def _seconds_to_hms(seconds: float) -> str:
    """Convert a float seconds value to HH:MM:SS string."""
    total = int(seconds)
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


class LanguageAnalyzer:
    """Analyzes language quality of a presentation audio/video file.

    Workflow:
    1. Transcribe audio with Whisper.
    2. Detect filler words in the transcription.
    3. Detect grammar errors via OpenAI GPT.
    4. Compute a 0–100 score.
    5. Generate 3–5 improvement recommendations.
    """

    def transcribe(self, audio_path: str) -> dict:
        """Transcribe an audio/video file using faster-whisper.

        Args:
            audio_path: Path to the audio or video file.

        Returns:
            A dict with keys:
            - ``text``: full transcription string.
            - ``language``: detected language code (e.g. ``"pt"``).
            - ``segments``: list of dicts with ``start``, ``end``, ``text``.
        """
        logger.info("transcribe: loading faster-whisper model (base)")
        model = WhisperModel("base", device="cpu", compute_type="int8")

        logger.info("transcribe: transcribing file=%s", audio_path)
        segments_iter, info = model.transcribe(audio_path, beam_size=5)

        segments = []
        full_text_parts = []
        for seg in segments_iter:
            segments.append({
                "start": float(seg.start),
                "end": float(seg.end),
                "text": seg.text,
            })
            full_text_parts.append(seg.text)

        return {
            "text": " ".join(full_text_parts).strip(),
            "language": info.language,
            "segments": segments,
        }

    def _detect_filler_words(self, transcription: dict) -> list[dict]:
        """Detect filler words in the transcription.

        Counts occurrences of each filler word and records the timestamps of
        the segments where they appear.

        Args:
            transcription: Dict returned by :meth:`transcribe`.

        Returns:
            List of dicts with keys ``word``, ``count``, ``timestamps``.
            Only words with at least one occurrence are included.
        """
        # Build a map: filler_word -> {"count": int, "timestamps": [str]}
        filler_data: dict[str, dict[str, Any]] = {
            word: {"count": 0, "timestamps": []} for word in FILLER_WORDS
        }

        for segment in transcription.get("segments", []):
            seg_text = segment.get("text", "").lower()
            seg_start = segment.get("start", 0.0)
            timestamp = _seconds_to_hms(seg_start)

            for word in FILLER_WORDS:
                # Use word-boundary matching to avoid partial matches
                pattern = r"\b" + re.escape(word) + r"\b"
                matches = re.findall(pattern, seg_text)
                if matches:
                    filler_data[word]["count"] += len(matches)
                    # Record the segment timestamp once per segment (not per match)
                    if timestamp not in filler_data[word]["timestamps"]:
                        filler_data[word]["timestamps"].append(timestamp)

        return [
            {"word": word, "count": data["count"], "timestamps": data["timestamps"]}
            for word, data in filler_data.items()
            if data["count"] > 0
        ]

    def _detect_grammar_errors(self, transcription: dict) -> list[dict]:
        """Detect grammar errors in the transcription using OpenAI GPT.

        Sends the transcription text to GPT with a prompt asking for grammar
        errors in Portuguese. Falls back to an empty list if the API call fails.

        Args:
            transcription: Dict returned by :meth:`transcribe`.

        Returns:
            List of dicts with keys ``text``, ``error_type``, ``suggestion``.
        """
        text = transcription.get("text", "").strip()
        if not text:
            return []

        prompt = (
            "Você é um especialista em gramática da língua portuguesa. "
            "Analise o texto abaixo e identifique erros gramaticais, incluindo "
            "concordância verbal, concordância nominal e regência. "
            "Para cada erro encontrado, retorne um objeto JSON com os campos:\n"
            '- "text": o trecho com erro\n'
            '- "error_type": o tipo do erro (ex: "concordancia_verbal", '
            '"concordancia_nominal", "regencia")\n'
            '- "suggestion": a correção sugerida\n\n'
            "Retorne APENAS um array JSON válido. Se não houver erros, retorne [].\n\n"
            f"Texto:\n{text}"
        )

        try:
            client = openai.OpenAI(api_key=settings.OPENAI_API_KEY)
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": "Você é um especialista em gramática portuguesa. Responda apenas com JSON válido.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.0,
                response_format={"type": "json_object"},
            )

            raw = response.choices[0].message.content or "[]"

            # The response_format json_object wraps the array in an object;
            # handle both {"errors": [...]} and a bare array.
            import json

            parsed = json.loads(raw)
            if isinstance(parsed, list):
                errors = parsed
            elif isinstance(parsed, dict):
                # Try common wrapper keys
                for key in ("errors", "grammar_errors", "results", "items"):
                    if key in parsed and isinstance(parsed[key], list):
                        errors = parsed[key]
                        break
                else:
                    # Fallback: look for any list value
                    errors = next(
                        (v for v in parsed.values() if isinstance(v, list)), []
                    )
            else:
                errors = []

            # Validate and normalise each error entry
            validated: list[dict] = []
            for item in errors:
                if not isinstance(item, dict):
                    continue
                validated.append(
                    {
                        "text": str(item.get("text", "")),
                        "error_type": str(item.get("error_type", "unknown")),
                        "suggestion": str(item.get("suggestion", "")),
                    }
                )
            return validated

        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "_detect_grammar_errors: OpenAI API call failed — returning empty list. Error: %s",
                exc,
            )
            return []

    def _compute_score(self, errors: list, fillers: list) -> int:
        """Compute a 0–100 language score.

        Starts at 100 and deducts:
        - 5 points per grammar error (max deduction: 40).
        - 2 points per filler word *occurrence* (max deduction: 30).

        Args:
            errors: List of grammar error dicts.
            fillers: List of filler word occurrence dicts.

        Returns:
            Integer score in [0, 100].
        """
        grammar_deduction = min(len(errors) * DEDUCTION_PER_GRAMMAR_ERROR, MAX_GRAMMAR_DEDUCTION)

        total_filler_occurrences = sum(f.get("count", 0) for f in fillers)
        filler_deduction = min(
            total_filler_occurrences * DEDUCTION_PER_FILLER_OCCURRENCE, MAX_FILLER_DEDUCTION
        )

        score = 100 - grammar_deduction - filler_deduction
        return max(0, score)

    def _generate_feedback(self, errors: list, fillers: list) -> list[dict]:
        """Generate 3–5 improvement recommendations.

        Always produces between MIN_FEEDBACK and MAX_FEEDBACK recommendations.
        Includes substitution suggestions for filler words.

        Args:
            errors: List of grammar error dicts.
            fillers: List of filler word occurrence dicts.

        Returns:
            List of dicts with keys ``aspect``, ``timestamp`` (None), ``text``.
        """
        recommendations: list[dict] = []

        # --- Filler word recommendations (up to 2) ---
        filler_suggestions = {
            "né": "não é mesmo, correto",
            "tipo": "por exemplo, como",
            "então": "portanto, assim",
            "basicamente": "em essência, fundamentalmente",
            "certo": "está claro, entendido",
            "ok": "muito bem, concordo",
            "ah": "(pausa natural)",
            "eh": "(pausa natural)",
            "hm": "(pausa natural)",
        }

        # Sort fillers by count descending to highlight the most frequent ones
        sorted_fillers = sorted(fillers, key=lambda f: f.get("count", 0), reverse=True)
        for filler in sorted_fillers[:2]:
            word = filler.get("word", "")
            count = filler.get("count", 0)
            suggestion = filler_suggestions.get(word, "uma expressão mais precisa")
            recommendations.append(
                {
                    "aspect": "filler_words",
                    "timestamp": None,
                    "text": (
                        f"A expressão \"{word}\" foi usada {count} vez(es). "
                        f"Considere substituí-la por: {suggestion}."
                    ),
                }
            )

        # --- Grammar error recommendations (up to 2) ---
        for error in errors[:2]:
            error_text = error.get("text", "")
            error_type = error.get("error_type", "")
            suggestion = error.get("suggestion", "")
            recommendations.append(
                {
                    "aspect": "grammar",
                    "timestamp": None,
                    "text": (
                        f"Erro de {error_type} detectado em: \"{error_text}\". "
                        f"Sugestão: {suggestion}."
                    ),
                }
            )

        # --- General recommendations to reach the minimum of 3 ---
        general_recommendations = [
            {
                "aspect": "vocabulary",
                "timestamp": None,
                "text": (
                    "Diversifique o vocabulário evitando repetições excessivas de termos. "
                    "Use sinônimos e expressões variadas para manter o interesse do público."
                ),
            },
            {
                "aspect": "clarity",
                "timestamp": None,
                "text": (
                    "Construa frases mais curtas e diretas. Sentenças longas e complexas "
                    "dificultam a compreensão do público."
                ),
            },
            {
                "aspect": "fluency",
                "timestamp": None,
                "text": (
                    "Pratique a leitura em voz alta para melhorar a fluência verbal e "
                    "reduzir pausas desnecessárias no discurso."
                ),
            },
            {
                "aspect": "grammar",
                "timestamp": None,
                "text": (
                    "Revise as regras de concordância verbal e nominal para garantir "
                    "que sujeito e predicado estejam sempre em harmonia."
                ),
            },
            {
                "aspect": "filler_words",
                "timestamp": None,
                "text": (
                    "Substitua vícios de linguagem por pausas naturais. Uma pausa breve "
                    "transmite mais confiança do que palavras de preenchimento."
                ),
            },
        ]

        # Fill up to MIN_FEEDBACK with general recommendations
        for rec in general_recommendations:
            if len(recommendations) >= MIN_FEEDBACK:
                break
            # Avoid duplicating aspects already covered
            if not any(r["aspect"] == rec["aspect"] for r in recommendations):
                recommendations.append(rec)

        # Trim to MAX_FEEDBACK
        return recommendations[:MAX_FEEDBACK]

    def analyze(self, audio_path: str) -> dict:
        """Orchestrate the full language analysis pipeline.

        Steps:
        1. Transcribe the audio with Whisper.
        2. Check if the detected language is supported.
        3. Detect filler words and grammar errors.
        4. Compute score and generate feedback.

        Args:
            audio_path: Path to the audio or video file.

        Returns:
            A dict compatible with the ``LanguageResult`` schema, plus optional
            flags:
            - ``language_not_supported``: True when the language is unsupported.
            - ``insufficient_content``: True when word count < 50.
        """
        logger.info("analyze: starting language analysis for file=%s", audio_path)

        # Step 1 — Transcribe
        transcription = self.transcribe(audio_path)
        detected_language = transcription.get("language", "")
        full_text = transcription.get("text", "")

        logger.info(
            "analyze: transcription complete language=%s words=%d",
            detected_language,
            len(full_text.split()),
        )

        # Step 2 — Language support check (Requirement 4.8)
        if detected_language not in SUPPORTED_LANGUAGES:
            logger.warning(
                "analyze: unsupported language detected=%s", detected_language
            )
            return {
                "score": None,
                "detected_language": detected_language,
                "language_not_supported": True,
                "transcription_word_count": len(full_text.split()) if full_text else 0,
                "grammar_errors": [],
                "filler_words": [],
                "recommendations": [],
            }

        # Step 3 — Detect filler words and grammar errors
        filler_words = self._detect_filler_words(transcription)
        grammar_errors = self._detect_grammar_errors(transcription)

        # Step 4 — Compute score and generate feedback
        score = self._compute_score(grammar_errors, filler_words)
        recommendations = self._generate_feedback(grammar_errors, filler_words)

        word_count = len(full_text.split()) if full_text else 0

        result: dict = {
            "score": score,
            "detected_language": detected_language,
            "transcription_word_count": word_count,
            "grammar_errors": grammar_errors,
            "filler_words": filler_words,
            "recommendations": recommendations,
        }

        # Requirement 4.9 — flag insufficient content
        if word_count < MIN_WORD_COUNT:
            logger.info(
                "analyze: insufficient content word_count=%d (< %d)",
                word_count,
                MIN_WORD_COUNT,
            )
            result["insufficient_content"] = True

        logger.info(
            "analyze: completed score=%s language=%s word_count=%d",
            score,
            detected_language,
            word_count,
        )
        return result
