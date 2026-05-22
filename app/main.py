"""FastAPI application entry point.

Creates the ``app`` instance, registers middleware and all API routers.
"""

from fastapi import FastAPI

from app.api.analyses import router as analyses_router
from app.api.auth import router as auth_router
from app.api.websocket import router as websocket_router
from app.middleware.security import OwnershipMiddleware

app = FastAPI(
    title="Presentation AI Analyzer",
    description=(
        "API for analysing presentations and speeches using AI. "
        "Provides feedback on posture, speech, language and content."
    ),
    version="0.1.0",
)

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

# Ownership middleware must be added before routers so it intercepts every
# request to /analyses/{id} and /analyses/{id}/report/* routes.
app.add_middleware(OwnershipMiddleware)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

app.include_router(auth_router, prefix="/auth")
app.include_router(analyses_router, prefix="/analyses")
app.include_router(websocket_router)  # WebSocket routes have their own full paths
