"""Initial schema — creates users, analyses and reports tables.

Revision ID: 0001
Revises:
Create Date: 2024-01-01 00:00:00.000000

Requirements: 7.1, 7.6
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── users ─────────────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "email",
            sa.String(320),
            nullable=False,
        ),
        sa.Column(
            "hashed_password",
            sa.String(255),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "deletion_requested_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # ── analyses ──────────────────────────────────────────────────────────────
    op.create_table(
        "analyses",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "media_type",
            sa.Enum("video", "audio", name="media_type_enum"),
            nullable=False,
        ),
        sa.Column(
            "original_filename",
            sa.String(512),
            nullable=False,
        ),
        sa.Column(
            "storage_key",
            sa.String(1024),
            nullable=False,
        ),
        sa.Column(
            "topic",
            sa.Text(),
            nullable=True,
        ),
        sa.Column(
            "duration_seconds",
            sa.Float(),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "processing",
                "completed",
                "failed",
                name="analysis_status_enum",
            ),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "completed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "error_message",
            sa.Text(),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_analyses_user_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analyses_user_id", "analyses", ["user_id"])
    op.create_index("ix_analyses_status", "analyses", ["status"])
    op.create_index("ix_analyses_created_at", "analyses", ["created_at"])

    # ── reports ───────────────────────────────────────────────────────────────
    op.create_table(
        "reports",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "analysis_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        # Aggregate scores
        sa.Column("overall_score", sa.Integer(), nullable=False),
        sa.Column("posture_score", sa.Integer(), nullable=True),
        sa.Column("speech_score", sa.Integer(), nullable=True),
        sa.Column("language_score", sa.Integer(), nullable=True),
        sa.Column("content_score", sa.Integer(), nullable=True),
        # JSON payloads
        sa.Column("executive_summary", postgresql.JSON(astext_type=sa.Text()), nullable=False),
        sa.Column("posture_result", postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column("speech_result", postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column("language_result", postgresql.JSON(astext_type=sa.Text()), nullable=True),
        sa.Column("content_result", postgresql.JSON(astext_type=sa.Text()), nullable=True),
        # Text fields
        sa.Column("transcription", sa.Text(), nullable=True),
        sa.Column(
            "omitted_dimensions",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        # Timestamps
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["analyses.id"],
            name="fk_reports_analysis_id",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("analysis_id", name="uq_reports_analysis_id"),
    )
    op.create_index("ix_reports_analysis_id", "reports", ["analysis_id"])


def downgrade() -> None:
    # Drop tables in reverse dependency order
    op.drop_index("ix_reports_analysis_id", table_name="reports")
    op.drop_table("reports")

    op.drop_index("ix_analyses_created_at", table_name="analyses")
    op.drop_index("ix_analyses_status", table_name="analyses")
    op.drop_index("ix_analyses_user_id", table_name="analyses")
    op.drop_table("analyses")

    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")

    # Drop enum types
    sa.Enum(name="analysis_status_enum").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="media_type_enum").drop(op.get_bind(), checkfirst=True)