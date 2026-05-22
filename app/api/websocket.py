"""WebSocket endpoint for real-time analysis status updates.

Provides a WebSocket connection that streams analysis progress events
to authenticated clients via Redis Pub/Sub.

Requirements: 1.7, 1.8, 6.5, 8.5
"""

from __future__ import annotations

import json
import logging

import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from jose import JWTError, jwt

from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websocket"])

# WebSocket close codes
_WS_CLOSE_POLICY_VIOLATION = 4001  # invalid / missing JWT


def _validate_token(token: str) -> bool:
    """Return True if *token* is a valid, non-expired JWT with a 'sub' claim."""
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        return payload.get("sub") is not None
    except JWTError:
        return False


@router.websocket("/ws/analyses/{analysis_id}/status")
async def analysis_status_ws(
    websocket: WebSocket,
    analysis_id: str,
    token: str | None = None,
) -> None:
    """Stream real-time status events for a running analysis.

    Authentication:
        Pass the JWT as the ``token`` query parameter, e.g.::

            ws://host/ws/analyses/{id}/status?token=<jwt>

        The connection is closed with code **4001** if the token is absent
        or invalid.

    Events:
        Each message is a JSON object published by the workers to the Redis
        channel ``analysis:{analysis_id}:status``.  The connection is closed
        automatically when an event with ``status`` equal to ``"completed"``
        or ``"failed"`` is received.

    Requirements: 1.7, 1.8, 6.5, 8.5
    """
    # ------------------------------------------------------------------
    # 1. Validate JWT before accepting the connection
    # ------------------------------------------------------------------
    if not token or not _validate_token(token):
        await websocket.close(code=_WS_CLOSE_POLICY_VIOLATION)
        return

    await websocket.accept()

    channel = f"analysis:{analysis_id}:status"

    # ------------------------------------------------------------------
    # 2. Subscribe to Redis Pub/Sub channel
    # ------------------------------------------------------------------
    redis_client: aioredis.Redis = aioredis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
    )
    pubsub = redis_client.pubsub()

    try:
        await pubsub.subscribe(channel)

        async for raw_message in pubsub.listen():
            # redis.asyncio yields control/subscribe confirmation messages
            # before actual data messages; skip them.
            if raw_message["type"] != "message":
                continue

            data_str: str = raw_message["data"]

            # Forward the raw JSON string to the WebSocket client
            try:
                await websocket.send_text(data_str)
            except WebSocketDisconnect:
                logger.info(
                    "WebSocket client disconnected for analysis %s", analysis_id
                )
                break

            # Close connection when the analysis reaches a terminal state
            try:
                event = json.loads(data_str)
            except json.JSONDecodeError:
                logger.warning(
                    "Received non-JSON message on channel %s: %s",
                    channel,
                    data_str,
                )
                continue

            if event.get("status") in ("completed", "failed"):
                await websocket.close()
                break

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected for analysis %s", analysis_id)
    finally:
        await pubsub.unsubscribe(channel)
        await pubsub.aclose()
        await redis_client.aclose()
