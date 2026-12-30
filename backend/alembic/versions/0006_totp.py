"""User TOTP secrets and recovery codes

Revision ID: 0006_totp
Revises: 0005_rbac
Create Date: 2026-12-30 22:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0006_totp"
down_revision = "0005_rbac"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "user_totp",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("secret_encrypted", sa.Text(), nullable=False),
        sa.Column(
            "confirmed_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("user_id", name="uq_user_totp_user_id"),
    )
    op.create_index("ix_user_totp_user_id", "user_totp", ["user_id"])
    op.create_table(
        "user_recovery_codes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code_hash", sa.String(), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "user_id", "code_hash", name="uq_user_recovery_codes_user_hash"
        ),
    )
    op.create_index(
        "ix_user_recovery_codes_user_id",
        "user_recovery_codes",
        ["user_id"],
    )


def downgrade():
    op.drop_index(
        "ix_user_recovery_codes_user_id", table_name="user_recovery_codes"
    )
    op.drop_table("user_recovery_codes")
    op.drop_index("ix_user_totp_user_id", table_name="user_totp")
    op.drop_table("user_totp")
