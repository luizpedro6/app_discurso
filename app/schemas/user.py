"""Pydantic schemas for User request/response."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class UserCreate(BaseModel):
    """Schema for user registration request."""

    email: EmailStr = Field(..., description="User's email address (must be unique)")
    password: str = Field(
        ...,
        min_length=8,
        description="User's password (minimum 8 characters)",
    )


class UserLogin(BaseModel):
    """Schema for user login request."""

    email: EmailStr = Field(..., description="User's email address")
    password: str = Field(..., description="User's password")


class UserResponse(BaseModel):
    """Schema for user data response.

    Requirements: 6.1, 6.2, 6.3
    """

    id: UUID
    email: EmailStr
    created_at: datetime

    model_config = {"from_attributes": True}


class UserPublic(BaseModel):
    """Public user information (no sensitive data)."""

    id: UUID
    email: EmailStr
    created_at: datetime

    model_config = {"from_attributes": True}
