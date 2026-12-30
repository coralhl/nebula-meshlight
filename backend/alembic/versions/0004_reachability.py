"""Peer presence and lighthouse reachability

Revision ID: 0004_reachability
Revises: 0003_drift
Create Date: 2026-12-30 20:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0004_reachability"
down_revision = "0003_drift"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "nodes",
        sa.Column("checkin_interval_seconds", sa.Integer(), nullable=True),
    )
    op.add_column(
        "nodes",
        sa.Column("lighthouse_reachable", sa.Boolean(), nullable=True),
    )
    op.add_column(
        "nodes",
        sa.Column(
            "lighthouse_checked_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade():
    op.drop_column("nodes", "lighthouse_checked_at")
    op.drop_column("nodes", "lighthouse_reachable")
    op.drop_column("nodes", "checkin_interval_seconds")
