"""Peer agent configuration drift state

Revision ID: 0003_drift
Revises: 0002_cert_renewal
Create Date: 2026-12-30 19:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0003_drift"
down_revision = "0002_cert_renewal"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "nodes",
        sa.Column(
            "drift_detected",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "nodes",
        sa.Column("drift_files", sa.JSON(), nullable=True),
    )
    op.add_column(
        "nodes",
        sa.Column(
            "last_drift_at", sa.DateTime(timezone=True), nullable=True
        ),
    )


def downgrade():
    op.drop_column("nodes", "last_drift_at")
    op.drop_column("nodes", "drift_files")
    op.drop_column("nodes", "drift_detected")
