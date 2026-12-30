"""Peer certificate renewal schedule

Revision ID: 0002_cert_renewal
Revises: 0001_initial_schema
Create Date: 2026-12-30 18:00:00
"""

from datetime import datetime, timedelta, timezone

from alembic import op
import sqlalchemy as sa


revision = "0002_cert_renewal"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "nodes",
        sa.Column("cert_renew_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_nodes_cert_renew_at", "nodes", ["cert_renew_at"], unique=False
    )

    bind = op.get_bind()
    ttl_days = 365
    row = bind.execute(
        sa.text("SELECT peer_cert_valid_days FROM system_settings LIMIT 1")
    ).fetchone()
    if row and row[0]:
        ttl_days = int(row[0])
    rows = bind.execute(
        sa.text(
            "SELECT id, valid_until FROM nodes "
            "WHERE valid_until IS NOT NULL AND cert IS NOT NULL"
        )
    ).fetchall()
    for peer_id, valid_until in rows:
        if valid_until.tzinfo is None:
            valid_until = valid_until.replace(tzinfo=timezone.utc)
        renew_at = valid_until - timedelta(days=ttl_days / 3)
        bind.execute(
            sa.text(
                "UPDATE nodes SET cert_renew_at = :renew_at WHERE id = :id"
            ),
            {"renew_at": renew_at, "id": peer_id},
        )


def downgrade():
    op.drop_index("ix_nodes_cert_renew_at", table_name="nodes")
    op.drop_column("nodes", "cert_renew_at")
