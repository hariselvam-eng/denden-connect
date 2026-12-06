import asyncio
import pytest
from uuid import uuid4
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.outbox_event import OutboxEvent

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

    assert response.status_code == 201

    data = response.json()

    return {
        "id": data["user"]["id"],
        "token": data["tokens"]["access_token"],
    }


def auth(user):
    return {"Authorization": f"Bearer {user['token']}"}


@pytest.mark.asyncio
async def test_create_direct_conversation(client):
    user_one = await create_user(client, "direct_one")
    user_two = await create_user(client, "direct_two")

    response = await client.post(
        "/api/v1/conversations/direct",
        headers=auth(user_one),
        json={"recipient_id": user_two["id"]},
    )

    assert response.status_code == 201

    data = response.json()

    assert data["type"] == "direct"
    assert len(data["participants"]) == 2


@pytest.mark.asyncio
async def test_direct_conversation_is_reused(client):
    user_one = await create_user(client, "reuse_one")
    user_two = await create_user(client, "reuse_two")

    first = await client.post(
        "/api/v1/conversations/direct",
        headers=auth(user_one),
        json={"recipient_id": user_two["id"]},
    )

    second = await client.post(
        "/api/v1/conversations/direct",
        headers=auth(user_two),
        json={"recipient_id": user_one["id"]},
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]


@pytest.mark.asyncio
async def test_cannot_create_direct_conversation_with_self(client):
    user = await create_user(client, "self_chat")

    response = await client.post(
        "/api/v1/conversations/direct",
        headers=auth(user),
        json={"recipient_id": user["id"]},
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_create_group_conversation(client):
    creator = await create_user(client, "group_creator")
    member_one = await create_user(client, "group_member_one")
    member_two = await create_user(client, "group_member_two")

    response = await client.post(
        "/api/v1/conversations/group",
        headers=auth(creator),
        json={
            "title": "Engineering Team",
            "participant_ids": [
                member_one["id"],
                member_two["id"],
            ],
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["type"] == "group"
    assert data["title"] == "Engineering Team"
    assert len(data["participants"]) == 3

    creator_membership = next(
        participant
        for participant in data["participants"]
        if participant["user_id"] == creator["id"]
    )

    assert creator_membership["role"] == "admin"


@pytest.mark.asyncio
async def test_admin_can_add_participant(client):
    admin = await create_user(client, "add_admin")
    member = await create_user(client, "add_member")
    new_member = await create_user(client, "add_new_member")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(admin),
        json={
            "title": "Test Group",
            "participant_ids": [member["id"]],
        },
    )

    conversation_id = group.json()["id"]

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/participants",
        headers=auth(admin),
        json={"user_id": new_member["id"]},
    )

    assert response.status_code == 200
    assert len(response.json()["participants"]) == 3


@pytest.mark.asyncio
async def test_member_cannot_add_participant(client):
    admin = await create_user(client, "member_admin")
    member = await create_user(client, "member_user")
    new_member = await create_user(client, "member_new")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(admin),
        json={
            "title": "Permission Test",
            "participant_ids": [member["id"]],
        },
    )

    conversation_id = group.json()["id"]

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/participants",
        headers=auth(member),
        json={"user_id": new_member["id"]},
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_non_participant_cannot_access_conversation(client):
    admin = await create_user(client, "private_admin")
    member = await create_user(client, "private_member")
    outsider = await create_user(client, "private_outsider")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(admin),
        json={
            "title": "Private Group",
            "participant_ids": [member["id"]],
        },
    )

    conversation_id = group.json()["id"]

    response = await client.get(
        f"/api/v1/conversations/{conversation_id}",
        headers=auth(outsider),
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_user_can_list_own_conversations(client):
    user_one = await create_user(client, "list_one")
    user_two = await create_user(client, "list_two")

    await client.post(
        "/api/v1/conversations/direct",
        headers=auth(user_one),
        json={"recipient_id": user_two["id"]},
    )

    response = await client.get(
        "/api/v1/conversations",
        headers=auth(user_one),
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 1
    assert len(data["conversations"]) == 1


@pytest.mark.asyncio
async def test_last_admin_cannot_be_removed(client):
    admin = await create_user(client, "last_admin")
    member = await create_user(client, "last_member")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(admin),
        json={
            "title": "Admin Protection",
            "participant_ids": [member["id"]],
        },
    )

    conversation_id = group.json()["id"]

    response = await client.delete(
        f"/api/v1/conversations/{conversation_id}/participants/{admin['id']}",
        headers=auth(admin),
    )

    assert response.status_code == 409
@pytest.mark.asyncio
async def test_send_message(client):
    sender = await create_user(client, "message_sender")
    recipient = await create_user(client, "message_recipient")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Message Test Group",
            "participant_ids": [recipient["id"]],
        },
    )

    conversation_id = group.json()["id"]

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        json={
            "client_message_id": str(uuid4()),
            "content": "Hello from DEN DEN CONNECT!",
        },
    )

    assert response.status_code == 201

    data = response.json()
    assert data["content"] == "Hello from DEN DEN CONNECT!"
    assert data["sender_id"] == sender["id"]
    assert data["conversation_id"] == conversation_id
    assert data["message_type"] == "text"
    assert data["id"] is not None


