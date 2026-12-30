"""RBAC roles, network permissions and invitations

Revision ID: 0005_rbac
Revises: 0004_reachability
Create Date: 2026-12-30 21:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0005_rbac"
down_revision = "0004_reachability"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column(
            "role",
            sa.String(length=32),
            nullable=False,
            server_default="viewer",
        ),
    )
    op.execute("UPDATE users SET role = 'system_admin' WHERE is_admin IS TRUE")
    op.create_table(
        "user_network_permissions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "network_id",
            sa.Integer(),
            sa.ForeignKey("networks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "user_id", "network_id", name="uq_user_network_permissions"
        ),
    )
    op.create_index(
        "ix_user_network_permissions_user_id",
        "user_network_permissions",
        ["user_id"],
    )
    op.create_index(
        "ix_user_network_permissions_network_id",
        "user_network_permissions",
        ["network_id"],
    )
    op.create_table(
        "invitations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column(
            "role",
            sa.String(length=32),
            nullable=False,
            server_default="viewer",
        ),
        sa.Column("network_ids", sa.JSON(), nullable=False),
        sa.Column(
            "created_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "used_by_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "expires_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("token_hash", name="uq_invitations_token_hash"),
    )


def downgrade():
    op.drop_table("invitations")
    op.drop_index(
        "ix_user_network_permissions_network_id",
        table_name="user_network_permissions",
    )
    op.drop_index(
        "ix_user_network_permissions_user_id",
        table_name="user_network_permissions",
    )
    op.drop_table("user_network_permissions")
    op.drop_column("users", "role")
