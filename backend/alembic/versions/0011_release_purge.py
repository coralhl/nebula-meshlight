"""Soft-purge downloaded agent releases while preserving rollout history

Revision ID: 0011_release_purge
Revises: 0010_agent_rollouts
Create Date: 2027-01-01 21:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0011_release_purge"
down_revision = "0010_agent_rollouts"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "agent_releases",
        sa.Column("purged_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_column("agent_releases", "purged_at")
