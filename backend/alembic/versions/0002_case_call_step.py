"""add cases.call_step for the guided voice call

Revision ID: 0002_case_call_step
Revises: 0001_initial_schema
"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa

revision: str = "0002_case_call_step"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_column() -> bool:
    # The app's start-up (init_db) may already have added it. Offline (--sql) mode has no database to look at.
    if context.is_offline_mode():
        return False
    return any(c["name"] == "call_step" for c in sa.inspect(op.get_bind()).get_columns("cases"))


def upgrade() -> None:
    if not _has_column():
        op.add_column("cases", sa.Column("call_step", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("cases", "call_step")
