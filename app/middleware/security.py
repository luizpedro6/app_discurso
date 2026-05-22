"""Security middleware — ownership enforcement for analysis routes.

Intercepts requests to ``/analyses/{id}`` and ``/analyses/{id}/report/*``
and verifies that the authenticated user owns the requested analysis.
Unauthorized access attempts are blocked with HTTP 403, logged as security
events, and trigger an e-mail notification to the affected user (Req. 8.6).

Requirements: 8.3, 8.5, 8.6
"""

from __future__ import annotations

import asyncio
import logging
import re
import smtplib
import uuid
from email.mime.text import MIMEText

from fastapi import Request, Response
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.analysis import Analysis
from app.models.user import User

logger = logging.getLogger(__name__)

# Matches:
#   /analyses/<uuid>
#   /analyses/<uuid>/report/pdf
#   /analyses/<uuid>/report/json
#   /analyses/<uuid>/status  (WebSocket upgrade path)
_ANALYSIS_ROUTE_RE = re.compile(
    r"^/analyses/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})(/.*)?$"
)


def _extract_user_id(request: Request) -> uuid.UUID | None:
    """Extract and validate the JWT from the Authorization header.

    Returns the ``user_id`` (UUID) encoded in the ``sub`` claim, or
    ``None`` if the token is absent, malformed, or expired.
    """
    auth_header: str | None = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return None

    token = auth_header.removeprefix("Bearer ").strip()
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        sub: str | None = payload.get("sub")
        if sub is None:
            return None
        return uuid.UUID(sub)
    except (JWTError, ValueError):
        return None


async def _notify_owner_by_email(owner_email: str, attacker_id: uuid.UUID, analysis_id: uuid.UUID) -> None:
    """Send a security notification e-mail to the analysis owner.

    Runs in a background task so it never blocks the HTTP response.
    Failures are logged but do not propagate (Requirement 8.6).

    Args:
        owner_email: E-mail address of the analysis owner.
        attacker_id: UUID of the user who attempted unauthorized access.
        analysis_id: UUID of the analysis that was targeted.
    """
    try:
        body = (
            f"Olá,\n\n"
            f"Detectamos uma tentativa de acesso não autorizado à sua análise "
            f"(ID: {analysis_id}).\n\n"
            f"Se você não reconhece esta atividade, recomendamos que altere sua "
            f"senha imediatamente.\n\n"
            f"Equipe Presentation AI Analyzer"
        )
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = "[Alerta de Segurança] Tentativa de acesso não autorizado"
        msg["From"] = settings.EMAIL_FROM
        msg["To"] = owner_email

        # Run blocking SMTP call in a thread pool to avoid blocking the event loop
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _send_smtp, msg, owner_email)

        logger.info(
            "SECURITY: notification e-mail sent to owner=%s for analysis_id=%s",
            owner_email,
            analysis_id,
        )
    except Exception:  # noqa: BLE001
        logger.exception(
            "SECURITY: failed to send notification e-mail to owner=%s for analysis_id=%s",
            owner_email,
            analysis_id,
        )


def _send_smtp(msg: MIMEText, recipient: str) -> None:
    """Send *msg* via SMTP (blocking — intended for thread pool execution)."""
    with smtplib.SMTP(settings.EMAIL_HOST, settings.EMAIL_PORT) as smtp:
        smtp.sendmail(settings.EMAIL_FROM, [recipient], msg.as_string())


class OwnershipMiddleware(BaseHTTPMiddleware):
    """FastAPI/Starlette middleware that enforces analysis ownership.

    For every request whose path matches ``/analyses/{id}`` or
    ``/analyses/{id}/report/*``:

    1. Extracts the ``user_id`` from the Bearer JWT.
    2. Loads the ``Analysis`` record from the database.
    3. Compares ``analysis.user_id`` with the authenticated user's id.
    4. If they differ:
       - Returns HTTP 403.
       - Logs a ``WARNING`` security event (Requirement 8.6).
       - Schedules an e-mail notification to the affected user (Req. 8.6).

    Requests that do not match the pattern are passed through unchanged.
    Requests with no/invalid JWT are also passed through — authentication
    itself is handled by the ``get_current_user`` dependency in each route
    handler; this middleware only adds the ownership layer on top.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        match = _ANALYSIS_ROUTE_RE.match(request.url.path)
        if match is None:
            # Not an analysis-specific route — skip ownership check
            return await call_next(request)

        raw_analysis_id = match.group(1)
        try:
            analysis_id = uuid.UUID(raw_analysis_id)
        except ValueError:
            # Malformed UUID — let the route handler return 422/404
            return await call_next(request)

        user_id = _extract_user_id(request)
        if user_id is None:
            # No valid JWT — let the route handler return 401
            return await call_next(request)

        # Perform ownership check against the database
        async with AsyncSessionLocal() as session:
            analysis = await _fetch_analysis(session, analysis_id)
            owner: User | None = None
            if analysis is not None and analysis.user_id != user_id:
                owner = await _fetch_user(session, analysis.user_id)

        if analysis is None:
            # Analysis not found — let the route handler return 404
            return await call_next(request)

        if analysis.user_id != user_id:
            logger.warning(
                "SECURITY: unauthorized access attempt — "
                "user_id=%s tried to access analysis_id=%s (owner=%s) path=%s",
                user_id,
                analysis_id,
                analysis.user_id,
                request.url.path,
            )

            # Notify the owner asynchronously (Requirement 8.6)
            if owner is not None:
                asyncio.ensure_future(
                    _notify_owner_by_email(owner.email, user_id, analysis_id)
                )

            return JSONResponse(
                status_code=403,
                content={
                    "detail": (
                        "Acesso negado: esta análise pertence a outro usuário."
                    )
                },
            )

        return await call_next(request)


async def _fetch_analysis(
    session: AsyncSession, analysis_id: uuid.UUID
) -> Analysis | None:
    """Return the ``Analysis`` with the given id, or ``None`` if not found."""
    result = await session.execute(
        select(Analysis).where(Analysis.id == analysis_id)
    )
    return result.scalar_one_or_none()


async def _fetch_user(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    """Return the ``User`` with the given id, or ``None`` if not found."""
    result = await session.execute(
        select(User).where(User.id == user_id)
    )
    return result.scalar_one_or_none()
