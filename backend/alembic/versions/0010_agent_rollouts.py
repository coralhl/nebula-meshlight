"""Signed agent releases and staged rollouts

Revision ID: 0010_agent_rollouts
Revises: 0009_api_tokens
Create Date: 2026-12-31 02:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0010_agent_rollouts"
down_revision = "0009_api_tokens"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "agent_releases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("manifest", sa.Text(), nullable=False),
        sa.Column("signature", sa.Text(), nullable=False),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "created_by_id",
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
        sa.UniqueConstraint("version", name="uq_agent_releases_version"),
    )
    op.create_table(
        "agent_rollouts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "release_id",
            sa.Integer(),
            sa.ForeignKey("agent_releases.id"),
            nullable=False,
        ),
        sa.Column(
            "previous_release_id",
            sa.Integer(),
            sa.ForeignKey("agent_releases.id"),
            nullable=True,
        ),
        sa.Column(
            "network_id",
            sa.Integer(),
            sa.ForeignKey("networks.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "group_id",
            sa.Integer(),
            sa.ForeignKey("groups.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("canary_percent", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("pause_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_by_id",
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
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_agent_rollouts_release_id", "agent_rollouts", ["release_id"])
    op.create_index("ix_agent_rollouts_network_id", "agent_rollouts", ["network_id"])
    op.create_index("ix_agent_rollouts_status", "agent_rollouts", ["status"])
    op.create_table(
        "agent_rollout_targets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "rollout_id",
            sa.Integer(),
            sa.ForeignKey("agent_rollouts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "peer_id",
            sa.Integer(),
            sa.ForeignKey("nodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("state", sa.String(length=16), nullable=False, server_default="pending"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "rollout_id",
            "peer_id",
            name="uq_agent_rollout_targets_rollout_peer",
        ),
    )
    op.create_index(
        "ix_agent_rollout_targets_rollout_id",
        "agent_rollout_targets",
        ["rollout_id"],
    )
    op.create_index(
        "ix_agent_rollout_targets_peer_id",
        "agent_rollout_targets",
        ["peer_id"],
    )


def downgrade():
    op.drop_index("ix_agent_rollout_targets_peer_id", table_name="agent_rollout_targets")
    op.drop_index("ix_agent_rollout_targets_rollout_id", table_name="agent_rollout_targets")
    op.drop_table("agent_rollout_targets")
    op.drop_index("ix_agent_rollouts_status", table_name="agent_rollouts")
    op.drop_index("ix_agent_rollouts_network_id", table_name="agent_rollouts")
    op.drop_index("ix_agent_rollouts_release_id", table_name="agent_rollouts")
    op.drop_table("agent_rollouts")
    op.drop_table("agent_releases")
