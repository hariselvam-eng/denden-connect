from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import ConversationParticipant, Message


PASSWORD = "StrongPassword123!"


async def create_user(client, username: str):
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": PASSWORD,
        },
    )

    assert response.status_code == 201, response.text

    data = response.json()
    return {
        "id": data["user"]["id"],
        "token": data["tokens"]["access_token"],
    }


def auth(user):
    return {"Authorization": f"Bearer {user['token']}"}


async def create_group(client, admin, member):
    response = await client.post(
        "/api/v1/conversations/group",
        headers=auth(admin),
        json={
            "title": "Removed Member Test Group",
            "participant_ids": [member["id"]],
        },
    )

    assert response.status_code == 201, response.text
    return response.json()["id"]


async def send_message(client, user, conversation_id, content):
    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(user),
        json={
            "client_message_id": str(uuid4()),
            "content": content,
        },
    )

    assert response.status_code == 201, response.text
    return response.json()


async def remove_member(client, admin, conversation_id, member):
    response = await client.delete(
        f"/api/v1/conversations/{conversation_id}/participants/{member['id']}",
        headers=auth(admin),
    )

    assert response.status_code == 200, response.text
    return response


@pytest.mark.asyncio
async def test_removed_member_retains_group_and_previous_message_history(client):
    admin = await create_user(client, "removed_history_admin")
    member = await create_user(client, "removed_history_member")

    conversation_id = await create_group(client, admin, member)

    before_removal = await send_message(
        client, admin, conversation_id, "Message before removal"
    )

    await remove_member(client, admin, conversation_id, member)

    after_removal = await send_message(
        client, admin, conversation_id, "Message after removal"
    )

    # Removed member should still see the group in their conversation list.
    listing = await client.get(
        "/api/v1/conversations",
        headers=auth(member),
    )

    assert listing.status_code == 200, listing.text

    matching = [
        item
        for item in listing.json()["conversations"]
        if item["id"] == conversation_id
    ]

    assert len(matching) == 1
    assert matching[0]["is_removed"] is True
    assert matching[0]["removed_at"] is not None

    # Historical messages remain readable.
    history = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(member),
    )

    assert history.status_code == 200, history.text

    messages = history.json()["messages"]
    message_ids = {message["id"] for message in messages}

    assert before_removal["id"] in message_ids
    assert after_removal["id"] not in message_ids

    # Removal activity should also be visible.
    assert any(
        message["message_type"] == "system"
        and "removed" in message["content"].lower()
        for message in messages
    )


@pytest.mark.asyncio
async def test_removed_member_cannot_send_messages(client):
    admin = await create_user(client, "removed_send_admin")
    member = await create_user(client, "removed_send_member")

    conversation_id = await create_group(client, admin, member)

    await remove_member(client, admin, conversation_id, member)

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(member),
        json={
            "client_message_id": str(uuid4()),
            "content": "This message must not be sent",
        },
    )

    assert response.status_code == 404, response.text


@pytest.mark.asyncio
async def test_removed_member_cannot_forward_messages(client):
    admin = await create_user(client, "removed_forward_admin")
    member = await create_user(client, "removed_forward_member")
    recipient = await create_user(client, "removed_forward_recipient")

    conversation_id = await create_group(client, admin, member)

    original = await send_message(
        client, admin, conversation_id, "Original group message"
    )

    destination_response = await client.post(
        "/api/v1/conversations/direct",
        headers=auth(member),
        json={"recipient_id": recipient["id"]},
    )

    assert destination_response.status_code == 201, destination_response.text
    destination_id = destination_response.json()["id"]

    await remove_member(client, admin, conversation_id, member)

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages/{original['id']}/forward",
        headers=auth(member),
        json={
            "destination_conversation_id": destination_id,
            "client_message_id": str(uuid4()),
        },
    )

    assert response.status_code == 404, response.text


@pytest.mark.asyncio
async def test_removed_member_cannot_mark_group_as_read(client):
    admin = await create_user(client, "removed_read_admin")
    member = await create_user(client, "removed_read_member")

    conversation_id = await create_group(client, admin, member)

    message = await send_message(
        client, admin, conversation_id, "Unread before removal"
    )

    await remove_member(client, admin, conversation_id, member)

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/read",
        headers=auth(member),
        json={"last_read_message_id": message["id"]},
    )

    assert response.status_code in (403, 404), response.text


@pytest.mark.asyncio
async def test_readded_member_only_sees_messages_from_new_membership_period(
    client,
    test_engine,
):
    admin = await create_user(client, "readd_admin")
    member = await create_user(client, "readd_member")

    conversation_id = await create_group(client, admin, member)

    first_message = await send_message(
        client, admin, conversation_id, "Before removal"
    )

    await remove_member(client, admin, conversation_id, member)

    absent_message = await send_message(
        client, admin, conversation_id, "During absence"
    )

    added = await client.post(
        f"/api/v1/conversations/{conversation_id}/participants",
        headers=auth(admin),
        json={"user_id": member["id"]},
    )

    assert added.status_code == 200, added.text

    new_message = await send_message(
        client, admin, conversation_id, "After rejoining"
    )

    history = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(member),
    )

    assert history.status_code == 200, history.text

    messages = history.json()["messages"]
    message_ids = {message["id"] for message in messages}

    assert first_message["id"] not in message_ids
    assert absent_message["id"] not in message_ids
    assert new_message["id"] in message_ids

    # Verify the original membership row was reactivated.
    TestSession = async_sessionmaker(
        bind=test_engine,
        expire_on_commit=False,
    )

    async with TestSession() as session:
        membership = await session.scalar(
            select(ConversationParticipant).where(
                ConversationParticipant.conversation_id == conversation_id,
                ConversationParticipant.user_id == member["id"],
            )
        )

        assert membership is not None
        assert membership.removed_at is None
        assert membership.removed_by is None

        assert membership.joined_at is not None

        total_memberships = await session.scalar(
            select(ConversationParticipant).where(
                ConversationParticipant.conversation_id == conversation_id,
                ConversationParticipant.user_id == member["id"],
            )
        )

        assert total_memberships is not None


@pytest.mark.asyncio
async def test_active_members_can_continue_messaging_after_removal(client):
    admin = await create_user(client, "active_after_remove_admin")
    removed = await create_user(client, "active_after_remove_removed")
    active = await create_user(client, "active_after_remove_member")

    group_response = await client.post(
        "/api/v1/conversations/group",
        headers=auth(admin),
        json={
            "title": "Active Member Regression",
            "participant_ids": [removed["id"], active["id"]],
        },
    )

    assert group_response.status_code == 201, group_response.text
    conversation_id = group_response.json()["id"]

    await remove_member(client, admin, conversation_id, removed)

    message = await send_message(
        client, active, conversation_id, "Active member still works"
    )

    assert message["content"] == "Active member still works"

    history = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(active),
    )

    assert history.status_code == 200, history.text

    assert any(
        item["id"] == message["id"]
        for item in history.json()["messages"]
    )
