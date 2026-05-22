"""Celery application instance.

Configura o broker e o backend usando Redis (``settings.REDIS_URL``).
Importe ``celery_app`` em qualquer módulo que precise registrar ou disparar tasks.

Requirements: 8.1, 8.4
"""

from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery(
    "discurso_app",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=[
        "app.workers.orchestrator",
        "app.workers.cleanup",
    ],
)

celery_app.conf.update(
    # Serialização
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    # Fuso horário
    timezone="UTC",
    enable_utc=True,
    # Limites de tempo padrão por task (podem ser sobrescritos por task)
    task_soft_time_limit=540,   # 9 min — lança SoftTimeLimitExceeded
    task_time_limit=600,        # 10 min — mata o processo
    # Retry automático em caso de falha de conexão com o broker
    broker_connection_retry_on_startup=True,
    # ---------------------------------------------------------------------------
    # Celery Beat schedule
    # ---------------------------------------------------------------------------
    beat_schedule={
        # Runs daily at 02:00 UTC — checks for users whose deletion was
        # requested more than 30 days ago and enqueues account deletion.
        # Requirements: 8.4
        "check-pending-deletions-daily": {
            "task": "app.workers.cleanup.check_pending_deletions",
            "schedule": crontab(hour=2, minute=0),
        },
    },
)
