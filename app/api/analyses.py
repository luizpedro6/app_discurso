"""Analyses endpoints.

Gerencia o ciclo de vida de análises de mídia: upload, consulta de status,
listagem do histórico, exportação de relatórios e gráfico de evolução.

Requirements: 1.6, 1.7, 1.8, 1.13, 6.6, 7.2, 7.3, 7.4, 7.5, 7.7, 7.8, 7.9, 8.1, 8.5
"""

from __future__ import annotations

import os
import tempfile
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.analysis import Analysis, AnalysisStatus, MediaType
from app.models.report import Report
from app.models.user import User
from app.schemas.analysis import AnalysisListItem, AnalysisResponse
from app.services.auth_service import get_current_user
from app.services.report_generator import ReportGenerator
from app.services.storage_service import StorageService
from app.validators.upload_validator import UploadValidator

router = APIRouter(tags=["analyses"])

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_validator = UploadValidator()


def _storage_key(analysis_id: uuid.UUID, filename: str) -> str:
    """Gera a chave S3 para um arquivo de análise."""
    return f"uploads/{analysis_id}/{filename}"


# ---------------------------------------------------------------------------
# POST /analyses — inicia nova análise
# ---------------------------------------------------------------------------

@router.post(
    "",
    response_model=AnalysisResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload de mídia e início de análise",
    description=(
        "Recebe um arquivo de vídeo ou áudio via multipart/form-data, valida "
        "formato, tamanho e duração, faz upload para o object storage, persiste "
        "os metadados no banco e enfileira o job de análise. "
        "Retorna HTTP 202 com os metadados da análise criada."
    ),
)
async def create_analysis(
    file: UploadFile,
    media_type: Annotated[str, Form(description="Tipo de mídia: 'video' ou 'audio'")],
    topic: Annotated[
        str | None,
        Form(description="Tema ou objetivo da apresentação (opcional)"),
    ] = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalysisResponse:
    """Inicia uma nova análise de mídia.

    Fluxo:
    1. Salva o arquivo em diretório temporário.
    2. Valida formato e tamanho via ``UploadValidator.validate()``.
    3. Sonda duração via ``UploadValidator.probe_duration()`` e valida.
    4. Faz upload para S3 via ``StorageService``.
    5. Cria registro ``Analysis`` no banco com status ``"pending"``.
    6. Enfileira task Celery ``orchestrate_analysis``.
    7. Retorna HTTP 202 com ``AnalysisResponse``.

    Requirements: 1.6, 1.7, 1.8, 1.13, 8.1, 8.5
    """
    # ------------------------------------------------------------------
    # 1. Salvar arquivo em diretório temporário
    # ------------------------------------------------------------------
    original_filename = file.filename or "upload"
    file_content = await file.read()
    file_size = len(file_content)

    # ------------------------------------------------------------------
    # 2. Validar formato e tamanho
    # ------------------------------------------------------------------
    validation = _validator.validate(
        filename=original_filename,
        file_size=file_size,
        media_type=media_type,
    )
    if not validation.is_valid:
        # HTTP 413 para tamanho excedido, 422 para formato inválido
        if validation.error_message and (
            "excede o tamanho máximo" in validation.error_message
        ):
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=validation.error_message,
            )
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=validation.error_message,
        )

    # ------------------------------------------------------------------
    # 3. Sondar duração via ffprobe e validar
    # ------------------------------------------------------------------
    # Escreve em arquivo temporário para que o ffprobe possa ler
    suffix = os.path.splitext(original_filename)[-1] or ""
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(file_content)
        tmp_path = tmp.name

    try:
        try:
            duration = _validator.probe_duration(tmp_path)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            )

        duration_validation = _validator.validate_duration(duration)
        if not duration_validation.is_valid:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=duration_validation.error_message,
            )

        # ------------------------------------------------------------------
        # 4. Upload para S3
        # ------------------------------------------------------------------
        analysis_id = uuid.uuid4()
        storage_key = _storage_key(analysis_id, original_filename)

        storage = StorageService()
        try:
            storage.upload_file(tmp_path, storage_key)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Falha ao fazer upload para o object storage: {exc}",
            )

    finally:
        # Garante remoção do arquivo temporário mesmo em caso de erro
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    # ------------------------------------------------------------------
    # 5. Persistir Analysis no banco com status "pending"
    # ------------------------------------------------------------------
    try:
        media_type_enum = MediaType(media_type)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Tipo de mídia inválido: '{media_type}'. Use 'video' ou 'audio'.",
        )

    analysis = Analysis(
        id=analysis_id,
        user_id=current_user.id,
        media_type=media_type_enum,
        original_filename=original_filename,
        storage_key=storage_key,
        topic=topic,
        duration_seconds=duration,
        status=AnalysisStatus.PENDING,
    )
    db.add(analysis)
    await db.flush()
    await db.refresh(analysis)

    # ------------------------------------------------------------------
    # 6. Enfileirar task Celery
    # ------------------------------------------------------------------
    from app.workers.orchestrator import orchestrate_analysis  # noqa: PLC0415

    orchestrate_analysis.delay(str(analysis.id), media_type)

    # ------------------------------------------------------------------
    # 7. Retornar HTTP 202 com AnalysisResponse
    # ------------------------------------------------------------------
    return AnalysisResponse.model_validate(analysis)


