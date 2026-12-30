"""Persist certificate blocklist after permanent peer deletion

Revision ID: 0007_peer_blocklist
Revises: 0006_totp
Create Date: 2026-12-30 23:30:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0007_peer_blocklist"
down_revision = "0006_totp"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "peer_cert_blocklist",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "network_id",
            sa.Integer(),
            sa.ForeignKey("networks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "network_id",
            "fingerprint",
            name="uq_peer_cert_blocklist_network_fingerprint",
        ),
    )
    op.create_index(
        "ix_peer_cert_blocklist_network_id",
        "peer_cert_blocklist",
        ["network_id"],
    )


def downgrade():
    op.drop_index(
        "ix_peer_cert_blocklist_network_id",
        table_name="peer_cert_blocklist",
    )
    op.drop_table("peer_cert_blocklist")