@pytest.mark.asyncio
async def test_message_history(client):
    sender = await create_user(client, "history_sender")
    recipient = await create_user(client, "history_recipient")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "History Test",
            "participant_ids": [recipient["id"]],
        },
    )

    conversation_id = group.json()["id"]

    for content in ["First message", "Second message", "Third message"]:
        response = await client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=auth(sender),
            json={"client_message_id": str(uuid4()), "content": content},
        )
        assert response.status_code == 201

    response = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
    )

    assert response.status_code == 200

    data = response.json()
    assert len(data["messages"]) == 3
    assert [
        message["content"] for message in data["messages"]
    ] == [
        "First message",
        "Second message",
        "Third message",
    ]
    assert data["has_more"] is False


@pytest.mark.asyncio
async def test_message_pagination(client):
    sender = await create_user(client, "pagination_sender")
    recipient = await create_user(client, "pagination_recipient")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Pagination Test",
            "participant_ids": [recipient["id"]],
        },
    )

    conversation_id = group.json()["id"]

    for content in ["Message 1", "Message 2", "Message 3"]:
        await client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=auth(sender),
            json={"client_message_id": str(uuid4()), "content": content},
        )

    first_page = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        params={"limit": 2},
    )

    assert first_page.status_code == 200

    first_data = first_page.json()

    assert len(first_data["messages"]) == 2
    assert first_data["has_more"] is True
    assert first_data["next_before_id"] is not None

    second_page = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        params={
            "limit": 2,
            "before_id": first_data["next_before_id"],
        },
    )

    assert second_page.status_code == 200

    second_data = second_page.json()

    assert len(second_data["messages"]) == 1
    assert second_data["messages"][0]["content"] == "Message 1"
    assert second_data["has_more"] is False


@pytest.mark.asyncio
async def test_non_member_cannot_send_message(client):
    sender = await create_user(client, "private_sender")
    recipient = await create_user(client, "private_recipient")
    outsider = await create_user(client, "private_outsider")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Private Group",
            "participant_ids": [recipient["id"]],
        },
    )

    conversation_id = group.json()["id"]

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(outsider),
        json={"client_message_id": str(uuid4()), "content": "Unauthorized message"},
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_non_member_cannot_read_messages(client):
    sender = await create_user(client, "reader_sender")
    recipient = await create_user(client, "reader_recipient")
    outsider = await create_user(client, "reader_outsider")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Private History",
            "participant_ids": [recipient["id"]],
        },
    )

    conversation_id = group.json()["id"]

    response = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(outsider),
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_whitespace_message_is_rejected(client):
    sender = await create_user(client, "whitespace_sender")
    recipient = await create_user(client, "whitespace_recipient")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Validation Group",
            "participant_ids": [recipient["id"]],
        },
    )

    conversation_id = group.json()["id"]

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        json={"client_message_id": str(uuid4()), "content": "     "},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_invalid_message_cursor_returns_400(client):
    sender = await create_user(client, "cursor_sender")
    recipient = await create_user(client, "cursor_recipient")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Cursor Test",
            "participant_ids": [recipient["id"]],
        },
    )

    conversation_id = group.json()["id"]

    response = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        params={
            "before_id": "00000000-0000-0000-0000-000000000001"
        },
    )

    assert response.status_code == 400

