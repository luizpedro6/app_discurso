"""Content Analyzer — avalia estrutura narrativa, coerência e clareza via LLM.

Utiliza OpenAI GPT para identificar introdução/desenvolvimento/conclusão,
avaliar coerência temática e clareza das ideias, e gerar recomendações.

Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7
"""

from __future__ import annotations

import json
import logging
from typing import Any

import openai

from app.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

_STRUCTURE_PROMPT = """Você é um especialista em análise de discurso e retórica.
Analise o texto abaixo e identifique se ele possui introdução, desenvolvimento e conclusão.
Também identifique quantos segmentos temáticos distintos existem no texto.

Responda APENAS com um JSON válido no seguinte formato (sem markdown, sem explicações):
{{
  "has_introduction": true ou false,
  "has_development": true ou false,
  "has_conclusion": true ou false,
  "thematic_segments": <número inteiro>
}}

Texto:
{text}"""

_COHERENCE_PROMPT_WITH_TOPIC = """Você é um especialista em análise de discurso.
Avalie a coerência temática do texto abaixo considerando que o tema/objetivo da apresentação é: "{topic}".
Verifique se os tópicos abordados são consistentes com o tema principal.

Responda APENAS com um JSON válido no seguinte formato (sem markdown, sem explicações):
{{
  "coherence_score": <inteiro de 0 a 100>
}}

Texto:
{text}"""

_COHERENCE_PROMPT_WITHOUT_TOPIC = """Você é um especialista em análise de discurso.
Avalie a coerência temática do texto abaixo, verificando se os tópicos abordados são consistentes
entre si e se há um fio condutor claro ao longo da apresentação.

Responda APENAS com um JSON válido no seguinte formato (sem markdown, sem explicações):
{{
  "coherence_score": <inteiro de 0 a 100>
}}

Texto:
{text}"""

_CLARITY_PROMPT = """Você é um especialista em análise de discurso e comunicação.
Avalie a clareza das ideias no texto abaixo, identificando trechos com argumentação incompleta,
transições abruptas entre tópicos ou ideias mal desenvolvidas.

Responda APENAS com um JSON válido no seguinte formato (sem markdown, sem explicações):
{{
  "clarity_score": <inteiro de 0 a 100>
}}

Texto:
{text}"""

_FEEDBACK_PROMPT = """Você é um coach de comunicação e apresentações.
Com base na análise abaixo, gere entre 3 e 5 recomendações práticas e específicas para melhorar
a estrutura e clareza do conteúdo da apresentação.

Análise:
- Tem introdução: {has_introduction}
- Tem desenvolvimento: {has_development}
- Tem conclusão: {has_conclusion}
- Segmentos temáticos: {thematic_segments}
- Score de coerência: {coherence_score}/100
- Score de clareza: {clarity_score}/100

Responda APENAS com um JSON válido no seguinte formato (sem markdown, sem explicações):
{{
  "recommendations": [
    {{"aspect": "<aspecto>", "text": "<recomendação prática>"}},
    ...
  ]
}}

Gere exatamente entre 3 e 5 recomendações."""


# ---------------------------------------------------------------------------
# Default fallback values
# ---------------------------------------------------------------------------

_DEFAULT_STRUCTURE: dict[str, Any] = {
    "has_introduction": None,
    "has_development": None,
    "has_conclusion": None,
    "thematic_segments": 0,
}

_DEFAULT_FEEDBACK = [
    {
        "aspect": "estrutura",
        "timestamp": None,
        "text": "Organize sua apresentação com uma introdução clara, desenvolvimento dos pontos principais e uma conclusão que reforce a mensagem central.",
    },
    {
        "aspect": "coerência",
        "timestamp": None,
        "text": "Mantenha um fio condutor claro ao longo da apresentação, garantindo que todos os tópicos abordados estejam relacionados ao tema principal.",
    },
    {
        "aspect": "clareza",
        "timestamp": None,
        "text": "Desenvolva cada argumento de forma completa antes de passar para o próximo ponto, evitando transições abruptas entre tópicos.",
    },
]


# ---------------------------------------------------------------------------
# ContentAnalyzer
# ---------------------------------------------------------------------------