# ---------------------------------------------------------------------------
# GET /analyses/evolution — gráfico de evolução temporal
# ---------------------------------------------------------------------------

@router.get(
    "/evolution",
    summary="Retorna série temporal de pontuações para o gráfico de evolução",
    description=(
        "Retorna as pontuações por dimensão de todas as análises concluídas do "
        "usuário autenticado, ordenadas cronologicamente. "
        "Se o usuário tiver menos de 2 análises, retorna mensagem informativa."
    ),
)
async def get_evolution(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Série temporal de pontuações para o gráfico de evolução.

    Busca todas as análises com status ``"completed"`` do usuário autenticado,
    carrega os Reports associados e monta a série temporal.

    Se o usuário tiver menos de 2 análises concluídas, retorna ``message``
    informando que o gráfico estará disponível após a segunda análise.

    Requirements: 7.4, 7.5, 8.5
    """
    # Busca análises completadas com seus reports em uma única query
    result = await db.execute(
        select(Analysis)
        .where(
            Analysis.user_id == current_user.id,
            Analysis.status == AnalysisStatus.COMPLETED,
        )
        .order_by(Analysis.created_at.asc())
    )
    analyses = result.scalars().all()

    if len(analyses) < 2:
        return {
            "analyses": [],
            "message": "O gráfico de evolução estará disponível após a segunda análise.",
        }

    # Carrega os reports para cada análise
    analysis_ids = [a.id for a in analyses]
    reports_result = await db.execute(
        select(Report).where(Report.analysis_id.in_(analysis_ids))
    )
    reports_by_analysis: dict[uuid.UUID, Report] = {
        r.analysis_id: r for r in reports_result.scalars().all()
    }

    series: list[dict[str, Any]] = []
    for analysis in analyses:
        report = reports_by_analysis.get(analysis.id)
        if report is None:
            continue
        series.append(
            {
                "analysis_id": str(analysis.id),
                "created_at": analysis.created_at.isoformat(),
                "overall_score": report.overall_score,
                "posture_score": report.posture_score,
                "speech_score": report.speech_score,
                "language_score": report.language_score,
                "content_score": report.content_score,
            }
        )

    return {
        "analyses": series,
        "message": None,
    }


# ---------------------------------------------------------------------------
# GET /analyses/{analysis_id} — consulta status ou relatório
# ---------------------------------------------------------------------------

@router.get(
    "/{analysis_id}",
    response_model=AnalysisResponse,
    summary="Consulta status ou resultado de uma análise",
)
async def get_analysis(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AnalysisResponse:
    """Retorna os metadados e status de uma análise específica.

    Verifica que a análise pertence ao usuário autenticado (ownership check).

    Requirements: 8.5
    """
    result = await db.execute(
        select(Analysis).where(Analysis.id == analysis_id)
    )
    analysis: Analysis | None = result.scalar_one_or_none()

    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Análise não encontrada.",
        )

    if analysis.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso negado: esta análise pertence a outro usuário.",
        )

    return AnalysisResponse.model_validate(analysis)


# ---------------------------------------------------------------------------
# GET /analyses — lista histórico do usuário
# ---------------------------------------------------------------------------

@router.get(
    "",
    response_model=list[AnalysisListItem],
    summary="Lista o histórico de análises do usuário autenticado",
)
async def list_analyses(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AnalysisListItem]:
    """Retorna todas as análises do usuário em ordem cronológica decrescente.

    Requirements: 7.2, 8.5
    """
    result = await db.execute(
        select(Analysis)
        .where(Analysis.user_id == current_user.id)
        .order_by(Analysis.created_at.desc())
    )
    analyses = result.scalars().all()
    return [AnalysisListItem.model_validate(a) for a in analyses]


# ---------------------------------------------------------------------------
# DELETE /analyses/{analysis_id} — marca análise para exclusão
# ---------------------------------------------------------------------------

@router.delete(
    "/{analysis_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Exclui uma análise e seus dados associados",
    description=(
        "Verifica ownership, deleta o arquivo do S3 via StorageService, "
        "deleta a análise do banco e retorna HTTP 204."
    ),
)
async def delete_analysis(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Deleta a análise imediatamente (S3 + banco) e retorna HTTP 204.

    Verifica ownership: retorna 404 se não existir, 403 se pertencer a outro usuário.
    Remove o arquivo do object storage via StorageService e deleta o registro do banco.

    Requirements: 7.7, 7.8, 7.9, 8.5
    """
    result = await db.execute(
        select(Analysis).where(Analysis.id == analysis_id)
    )
    analysis: Analysis | None = result.scalar_one_or_none()

    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Análise não encontrada.",
        )

    if analysis.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso negado: esta análise pertence a outro usuário.",
        )

    # Deleta o arquivo do S3
    try:
        StorageService().delete_file(analysis.storage_key)
    except Exception:
        # Falha no S3 não impede a exclusão do registro no banco
        pass

    # Deleta a análise do banco (cascade remove o Report associado)
    await db.delete(analysis)
    await db.flush()


