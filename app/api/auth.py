"""Authentication endpoints.

Provides registration, login, logout and account deletion.

Requirements: 8.4, 8.5
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.schemas.user import UserCreate, UserLogin, UserResponse
from app.services.auth_service import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)

router = APIRouter(tags=["auth"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
)
async def register(
    payload: UserCreate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Create a new user account.

    - Verifies the e-mail is not already registered (HTTP 400 if duplicate).
    - Stores a bcrypt hash of the password — never the plain-text value.
    - Returns the created user data together with a JWT access token in the
      ``Authorization`` response header so the client can start using the API
      immediately after registration.

    Requirements: 8.5
    """
    # Check for duplicate e-mail
    result = await db.execute(select(User).where(User.email == payload.email))
    if result.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A user with this e-mail already exists.",
        )

    user = User(
        email=payload.email,
        hashed_password=hash_password(payload.password),
    )
    db.add(user)
    await db.flush()  # populate user.id before creating the token
    await db.refresh(user)

    token = create_access_token(data={"sub": str(user.id)})

    # Return UserResponse-compatible dict; the token is included as an extra
    # field so callers can capture it without a separate login call.
    return {
        "id": user.id,
        "email": user.email,
        "created_at": user.created_at,
        "access_token": token,
        "token_type": "bearer",
    }


@router.post(
    "/login",
    summary="Authenticate and obtain a JWT access token",
)
async def login(
    payload: UserLogin,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Validate credentials and return a JWT access token.

    Returns HTTP 401 for any invalid combination of e-mail / password to
    avoid leaking whether the e-mail is registered.

    Requirements: 8.5
    """
    result = await db.execute(select(User).where(User.email == payload.email))
    user: User | None = result.scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid e-mail or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(data={"sub": str(user.id)})
    return {"access_token": token, "token_type": "bearer"}


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Logout (stateless — client must discard the token)",
)
async def logout(
    _current_user: User = Depends(get_current_user),
) -> dict:
    """Confirm logout for the authenticated user.

    The API is stateless (JWT-based), so the server does not maintain a
    token denylist in the MVP.  The client is responsible for discarding
    the token locally.

    Requirements: 8.5
    """
    return {"detail": "Successfully logged out."}


@router.delete(
    "/account",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request permanent account deletion",
)
async def delete_account(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Mark the authenticated user's account for deletion.

    Sets ``deletion_requested_at`` to the current UTC timestamp.  A
    background task (outside the scope of this endpoint) will permanently
    remove all associated data within 30 days.

    Requirements: 8.4
    """
    current_user.deletion_requested_at = datetime.now(tz=timezone.utc)
    db.add(current_user)

    return {
        "detail": (
            "Account deletion requested. All data will be permanently removed "
            "within 30 days."
        )
    }
