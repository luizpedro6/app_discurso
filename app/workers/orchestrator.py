"""Orchestrator Worker — coordinates the full analysis pipeline.

This module contains:
- ``orchestrate_analysis``: main Celery task that drives the pipeline.
- Stub subtasks for each analyzer dimension (posture, speech, language,
  content). These stubs return empty dicts and will be replaced by real
  implementations in tasks 6–9.
- ``generate_report``: stub that persists a minimal ``Report`` record.

Requirements: 6.5, 6.7
"""

from __future__ import annotations

import logging
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.celery_app import celery_app
from app.config import settings
from app.models.analysis import Analysis, AnalysisStatus
from app.models.report import Report

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Synchronous SQLAlchemy engine (required for Celery workers — no async)
# ---------------------------------------------------------------------------

# Convert asyncpg URL to psycopg2-compatible URL for sync usage
_sync_db_url = settings.DATABASE_URL.replace(
    "postgresql+asyncpg://", "postgresql+psycopg2://"
).replace(
    "postgresql+asyncio://", "postgresql+psycopg2://"
)

_sync_engine = create_engine(
    _sync_db_url,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
)

SyncSessionLocal = sessionmaker(
    bind=_sync_engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def _get_sync_session() -> Session:
    """Return a new synchronous SQLAlchemy session."""
    return SyncSessionLocal()


# ---------------------------------------------------------------------------
# S3 client helper
# ---------------------------------------------------------------------------

def _get_s3_client():
    """Return a configured boto3 S3 client."""
    return boto3.client(
        "s3",
        endpoint_url=settings.S3_ENDPOINT,
        aws_access_key_id=settings.S3_ACCESS_KEY,
        aws_secret_access_key=settings.S3_SECRET_KEY,
    )


# ---------------------------------------------------------------------------
# Stub subtasks — will be replaced in tasks 6–9
# ---------------------------------------------------------------------------

@celery_app.task(
    bind=True,
    soft_time_limit=540,
    time_limit=600,
    name="app.workers.orchestrator.run_posture_analysis",
)
def run_posture_analysis(self, analysis_id: str, file_path: str) -> dict[str, Any]:
    """Stub: Posture analyzer (MediaPipe). Implemented in task 6.

    Returns an empty dict until the real implementation is in place.
    """
    logger.info("[posture] stub called for analysis_id=%s", analysis_id)
    return {}


@celery_app.task(
    bind=True,
    soft_time_limit=540,
    time_limit=600,
    name="app.workers.orchestrator.run_speech_analysis",
)
def run_speech_analysis(self, analysis_id: str, file_path: str) -> dict[str, Any]:
    """Stub: Speech analyzer (librosa + pyannote). Implemented in task 7.

    Returns an empty dict until the real implementation is in place.
    """
    logger.info("[speech] stub called for analysis_id=%s", analysis_id)
    return {}


@celery_app.task(
    bind=True,
    soft_time_limit=540,
    time_limit=600,
    name="app.workers.orchestrator.run_language_analysis",
)
def run_language_analysis(self, analysis_id: str, file_path: str) -> dict[str, Any]:
    """Stub: Language analyzer (Whisper + LLM). Implemented in task 8.

    Returns an empty dict until the real implementation is in place.
    """
    logger.info("[language] stub called for analysis_id=%s", analysis_id)
    return {}


@celery_app.task(
    bind=True,
    soft_time_limit=540,
    time_limit=600,
    name="app.workers.orchestrator.run_content_analysis",
)
def run_content_analysis(self, analysis_id: str, file_path: str) -> dict[str, Any]:
    """Stub: Content analyzer (LLM). Implemented in task 9.

    Returns an empty dict until the real implementation is in place.
    """
    logger.info("[content] stub called for analysis_id=%s", analysis_id)
    return {}


# ---------------------------------------------------------------------------
# Report generation stub
# ---------------------------------------------------------------------------

def generate_report(analysis_id: str, results: dict[str, Any]) -> Report | None:
    """Persist a minimal ``Report`` record from the collected analyzer results.

    This is a stub implementation. The full ``ReportGenerator`` service will
    be implemented in task 11. For now it:
    - Computes a naive overall_score as the mean of available dimension scores
      (defaulting to 0 when a dimension returned an empty dict).
    - Stores raw result payloads in the corresponding JSON columns.
    - Sets ``expires_at`` to 12 months from now (Requirement 7.6).

    Returns the persisted ``Report`` on success, or ``None`` if all dimensions
    failed (in which case the analysis status is set to ``"failed"``).
    """
    session = _get_sync_session()
    try:
        analysis = session.get(Analysis, uuid.UUID(analysis_id))
        if analysis is None:
            logger.error("generate_report: Analysis %s not found", analysis_id)
            return None

        posture_result: dict | None = results.get("posture") or None
        speech_result: dict | None = results.get("speech") or None
        language_result: dict | None = results.get("language") or None
        content_result: dict | None = results.get("content") or None

        # Collect available scores (stub results return {} → score is None)
        def _extract_score(result: dict | None) -> int | None:
            if not result:
                return None
            return result.get("score")  # real analyzers will populate this

        posture_score = _extract_score(posture_result)
        speech_score = _extract_score(speech_result)
        language_score = _extract_score(language_result)
        content_score = _extract_score(content_result)

        available_scores = [
            s for s in [posture_score, speech_score, language_score, content_score]
            if s is not None
        ]

        # Requirement 6.8 / Property 6: at least one dimension must be present
        if not available_scores:
            logger.warning(
                "generate_report: all dimensions failed for analysis_id=%s — "
                "marking as failed",
                analysis_id,
            )
            analysis.status = AnalysisStatus.FAILED
            analysis.error_message = "All analyzer dimensions failed or returned no results."
            analysis.completed_at = datetime.now(tz=timezone.utc)
            session.commit()
            return None

        overall_score = round(sum(available_scores) / len(available_scores))

        omitted: list[str] = []
        if posture_score is None:
            omitted.append("posture")
        if speech_score is None:
            omitted.append("speech")
        if language_score is None:
            omitted.append("language")
        if content_score is None:
            omitted.append("content")

        now = datetime.now(tz=timezone.utc)
        report = Report(
            analysis_id=uuid.UUID(analysis_id),
            overall_score=overall_score,
            posture_score=posture_score,
            speech_score=speech_score,
            language_score=language_score,
            content_score=content_score,
            # Stub executive summary — ReportGenerator will build the real one
            executive_summary={"strengths": [], "improvements": []},
            posture_result=posture_result,
            speech_result=speech_result,
            language_result=language_result,
            content_result=content_result,
            omitted_dimensions=omitted,
            created_at=now,
            expires_at=now + timedelta(days=365),
        )
        session.add(report)

        analysis.status = AnalysisStatus.COMPLETED
        analysis.completed_at = now
        session.commit()
        session.refresh(report)
        logger.info(
            "generate_report: Report persisted for analysis_id=%s overall_score=%d",
            analysis_id,
            overall_score,
        )
        return report

    except Exception:
        session.rollback()
        logger.exception("generate_report: unexpected error for analysis_id=%s", analysis_id)
        raise
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Main orchestrator task
# ---------------------------------------------------------------------------

@celery_app.task(
    bind=True,
    soft_time_limit=540,
    time_limit=600,
    name="app.workers.orchestrator.orchestrate_analysis",
)
def orchestrate_analysis(self, analysis_id: str, media_type: str) -> None:
    """Coordinate the full analysis pipeline for a single media upload.

    Steps:
    1. Fetch the ``Analysis`` record and transition status to ``"processing"``.
    2. Download the media file from S3 to a temporary directory.
    3. Dispatch subtasks according to ``media_type``:
       - ``"video"``: posture + speech + language + content
       - ``"audio"``: speech + language + content (no posture — Requirement 2.7)
    4. Collect results, tolerating individual subtask failures.
    5. Call ``generate_report`` to persist the consolidated ``Report``.
    6. Transition status to ``"completed"`` or ``"failed"``.
    7. Handle ``SoftTimeLimitExceeded`` by marking the timed-out dimension
       and continuing with the remaining results (Requirement 6.5).

    Args:
        analysis_id: UUID string of the ``Analysis`` record.
        media_type: ``"video"`` or ``"audio"``.
    """
    logger.info(
        "orchestrate_analysis: starting analysis_id=%s media_type=%s",
        analysis_id,
        media_type,
    )

    session = _get_sync_session()
    tmp_dir: str | None = None

    try:
        # ------------------------------------------------------------------
        # Step 1 — Fetch Analysis and set status to "processing"
        # ------------------------------------------------------------------
        analysis = session.get(Analysis, uuid.UUID(analysis_id))
        if analysis is None:
            logger.error("orchestrate_analysis: Analysis %s not found", analysis_id)
            return

        analysis.status = AnalysisStatus.PROCESSING
        session.commit()

        storage_key: str = analysis.storage_key

        # ------------------------------------------------------------------
        # Step 2 — Download media file from S3 to a temp directory
        # ------------------------------------------------------------------
        tmp_dir = tempfile.mkdtemp(prefix="analysis_")
        file_extension = os.path.splitext(storage_key)[-1] or ""
        local_file_path = os.path.join(tmp_dir, f"{analysis_id}{file_extension}")

        try:
            s3 = _get_s3_client()
            s3.download_file(settings.S3_BUCKET, storage_key, local_file_path)
            logger.info(
                "orchestrate_analysis: downloaded s3://%s/%s → %s",
                settings.S3_BUCKET,
                storage_key,
                local_file_path,
            )
        except (BotoCoreError, ClientError) as exc:
            logger.exception(
                "orchestrate_analysis: S3 download failed for analysis_id=%s", analysis_id
            )
            _mark_failed(session, analysis, f"S3 download error: {exc}")
            return

        # ------------------------------------------------------------------
        # Step 3 & 4 — Dispatch subtasks and collect results
        # ------------------------------------------------------------------
        results: dict[str, Any] = {}

        # Helper to run a subtask synchronously within the orchestrator
        # process and handle per-dimension failures gracefully.
        def _run_subtask(name: str, task_fn, *args) -> dict[str, Any]:
            """Invoke a subtask and return its result dict.

            On ``SoftTimeLimitExceeded`` the dimension is marked as
            ``"timed_out"`` and an empty dict is returned so the pipeline
            can continue with the remaining dimensions (Requirement 6.5).
            On any other exception the dimension is marked as failed.
            """
            try:
                # apply() runs the task in the current process (eager mode).
                # In production Celery will route these to worker processes;
                # using apply_async + .get() here keeps the orchestrator
                # simple while still supporting the parallel dispatch pattern
                # described in the design.
                async_result = task_fn.apply_async(args=args)
                return async_result.get(timeout=500) or {}
            except SoftTimeLimitExceeded:
                logger.warning(
                    "orchestrate_analysis: dimension '%s' timed out for analysis_id=%s",
                    name,
                    analysis_id,
                )
                return {"timed_out": True}
            except Exception as exc:  # noqa: BLE001
                logger.exception(
                    "orchestrate_analysis: dimension '%s' failed for analysis_id=%s: %s",
                    name,
                    analysis_id,
                    exc,
                )
                return {"error": str(exc)}

        if media_type == "video":
            # All four dimensions for video
            results["posture"] = _run_subtask(
                "posture", run_posture_analysis, analysis_id, local_file_path
            )
            results["speech"] = _run_subtask(
                "speech", run_speech_analysis, analysis_id, local_file_path
            )
            results["language"] = _run_subtask(
                "language", run_language_analysis, analysis_id, local_file_path
            )
            results["content"] = _run_subtask(
                "content", run_content_analysis, analysis_id, local_file_path
            )
        else:
            # Audio-only: skip posture (Requirement 2.7)
            results["speech"] = _run_subtask(
                "speech", run_speech_analysis, analysis_id, local_file_path
            )
            results["language"] = _run_subtask(
                "language", run_language_analysis, analysis_id, local_file_path
            )
            results["content"] = _run_subtask(
                "content", run_content_analysis, analysis_id, local_file_path
            )

        logger.info(
            "orchestrate_analysis: all subtasks finished for analysis_id=%s dimensions=%s",
            analysis_id,
            list(results.keys()),
        )

        # ------------------------------------------------------------------
        # Step 5 — Generate consolidated report
        # ------------------------------------------------------------------
        # Re-open a fresh session for generate_report (it manages its own)
        session.close()
        generate_report(analysis_id, results)

    except SoftTimeLimitExceeded:
        # The orchestrator itself hit the soft limit — mark as failed
        logger.error(
            "orchestrate_analysis: orchestrator soft time limit exceeded for analysis_id=%s",
            analysis_id,
        )
        try:
            fresh_session = _get_sync_session()
            analysis_obj = fresh_session.get(Analysis, uuid.UUID(analysis_id))
            if analysis_obj:
                _mark_failed(
                    fresh_session,
                    analysis_obj,
                    "Pipeline timed out (orchestrator soft limit exceeded).",
                )
        except Exception:
            logger.exception(
                "orchestrate_analysis: failed to mark analysis as failed after timeout"
            )

    except Exception:
        logger.exception(
            "orchestrate_analysis: unexpected error for analysis_id=%s", analysis_id
        )
        try:
            fresh_session = _get_sync_session()
            analysis_obj = fresh_session.get(Analysis, uuid.UUID(analysis_id))
            if analysis_obj:
                _mark_failed(
                    fresh_session,
                    analysis_obj,
                    "Unexpected orchestrator error.",
                )
        except Exception:
            logger.exception(
                "orchestrate_analysis: failed to mark analysis as failed after exception"
            )

    finally:
        # Clean up the temporary directory
        if tmp_dir and os.path.isdir(tmp_dir):
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)
            logger.debug("orchestrate_analysis: cleaned up tmp_dir=%s", tmp_dir)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _mark_failed(session: Session, analysis: Analysis, reason: str) -> None:
    """Transition an ``Analysis`` to ``"failed"`` and commit."""
    try:
        analysis.status = AnalysisStatus.FAILED
        analysis.error_message = reason
        analysis.completed_at = datetime.now(tz=timezone.utc)
        session.commit()
        logger.info(
            "_mark_failed: analysis_id=%s marked as failed: %s", analysis.id, reason
        )
    except Exception:
        session.rollback()
        logger.exception("_mark_failed: could not persist failure for analysis_id=%s", analysis.id)
    finally:
        session.close()
