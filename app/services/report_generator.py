"""Report Generator service.

Consolidates analyzer results into a persisted Report, and provides
export helpers for PDF (via reportlab) and JSON formats.

Requirements: 6.1, 6.2, 6.3, 6.4, 6.6, 6.7, 6.8, 6.9
"""

from __future__ import annotations

import io
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.models.analysis import Analysis, AnalysisStatus
from app.models.report import Report

# ---------------------------------------------------------------------------
# Dimension keys expected in the *results* dict
# ---------------------------------------------------------------------------
_DIMENSION_SCORE_KEYS: dict[str, str] = {
    "posture": "posture_score",
    "speech": "speech_score",
    "language": "language_score",
    "content": "content_score",
}

_DIMENSION_RESULT_KEYS: dict[str, str] = {
    "posture": "posture_result",
    "speech": "speech_result",
    "language": "language_result",
    "content": "content_result",
}

# Generic fallback texts used when there are not enough real strengths/improvements
_GENERIC_STRENGTHS = [
    "Boa presença geral na apresentação.",
    "Comunicação clara e objetiva.",
    "Engajamento adequado com o tema proposto.",
]

_GENERIC_IMPROVEMENTS = [
    "Trabalhe a variação de entonação para manter o público engajado.",
    "Reduza o uso de vícios de linguagem para maior fluidez.",
    "Estruture melhor a conclusão da apresentação.",
]


