
from uuid import UUID

from sqlalchemy import and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message import Message
from app.models.conversation_participant import ConversationParticipant



async def is_conversation_member(
    session: AsyncSession,
    conversation_id: UUID,
    user_id: UUID,
) -> bool:
    statement = select(ConversationParticipant).where(
        ConversationParticipant.conversation_id == conversation_id,
        ConversationParticipant.user_id == user_id,
        ConversationParticipant.removed_at.is_(None),
    )

    result = await session.execute(statement)
    return result.scalar_one_or_none() is not None

async def get_membership_for_history(
    session: AsyncSession,
    conversation_id: UUID,
    user_id: UUID,
) -> ConversationParticipant | None:
    statement = select(ConversationParticipant).where(
        ConversationParticipant.conversation_id == conversation_id,
        ConversationParticipant.user_id == user_id,
    )
    result = await session.execute(statement)
    return result.scalar_one_or_none()


async def create_message(
    session: AsyncSession,
    conversation_id: UUID,
    sender_id: UUID,
    client_message_id: UUID,
    content: str,
    reply_to_message_id: UUID | None = None,
    forwarded_from_message_id: UUID | None = None,
    forwarded_from_sender_id: UUID | None = None,
) -> tuple[Message, bool]:
    """
    Atomically create a message using its client idempotency key.

    Returns:
        (message, created)
        created=True  -> newly inserted message
        created=False -> existing message was returned for a retry

    A reused key with different content raises ValueError.
    """

    statement = (
        pg_insert(Message)
        .values(
            conversation_id=conversation_id,
            sender_id=sender_id,
            client_message_id=client_message_id,
            content=content,
            reply_to_message_id=reply_to_message_id,
            forwarded_from_message_id=forwarded_from_message_id,
            forwarded_from_sender_id=forwarded_from_sender_id,
            message_type="text",
        )
        .on_conflict_do_nothing(
            constraint="uq_message_idempotency"
        )
        .returning(Message.id)
    )

    result = await session.execute(statement)
    inserted_id = result.scalar_one_or_none()

    if inserted_id is not None:
        message_result = await session.execute(
            select(Message).where(Message.id == inserted_id)
        )
        message = message_result.scalar_one()
        await session.refresh(message)
        return message, True

    # The unique key already exists: fetch the original message.
    existing_statement = select(Message).where(
        Message.conversation_id == conversation_id,
        Message.sender_id == sender_id,
        Message.client_message_id == client_message_id,
    )

    existing_result = await session.execute(existing_statement)
    existing_message = existing_result.scalar_one_or_none()

    if existing_message is None:
        raise RuntimeError(
            "Idempotency conflict occurred, but existing message was not found"
        )

    # Do not silently accept reuse of a key for a different payload.
    if (
        existing_message.content != content
        or existing_message.reply_to_message_id != reply_to_message_id
        or existing_message.forwarded_from_message_id != forwarded_from_message_id
        or existing_message.forwarded_from_sender_id != forwarded_from_sender_id
    ):
        raise ValueError(
            "Idempotency key was already used with different message content"
        )

    return existing_message, False



async def get_message_page(
    session: AsyncSession,
    conversation_id: UUID,
    user_id: UUID,
    limit: int,
    before_id: UUID | None = None,
) -> tuple[list[Message], bool]:

    membership = await get_membership_for_history(
        session,
        conversation_id,
        user_id,
    )

    if membership is None:
        raise PermissionError("Conversation access denied")

    statement = select(Message).where(
        Message.conversation_id == conversation_id,
        Message.deleted_at.is_(None),
        Message.created_at >= membership.joined_at,
    )

    if membership.removed_at is not None:
        statement = statement.where(
            Message.created_at <= membership.removed_at,
        )

    if before_id is not None:
        cursor_statement = select(Message).where(
            Message.id == before_id,
            Message.conversation_id == conversation_id,
            Message.created_at >= membership.joined_at,
        )

        if membership.removed_at is not None:
            cursor_statement = cursor_statement.where(
                Message.created_at <= membership.removed_at,
            )

        cursor_result = await session.execute(cursor_statement)
        cursor_message = cursor_result.scalar_one_or_none()

        if cursor_message is None:
            raise ValueError("Invalid message cursor")

        statement = statement.where(
            or_(
                Message.created_at < cursor_message.created_at,
                and_(
                    Message.created_at == cursor_message.created_at,
                    Message.id < cursor_message.id,
                ),
            )
        )

    statement = (
        statement
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(limit + 1)
    )

    result = await session.execute(statement)
    messages = list(result.scalars().all())

    has_more = len(messages) > limit
    messages = messages[:limit]
    messages.reverse()

    return messages, has_more


async def get_messages_after(
    session: AsyncSession,
    conversation_id: UUID,
    user_id: UUID,
    after_id: UUID,
    limit: int = 100,
) -> tuple[list[Message], bool]:
    """
    Fetch messages chronologically after a known message cursor.
    Active membership is required.
    """

    is_active_member = await is_conversation_member(
        session,
        conversation_id,
        user_id,
    )

    if not is_active_member:
        raise PermissionError("Active conversation membership required")

    cursor_statement = select(Message).where(
        Message.id == after_id,
        Message.conversation_id == conversation_id,
    )

    cursor_result = await session.execute(cursor_statement)
    cursor_message = cursor_result.scalar_one_or_none()

    if cursor_message is None:
        raise ValueError("Invalid message synchronization cursor")

    statement = (
        select(Message)
        .where(
            Message.conversation_id == conversation_id,
            Message.deleted_at.is_(None),
            or_(
                Message.created_at > cursor_message.created_at,
                and_(
                    Message.created_at == cursor_message.created_at,
                    Message.id > cursor_message.id,
                ),
            ),
        )
        .order_by(Message.created_at.asc(), Message.id.asc())
        .limit(limit + 1)
    )

    result = await session.execute(statement)
    messages = list(result.scalars().all())

    has_more = len(messages) > limit
    messages = messages[:limit]

    return messages, has_more

async def get_message(
    session: AsyncSession,
    conversation_id: UUID,
    message_id: UUID,
) -> Message | None:
    result = await session.execute(
        select(Message).where(
            Message.id == message_id,
            Message.conversation_id == conversation_id,
        )
    )
    return result.scalar_one_or_none()


async def edit_message(
    session: AsyncSession,
    conversation_id: UUID,
    message_id: UUID,
    sender_id: UUID,
    content: str,
) -> Message | None:
    from sqlalchemy import func

    statement = (
        update(Message)
        .where(
            Message.id == message_id,
            Message.conversation_id == conversation_id,
            Message.sender_id == sender_id,
            Message.deleted_at.is_(None),
        )
        .values(
            content=content,
            edited_at=func.now(),
        )
        .returning(Message.id)
    )

    result = await session.execute(statement)
    updated_id = result.scalar_one_or_none()

    if updated_id is None:
        return None

    return await get_message(session, conversation_id, updated_id)


async def soft_delete_message(
    session: AsyncSession,
    conversation_id: UUID,
    message_id: UUID,
    sender_id: UUID,
) -> Message | None:
    from sqlalchemy import func

    statement = (
        update(Message)
        .where(
            Message.id == message_id,
            Message.conversation_id == conversation_id,
            Message.sender_id == sender_id,
            Message.deleted_at.is_(None),
        )
        .values(deleted_at=func.now())
        .returning(Message.id)
    )

    result = await session.execute(statement)
    deleted_id = result.scalar_one_or_none()

    if deleted_id is None:
        return None

    return await get_message(session, conversation_id, deleted_id)