# ---------------------------------------------------------------------------
# GET /analyses/{analysis_id}/report/pdf — exporta relatório em PDF
# ---------------------------------------------------------------------------

@router.get(
    "/{analysis_id}/report/pdf",
    summary="Exporta o relatório de uma análise em formato PDF",
    response_class=Response,
    responses={
        200: {
            "content": {"application/pdf": {}},
            "description": "Arquivo PDF do relatório",
        },
        404: {"description": "Análise ou relatório não encontrado"},
        403: {"description": "Acesso negado"},
    },
)
async def export_report_pdf(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Gera e retorna o relatório em PDF.

    Verifica ownership e busca o Report associado à análise.
    Chama ``ReportGenerator().export_pdf(report)`` e retorna os bytes
    com ``Content-Type: application/pdf``.

    Requirements: 6.6, 7.3, 8.5
    """
    analysis, report = await _get_analysis_and_report(analysis_id, current_user, db)

    pdf_bytes = ReportGenerator().export_pdf(report)

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename=report.pdf'},
    )


# ---------------------------------------------------------------------------
# GET /analyses/{analysis_id}/report/json — exporta relatório em JSON
# ---------------------------------------------------------------------------

@router.get(
    "/{analysis_id}/report/json",
    summary="Exporta o relatório de uma análise em formato JSON",
    responses={
        404: {"description": "Análise ou relatório não encontrado"},
        403: {"description": "Acesso negado"},
    },
)
async def export_report_json(
    analysis_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Retorna o relatório serializado como JSON.

    Verifica ownership e busca o Report associado à análise.
    Chama ``ReportGenerator().export_json(report)`` e retorna o dict.

    Requirements: 6.6, 7.3, 8.5
    """
    _analysis, report = await _get_analysis_and_report(analysis_id, current_user, db)

    return ReportGenerator().export_json(report)


# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------

async def _get_analysis_and_report(
    analysis_id: uuid.UUID,
    current_user: User,
    db: AsyncSession,
) -> tuple[Analysis, Report]:
    """Busca a análise e seu report, verificando ownership.

    Raises:
        HTTPException(404): Se a análise ou o report não existirem.
        HTTPException(403): Se a análise pertencer a outro usuário.
    """
    result = await db.execute(
        select(Analysis).where(Analysis.id == analysis_id)
    )
    analysis: Analysis | None = result.scalar_one_or_none()

    if analysis is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Análise não encontrada.",
        )

    if analysis.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso negado: esta análise pertence a outro usuário.",
        )

    report_result = await db.execute(
        select(Report).where(Report.analysis_id == analysis_id)
    )
    report: Report | None = report_result.scalar_one_or_none()

    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Relatório não encontrado. A análise pode ainda estar em processamento.",
        )

    return analysis, report
