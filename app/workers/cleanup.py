"""Cleanup Worker — account deletion and data purge tasks.

Contains two Celery tasks:

- ``delete_user_account(user_id)``: permanently removes all S3 files,
  ``Report``, ``Analysis`` and ``User`` records for a given user.
- ``check_pending_deletions()``: Celery Beat periodic task (daily) that
  finds users whose ``deletion_requested_at`` is older than 30 days and
  enqueues ``delete_user_account`` for each of them.

Requirements: 8.4
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy import create_engine

from app.celery_app import celery_app
from app.config import settings
from app.models.analysis import Analysis
from app.models.report import Report
from app.models.user import User
from app.services.storage_service import StorageService

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Synchronous SQLAlchemy engine (Celery workers cannot use async sessions)
# ---------------------------------------------------------------------------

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
# delete_user_account
# ---------------------------------------------------------------------------

@celery_app.task(
    bind=True,
    name="app.workers.cleanup.delete_user_account",
    max_retries=3,
    default_retry_delay=60,
)
def delete_user_account(self, user_id: str) -> None:
    """Permanently delete all data associated with a user account.

    Steps:
    1. Fetch all ``Analysis`` records belonging to the user.
    2. For each analysis, delete the media file from S3 via ``StorageService``.
    3. Delete all ``Report`` records linked to those analyses.
    4. Delete all ``Analysis`` records.
    5. Delete the ``User`` record.
    6. Log each step.

    Args:
        user_id: UUID string of the user to delete.

    Requirements: 8.4
    """
    logger.info("delete_user_account: starting deletion for user_id=%s", user_id)

    try:
        user_uuid = uuid.UUID(user_id)
    except ValueError:
        logger.error("delete_user_account: invalid user_id=%s — aborting", user_id)
        return

    storage = StorageService()
    session = _get_sync_session()

    try:
        # ------------------------------------------------------------------
        # Step 1 — Fetch all analyses for the user
        # ------------------------------------------------------------------
        analyses: list[Analysis] = session.execute(
            select(Analysis).where(Analysis.user_id == user_uuid)
        ).scalars().all()

        logger.info(
            "delete_user_account: found %d analysis(es) for user_id=%s",
            len(analyses),
            user_id,
        )

        for analysis in analyses:
            analysis_id_str = str(analysis.id)

            # --------------------------------------------------------------
            # Step 2 — Delete media file from S3
            # --------------------------------------------------------------
            if analysis.storage_key:
                try:
                    storage.delete_file(analysis.storage_key)
                    logger.info(
                        "delete_user_account: deleted S3 object key=%s for analysis_id=%s",
                        analysis.storage_key,
                        analysis_id_str,
                    )
                except Exception as exc:  # noqa: BLE001
                    # Log and continue — a missing S3 object should not block
                    # the database cleanup.
                    logger.warning(
                        "delete_user_account: could not delete S3 object key=%s "
                        "for analysis_id=%s: %s",
                        analysis.storage_key,
                        analysis_id_str,
                        exc,
                    )

            # --------------------------------------------------------------
            # Step 3 — Delete Report linked to this analysis
            # --------------------------------------------------------------
            report: Report | None = session.execute(
                select(Report).where(Report.analysis_id == analysis.id)
            ).scalar_one_or_none()

            if report is not None:
                session.delete(report)
                logger.info(
                    "delete_user_account: deleted Report id=%s for analysis_id=%s",
                    report.id,
                    analysis_id_str,
                )

            # --------------------------------------------------------------
            # Step 4 — Delete Analysis record
            # --------------------------------------------------------------
            session.delete(analysis)
            logger.info(
                "delete_user_account: deleted Analysis id=%s for user_id=%s",
                analysis_id_str,
                user_id,
            )

        # Flush deletions of analyses/reports before removing the user
        session.flush()

        # ------------------------------------------------------------------
        # Step 5 — Delete User record
        # ------------------------------------------------------------------
        user: User | None = session.get(User, user_uuid)
        if user is not None:
            session.delete(user)
            logger.info(
                "delete_user_account: deleted User id=%s email=%s",
                user_id,
                user.email,
            )
        else:
            logger.warning(
                "delete_user_account: User id=%s not found — may have been "
                "deleted already",
                user_id,
            )

        session.commit()
        logger.info(
            "delete_user_account: completed successfully for user_id=%s", user_id
        )

    except Exception as exc:
        session.rollback()
        logger.exception(
            "delete_user_account: unexpected error for user_id=%s: %s", user_id, exc
        )
        raise self.retry(exc=exc)
    finally:
        session.close()


# ---------------------------------------------------------------------------
# check_pending_deletions (Celery Beat periodic task)
# ---------------------------------------------------------------------------

@celery_app.task(
    name="app.workers.cleanup.check_pending_deletions",
)
def check_pending_deletions() -> None:
    """Find users pending deletion for more than 30 days and enqueue cleanup.

    Runs daily via Celery Beat. Queries for ``User`` records where
    ``deletion_requested_at`` is set and is older than 30 days, then
    dispatches ``delete_user_account`` for each matching user.

    Requirements: 8.4
    """
    logger.info("check_pending_deletions: starting daily check")

    cutoff = datetime.now(tz=timezone.utc) - timedelta(days=30)
    session = _get_sync_session()

    try:
        users: list[User] = session.execute(
            select(User).where(
                User.deletion_requested_at.isnot(None),
                User.deletion_requested_at <= cutoff,
            )
        ).scalars().all()

        logger.info(
            "check_pending_deletions: found %d user(s) eligible for deletion "
            "(deletion_requested_at <= %s)",
            len(users),
            cutoff.isoformat(),
        )

        for user in users:
            user_id_str = str(user.id)
            logger.info(
                "check_pending_deletions: enqueuing delete_user_account for "
                "user_id=%s deletion_requested_at=%s",
                user_id_str,
                user.deletion_requested_at,
            )
            delete_user_account.delay(user_id_str)

    except Exception:
        logger.exception("check_pending_deletions: unexpected error during check")
        raise
    finally:
        session.close()

    logger.info("check_pending_deletions: finished")