class ContentAnalyzer:
    """Analisa estrutura narrativa, coerência e clareza de uma transcrição via LLM."""

    def __init__(self) -> None:
        self._client = openai.OpenAI(api_key=settings.OPENAI_API_KEY)
        self._model = "gpt-4o-mini"

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _call_llm(self, prompt: str) -> str:
        """Envia prompt ao OpenAI e retorna o conteúdo da resposta."""
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=512,
        )
        return response.choices[0].message.content or ""

    def _parse_json(self, raw: str) -> dict[str, Any]:
        """Tenta extrair JSON da resposta do LLM."""
        raw = raw.strip()
        # Remove possíveis blocos de markdown
        if raw.startswith("```"):
            lines = raw.splitlines()
            raw = "\n".join(
                line for line in lines if not line.startswith("```")
            ).strip()
        return json.loads(raw)

    # ------------------------------------------------------------------
    # Core analysis methods
    # ------------------------------------------------------------------

    def _identify_structure(self, text: str) -> dict[str, Any]:
        """Identifica presença de introdução, desenvolvimento e conclusão via LLM.

        Returns:
            dict com chaves: has_introduction, has_development, has_conclusion,
            thematic_segments.
        """
        prompt = _STRUCTURE_PROMPT.format(text=text)
        raw = self._call_llm(prompt)
        data = self._parse_json(raw)

        return {
            "has_introduction": bool(data.get("has_introduction", False)),
            "has_development": bool(data.get("has_development", False)),
            "has_conclusion": bool(data.get("has_conclusion", False)),
            "thematic_segments": int(data.get("thematic_segments", 0)),
        }

    def _evaluate_coherence(self, text: str, topic: str | None) -> int:
        """Avalia coerência temática (0-100) via LLM.

        Se `topic` for fornecido, usa-o para contextualizar a avaliação.
        """
        if topic:
            prompt = _COHERENCE_PROMPT_WITH_TOPIC.format(text=text, topic=topic)
        else:
            prompt = _COHERENCE_PROMPT_WITHOUT_TOPIC.format(text=text)

        raw = self._call_llm(prompt)
        data = self._parse_json(raw)
        score = int(data.get("coherence_score", 50))
        return max(0, min(100, score))

    def _evaluate_clarity(self, text: str) -> int:
        """Avalia clareza das ideias (0-100) via LLM.

        Identifica trechos com argumentação incompleta ou transições abruptas.
        """
        prompt = _CLARITY_PROMPT.format(text=text)
        raw = self._call_llm(prompt)
        data = self._parse_json(raw)
        score = int(data.get("clarity_score", 50))
        return max(0, min(100, score))

    def _compute_score(
        self,
        structure: dict[str, Any],
        coherence: int,
        clarity: int,
    ) -> int:
        """Calcula score 0-100 como média ponderada.

        Pesos:
          - Estrutura: 40%  (score = proporção de seções presentes × 100)
          - Coerência: 30%
          - Clareza:   30%
        """
        has_intro = 1 if structure.get("has_introduction") else 0
        has_dev = 1 if structure.get("has_development") else 0
        has_conc = 1 if structure.get("has_conclusion") else 0
        structure_score = (has_intro + has_dev + has_conc) / 3 * 100

        weighted = structure_score * 0.40 + coherence * 0.30 + clarity * 0.30
        return max(0, min(100, round(weighted)))

    def _generate_feedback(self, analysis: dict[str, Any]) -> list[dict[str, Any]]:
        """Gera entre 3 e 5 recomendações com aspect, timestamp (None) e text."""
        prompt = _FEEDBACK_PROMPT.format(
            has_introduction=analysis.get("has_introduction"),
            has_development=analysis.get("has_development"),
            has_conclusion=analysis.get("has_conclusion"),
            thematic_segments=analysis.get("thematic_segments", 0),
            coherence_score=analysis.get("coherence_score", 50),
            clarity_score=analysis.get("clarity_score", 50),
        )
        raw = self._call_llm(prompt)
        data = self._parse_json(raw)
        recs = data.get("recommendations", [])

        # Normaliza para garantir campo timestamp
        result: list[dict[str, Any]] = []
        for rec in recs:
            result.append(
                {
                    "aspect": str(rec.get("aspect", "conteúdo")),
                    "timestamp": rec.get("timestamp", None),
                    "text": str(rec.get("text", "")),
                }
            )

        # Garante entre 3 e 5 recomendações
        if len(result) < 3:
            result = (result + _DEFAULT_FEEDBACK)[:3]
        elif len(result) > 5:
            result = result[:5]

        return result

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def analyze(
        self,
        transcription: dict[str, Any] | str,
        topic: str | None = None,
    ) -> dict[str, Any]:
        """Analisa o conteúdo da transcrição e retorna dict compatível com ContentResult.

        Args:
            transcription: dict com campo "text" (saída do Whisper) ou string direta.
            topic: tema/objetivo da apresentação informado pelo usuário (opcional).

        Returns:
            dict compatível com o schema ContentResult.
        """
        # Extrai texto
        if isinstance(transcription, dict):
            text = transcription.get("text", "")
        else:
            text = str(transcription)

        try:
            structure = self._identify_structure(text)
            coherence = self._evaluate_coherence(text, topic)
            clarity = self._evaluate_clarity(text)
            score = self._compute_score(structure, coherence, clarity)

            analysis_ctx = {
                **structure,
                "coherence_score": coherence,
                "clarity_score": clarity,
            }
            recommendations = self._generate_feedback(analysis_ctx)

        except Exception as exc:
            logger.warning(
                "ContentAnalyzer: falha na chamada à API OpenAI — usando scores padrão. Erro: %s",
                exc,
            )
            structure = _DEFAULT_STRUCTURE.copy()
            coherence = 50
            clarity = 50
            score = 50
            recommendations = list(_DEFAULT_FEEDBACK)

        result: dict[str, Any] = {
            "score": score,
            "has_introduction": structure.get("has_introduction"),
            "has_development": structure.get("has_development"),
            "has_conclusion": structure.get("has_conclusion"),
            "thematic_segments": structure.get("thematic_segments"),
            "coherence_score": coherence,
            "clarity_score": clarity,
            "recommendations": recommendations,
        }

        # Req 5.7 — análise estrutural inconclusiva quando < 3 segmentos temáticos
        thematic_segments = structure.get("thematic_segments") or 0
        if thematic_segments < 3:
            result["structural_analysis_inconclusive"] = True

        return result