@pytest.mark.asyncio
async def test_duplicate_message_retry_returns_original(client):
    sender = await create_user(client, "idem_sender")
    recipient = await create_user(client, "idem_recipient")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Idempotency Test",
            "participant_ids": [recipient["id"]],
        },
    )
    conversation_id = group.json()["id"]

    client_message_id = str(uuid4())
    payload = {
        "client_message_id": client_message_id,
        "content": "Retry-safe message",
    }

    first = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        json=payload,
    )

    retry = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        json=payload,
    )

    assert first.status_code == 201
    assert retry.status_code == 200

    assert first.json()["id"] == retry.json()["id"]
    assert first.json()["client_message_id"] == client_message_id
    assert retry.json()["client_message_id"] == client_message_id

    history = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
    )

    messages = history.json()["messages"]

    assert len(messages) == 1
    assert messages[0]["id"] == first.json()["id"]
@pytest.mark.asyncio
async def test_idempotency_key_with_different_content_returns_409(client):
    sender = await create_user(client, "idem_conflict_sender")
    recipient = await create_user(client, "idem_conflict_recipient")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Idempotency Conflict Test",
            "participant_ids": [recipient["id"]],
        },
    )
    conversation_id = group.json()["id"]

    client_message_id = str(uuid4())

    first = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        json={
            "client_message_id": client_message_id,
            "content": "Original content",
        },
    )

    conflict = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        json={
            "client_message_id": client_message_id,
            "content": "Changed content",
        },
    )

    assert first.status_code == 201
    assert conflict.status_code == 409

    history = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
    )

    assert len(history.json()["messages"]) == 1
    assert history.json()["messages"][0]["content"] == "Original content"
@pytest.mark.asyncio
async def test_different_idempotency_keys_create_distinct_messages(client):
    sender = await create_user(client, "idem_distinct_sender")
    recipient = await create_user(client, "idem_distinct_recipient")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Distinct Messages Test",
            "participant_ids": [recipient["id"]],
        },
    )
    conversation_id = group.json()["id"]

    first = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        json={
            "client_message_id": str(uuid4()),
            "content": "Hello",
        },
    )

    second = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        json={
            "client_message_id": str(uuid4()),
            "content": "Hello",
        },
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] != second.json()["id"]

    history = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
    )

    assert len(history.json()["messages"]) == 2
@pytest.mark.asyncio
async def test_duplicate_message_retry_creates_only_one_outbox_event(
    client,
    test_engine,
):
    sender = await create_user(client, "outbox_idem_sender")
    recipient = await create_user(client, "outbox_idem_recipient")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Outbox Idempotency Test",
            "participant_ids": [recipient["id"]],
        },
    )

    assert group.status_code == 201
    conversation_id = group.json()["id"]

    client_message_id = str(uuid4())
    payload = {
        "client_message_id": client_message_id,
        "content": "Outbox retry-safe message",
    }

    endpoint = (
        f"/api/v1/conversations/{conversation_id}/messages"
    )

    first = await client.post(
        endpoint,
        headers=auth(sender),
        json=payload,
    )

    retry = await client.post(
        endpoint,
        headers=auth(sender),
        json=payload,
    )

    assert first.status_code == 201
    assert retry.status_code == 200
    assert first.json()["id"] == retry.json()["id"]

    TestSession = async_sessionmaker(
        bind=test_engine,
        expire_on_commit=False,
    )

    async with TestSession() as session:
        result = await session.execute(
            select(func.count(OutboxEvent.id)).where(
                OutboxEvent.aggregate_id == conversation_id,
                OutboxEvent.event_type == "message.created",
            )
        )

        outbox_count = result.scalar_one()

    assert outbox_count == 1
@pytest.mark.asyncio
async def test_concurrent_duplicate_messages_create_only_one_message(client):
    sender = await create_user(client, "concurrent_sender")
    recipient = await create_user(client, "concurrent_recipient")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Concurrent Idempotency Test",
            "participant_ids": [recipient["id"]],
        },
    )

    assert group.status_code == 201
    conversation_id = group.json()["id"]

    client_message_id = str(uuid4())

    payload = {
        "client_message_id": client_message_id,
        "content": "Concurrent retry test",
    }

    endpoint = (
        f"/api/v1/conversations/{conversation_id}/messages"
    )

    async def send():
        return await client.post(
            endpoint,
            headers=auth(sender),
            json=payload,
        )

    responses = await asyncio.gather(send(), send())

    assert all(
        response.status_code in (200, 201)
        for response in responses
    )

    message_ids = [
        response.json()["id"]
        for response in responses
    ]

    assert message_ids[0] == message_ids[1]

    history = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
    )

    assert history.status_code == 200

    messages = history.json()["messages"]

    assert len(messages) == 1
    assert messages[0]["client_message_id"] == client_message_id
