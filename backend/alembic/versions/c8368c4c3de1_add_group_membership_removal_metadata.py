
"""add group membership removal metadata

Revision ID: c8368c4c3de1
Revises: 07f1dfca278c
Create Date: 2026-12-17 21:57:06.373599

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c8368c4c3de1'
down_revision: Union[str, Sequence[str], None] = '07f1dfca278c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "conversation_participants",
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "conversation_participants",
        sa.Column(
            "removed_by",
            sa.Uuid(),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_conversation_participants_removed_by_users",
        "conversation_participants",
        "users",
        ["removed_by"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_conversation_participants_removed_by_users",
        "conversation_participants",
        type_="foreignkey",
    )
    op.drop_column("conversation_participants", "removed_by")
    op.drop_column("conversation_participants", "removed_at")