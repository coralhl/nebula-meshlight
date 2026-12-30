"""Agent OS, architecture and kernel reporting

Revision ID: 0008_agent_os
Revises: 0007_peer_blocklist
Create Date: 2026-12-31 00:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0008_agent_os"
down_revision = "0007_peer_blocklist"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("nodes", sa.Column("os", sa.String(length=16), nullable=True))
    op.add_column("nodes", sa.Column("arch", sa.String(length=32), nullable=True))
    op.add_column(
        "nodes", sa.Column("os_version", sa.String(length=128), nullable=True)
    )
    op.add_column(
        "nodes",
        sa.Column("kernel_version", sa.String(length=128), nullable=True),
    )


def downgrade():
    op.drop_column("nodes", "kernel_version")
    op.drop_column("nodes", "os_version")
    op.drop_column("nodes", "arch")
    op.drop_column("nodes", "os")
