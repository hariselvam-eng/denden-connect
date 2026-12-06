
"""add message idempotency

Revision ID: 42eed6a177b1
Revises: d928aa260f0a
Create Date: 2026-12-03 16:24:34.170843
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "42eed6a177b1"
down_revision: Union[str, Sequence[str], None] = "d928aa260f0a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add nullable first so existing messages remain valid.
    op.add_column(
        "messages",
        sa.Column(
            "client_message_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )

    # Backfill every existing row with a unique UUID.
    op.execute(
        sa.text(
            """
            UPDATE messages
            SET client_message_id = gen_random_uuid()
            WHERE client_message_id IS NULL
            """
        )
    )

    # Enforce required idempotency key.
    op.alter_column(
        "messages",
        "client_message_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )

    # Prevent duplicate logical messages from the same sender
    # in the same conversation.
    op.create_unique_constraint(
        "uq_message_idempotency",
        "messages",
        ["conversation_id", "sender_id", "client_message_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_message_idempotency",
        "messages",
        type_="unique",
    )

    op.drop_column("messages", "client_message_id")
