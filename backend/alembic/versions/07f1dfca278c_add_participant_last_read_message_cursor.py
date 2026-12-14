
"""add participant last read message cursor

Revision ID: 07f1dfca278c
Revises: 00cded2a8e22
Create Date: 2026-12-14 19:57:44.213491

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '07f1dfca278c'
down_revision: Union[str, Sequence[str], None] = '00cded2a8e22'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "conversation_participants",
        sa.Column(
            "last_read_message_id",
            sa.Uuid(),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column(
        "conversation_participants",
        "last_read_message_id",
    )
