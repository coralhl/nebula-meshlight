"""Initial Nebula Meshlight schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-30 00:00:00
"""

from alembic import op
from app.database import Base
from app import models  # noqa: F401 - ensure all ORM models are registered


revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(bind=op.get_bind())


def downgrade():
    Base.metadata.drop_all(bind=op.get_bind())
