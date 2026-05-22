"""Event publisher for analysis pipeline status updates.

Uses a synchronous Redis client so it can be called safely from Celery
workers (which run in a regular synchronous context).

Each event is published as a JSON string to the channel
``analysis:{analysis_id}:status``, which is consumed by the WebSocket
endpoint (``app/api/websocket.py``) and forwarded to connected clients.

Requirements: 1.7, 1.8, 6.5, 8.5
"""

from __future__ import annotations

import json
import logging

import redis

from app.config import settings

logger = logging.getLogger(__name__)


class EventPublisher:
    """Publishes analysis progress events to Redis Pub/Sub.

    Designed for use inside Celery workers (synchronous context).
    A single Redis connection is created lazily on first use and reused
    for the lifetime of the instance.

    Example::

        publisher = EventPublisher()
        publisher.publish_dimension_start("abc-123", "posture")
        publisher.publish_dimension_complete("abc-123", "posture", score=78)
        publisher.publish_analysis_complete("abc-123", overall_score=82)
    """

    def __init__(self) -> None:
        self._client: redis.Redis | None = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @property
    def _redis(self) -> redis.Redis:
        """Lazy-initialised synchronous Redis client."""
        if self._client is None:
            self._client = redis.from_url(settings.REDIS_URL, decode_responses=True)
        return self._client

    @staticmethod
    def _channel(analysis_id: str) -> str:
        return f"analysis:{analysis_id}:status"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def publish(self, analysis_id: str, event: dict) -> None:
        """Publish *event* as JSON to the analysis status channel.

        Args:
            analysis_id: UUID string identifying the analysis.
            event: Arbitrary dict that will be serialised to JSON.
        """
        channel = self._channel(analysis_id)
        payload = json.dumps(event, default=str)
        try:
            self._redis.publish(channel, payload)
        except redis.RedisError:
            logger.exception(
                "Failed to publish event to channel %s: %s", channel, payload
            )

    def publish_dimension_start(self, analysis_id: str, dimension: str) -> None:
        """Notify that a dimension analysis has started.

        Args:
            analysis_id: UUID string identifying the analysis.
            dimension: Name of the dimension (e.g. ``"posture"``, ``"speech"``).
        """
        self.publish(
            analysis_id,
            {
                "status": "processing",
                "dimension": dimension,
                "event": "dimension_start",
            },
        )

    def publish_dimension_complete(
        self,
        analysis_id: str,
        dimension: str,
        score: int | None,
    ) -> None:
        """Notify that a dimension analysis has completed.

        Args:
            analysis_id: UUID string identifying the analysis.
            dimension: Name of the dimension.
            score: The computed score (0–100), or ``None`` if the dimension
                was omitted (e.g. audio quality too low).
        """
        self.publish(
            analysis_id,
            {
                "status": "processing",
                "dimension": dimension,
                "event": "dimension_complete",
                "score": score,
            },
        )

    def publish_analysis_complete(
        self, analysis_id: str, overall_score: int
    ) -> None:
        """Notify that the full analysis pipeline has completed successfully.

        Sending this event causes the WebSocket endpoint to close the
        connection.

        Args:
            analysis_id: UUID string identifying the analysis.
            overall_score: The weighted average score across all available
                dimensions (0–100).
        """
        self.publish(
            analysis_id,
            {
                "status": "completed",
                "event": "analysis_complete",
                "overall_score": overall_score,
            },
        )

    def publish_analysis_failed(self, analysis_id: str, error: str) -> None:
        """Notify that the analysis pipeline has failed.

        Sending this event causes the WebSocket endpoint to close the
        connection.

        Args:
            analysis_id: UUID string identifying the analysis.
            error: Human-readable description of the failure reason.
        """
        self.publish(
            analysis_id,
            {
                "status": "failed",
                "event": "analysis_failed",
                "error": error,
            },
        )