class ReportGenerator:
    """Consolidates analyzer results and generates the final Report.

    Usage::

        generator = ReportGenerator()
        report = generator.generate(analysis_id, results, db)
        if report:
            pdf_bytes = generator.export_pdf(report)
            json_data = generator.export_json(report)
    """

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _compute_overall_score(self, results: dict[str, Any]) -> int:
        """Compute the arithmetic mean of non-null dimension scores.

        Args:
            results: Mapping that may contain keys ``posture_score``,
                ``speech_score``, ``language_score``, and ``content_score``
                with integer values or ``None``.

        Returns:
            Integer in [0, 100] representing the overall score, or 0 when
            no scores are available.

        Validates: Requirements 6.2, 6.8
        """
        scores: list[int] = []
        for score_key in _DIMENSION_SCORE_KEYS.values():
            value = results.get(score_key)
            if value is not None:
                scores.append(int(value))

        if not scores:
            return 0

        average = sum(scores) / len(scores)
        return max(0, min(100, round(average)))

    def _build_executive_summary(self, results: dict[str, Any]) -> dict[str, list[str]]:
        """Build the executive summary with 3 strengths and 3 improvements.

        Dimensions with score >= 70 are treated as strengths; those with
        score < 70 are treated as areas for improvement.  Generic fallback
        texts are appended when there are fewer than 3 items in either list.

        Args:
            results: Same mapping passed to :meth:`generate`.

        Returns:
            ``{"strengths": [str, str, str], "improvements": [str, str, str]}``

        Validates: Requirement 6.4
        """
        dimension_labels: dict[str, str] = {
            "posture": "Postura corporal",
            "speech": "Discurso e oratória",
            "language": "Erros de linguagem",
            "content": "Conteúdo da apresentação",
        }

        strengths: list[str] = []
        improvements: list[str] = []

        for dim, score_key in _DIMENSION_SCORE_KEYS.items():
            score = results.get(score_key)
            if score is None:
                continue
            label = dimension_labels[dim]
            if score >= 70:
                strengths.append(f"{label} com pontuação de {score}/100.")
            else:
                improvements.append(
                    f"{label} precisa de atenção (pontuação: {score}/100)."
                )

        # Pad with generic texts if needed
        generic_strength_iter = iter(_GENERIC_STRENGTHS)
        while len(strengths) < 3:
            strengths.append(next(generic_strength_iter))

        generic_improvement_iter = iter(_GENERIC_IMPROVEMENTS)
        while len(improvements) < 3:
            improvements.append(next(generic_improvement_iter))

        return {
            "strengths": strengths[:3],
            "improvements": improvements[:3],
        }

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def generate(
        self,
        analysis_id: str,
        results: dict[str, Any],
        db: Session,
    ) -> Report | None:
        """Consolidate analyzer results and persist a Report to the database.

        If no dimension score is available the analysis is marked as
        ``"failed"`` and ``None`` is returned (Requirement 6.8 / Property 6).

        Args:
            analysis_id: UUID string of the parent :class:`Analysis`.
            results: Dict produced by the orchestrator worker containing
                optional keys ``posture_score``, ``speech_score``,
                ``language_score``, ``content_score``, ``posture_result``,
                ``speech_result``, ``language_result``, ``content_result``,
                and ``transcription``.
            db: Synchronous SQLAlchemy session.

        Returns:
            The persisted :class:`Report` instance, or ``None`` when all
            dimensions failed.

        Validates: Requirements 6.1, 6.2, 6.3, 6.4, 6.6, 6.8, 6.9
        """
        overall_score = self._compute_overall_score(results)

        # Property 6 / Requirement 6.8: no scores → mark analysis as failed
        has_any_score = any(
            results.get(k) is not None for k in _DIMENSION_SCORE_KEYS.values()
        )
        if not has_any_score:
            analysis = db.get(Analysis, uuid.UUID(str(analysis_id)))
            if analysis is not None:
                analysis.status = AnalysisStatus.FAILED
                analysis.error_message = (
                    "Nenhuma dimensão pôde ser analisada. "
                    "Verifique a qualidade do arquivo de mídia."
                )
                db.commit()
            return None

        # Determine omitted dimensions
        omitted: list[str] = [
            dim
            for dim, score_key in _DIMENSION_SCORE_KEYS.items()
            if results.get(score_key) is None
        ]

        executive_summary = self._build_executive_summary(results)

        now = datetime.now(tz=timezone.utc)
        expires_at = now + timedelta(days=365)

        report = Report(
            analysis_id=uuid.UUID(str(analysis_id)),
            overall_score=overall_score,
            posture_score=results.get("posture_score"),
            speech_score=results.get("speech_score"),
            language_score=results.get("language_score"),
            content_score=results.get("content_score"),
            executive_summary=executive_summary,
            posture_result=results.get("posture_result"),
            speech_result=results.get("speech_result"),
            language_result=results.get("language_result"),
            content_result=results.get("content_result"),
            transcription=results.get("transcription"),
            omitted_dimensions=omitted,
            created_at=now,
            expires_at=expires_at,
        )

        db.add(report)

        # Update analysis status to completed
        analysis = db.get(Analysis, uuid.UUID(str(analysis_id)))
        if analysis is not None:
            analysis.status = AnalysisStatus.COMPLETED
            analysis.completed_at = now

        db.commit()
        db.refresh(report)
        return report

    def export_pdf(self, report: Report) -> bytes:
        """Generate a PDF report using reportlab.

        The PDF includes:
        - Title and overall score
        - Individual dimension scores
        - Executive summary (strengths and improvements)
        - Recommendations extracted from each dimension result

        Args:
            report: A persisted :class:`Report` instance.

        Returns:
            Raw PDF bytes.

        Validates: Requirement 6.6
        """
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import (
            SimpleDocTemplate,
            Paragraph,
            Spacer,
            Table,
            TableStyle,
        )

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            rightMargin=2 * cm,
            leftMargin=2 * cm,
            topMargin=2 * cm,
            bottomMargin=2 * cm,
        )

        styles = getSampleStyleSheet()
        title_style = styles["Title"]
        heading_style = styles["Heading2"]
        normal_style = styles["Normal"]
        bullet_style = ParagraphStyle(
            "Bullet",
            parent=normal_style,
            leftIndent=20,
            spaceAfter=4,
        )

        story = []

        # ── Title ──────────────────────────────────────────────────────────
        story.append(Paragraph("Relatório de Análise de Apresentação", title_style))
        story.append(Spacer(1, 0.4 * cm))
        story.append(
            Paragraph(
                f"<b>Pontuação Geral:</b> {report.overall_score}/100",
                normal_style,
            )
        )
        story.append(Spacer(1, 0.6 * cm))

        # ── Dimension scores table ─────────────────────────────────────────
        story.append(Paragraph("Pontuações por Dimensão", heading_style))
        story.append(Spacer(1, 0.2 * cm))

        dimension_rows = [["Dimensão", "Pontuação"]]
        dimension_display: dict[str, tuple[str, int | None]] = {
            "Postura Corporal": report.posture_score,
            "Discurso e Oratória": report.speech_score,
            "Erros de Linguagem": report.language_score,
            "Conteúdo": report.content_score,
        }
        for dim_name, score in dimension_display.items():
            dimension_rows.append([dim_name, str(score) if score is not None else "N/A"])

        score_table = Table(dimension_rows, colWidths=[10 * cm, 4 * cm])
        score_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4A90D9")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("ALIGN", (1, 0), (1, -1), "CENTER"),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F0F4FA")]),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CCCCCC")),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(score_table)
        story.append(Spacer(1, 0.6 * cm))

        # ── Executive summary ──────────────────────────────────────────────
        summary = report.executive_summary or {}
        story.append(Paragraph("Resumo Executivo", heading_style))
        story.append(Spacer(1, 0.2 * cm))

        story.append(Paragraph("<b>Pontos Fortes</b>", normal_style))
        for strength in summary.get("strengths", []):
            story.append(Paragraph(f"• {strength}", bullet_style))
        story.append(Spacer(1, 0.3 * cm))

        story.append(Paragraph("<b>Áreas de Melhoria</b>", normal_style))
        for improvement in summary.get("improvements", []):
            story.append(Paragraph(f"• {improvement}", bullet_style))
        story.append(Spacer(1, 0.6 * cm))

        # ── Recommendations per dimension ──────────────────────────────────
        story.append(Paragraph("Recomendações por Dimensão", heading_style))
        story.append(Spacer(1, 0.2 * cm))

        dim_results: list[tuple[str, dict | None]] = [
            ("Postura Corporal", report.posture_result),
            ("Discurso e Oratória", report.speech_result),
            ("Erros de Linguagem", report.language_result),
            ("Conteúdo", report.content_result),
        ]

        for dim_name, dim_result in dim_results:
            if dim_result is None:
                continue
            recommendations = dim_result.get("recommendations", [])
            if not recommendations:
                continue
            story.append(Paragraph(f"<b>{dim_name}</b>", normal_style))
            for rec in recommendations:
                text = rec.get("text", "") if isinstance(rec, dict) else str(rec)
                story.append(Paragraph(f"• {text}", bullet_style))
            story.append(Spacer(1, 0.3 * cm))

        # ── Omitted dimensions notice ──────────────────────────────────────
        if report.omitted_dimensions:
            story.append(Spacer(1, 0.3 * cm))
            omitted_str = ", ".join(report.omitted_dimensions)
            story.append(
                Paragraph(
                    f"<i>Dimensões omitidas nesta análise: {omitted_str}.</i>",
                    normal_style,
                )
            )

        doc.build(story)
        return buffer.getvalue()

    def export_json(self, report: Report) -> dict[str, Any]:
        """Serialize a Report to a JSON-compatible dict.

        Args:
            report: A persisted :class:`Report` instance.

        Returns:
            Dictionary suitable for ``json.dumps`` or direct API response.

        Validates: Requirement 6.6
        """
        return {
            "id": str(report.id),
            "analysis_id": str(report.analysis_id),
            "overall_score": report.overall_score,
            "posture_score": report.posture_score,
            "speech_score": report.speech_score,
            "language_score": report.language_score,
            "content_score": report.content_score,
            "executive_summary": report.executive_summary,
            "posture_result": report.posture_result,
            "speech_result": report.speech_result,
            "language_result": report.language_result,
            "content_result": report.content_result,
            "transcription": report.transcription,
            "omitted_dimensions": report.omitted_dimensions,
            "created_at": report.created_at.isoformat() if report.created_at else None,
            "expires_at": report.expires_at.isoformat() if report.expires_at else None,
        }
