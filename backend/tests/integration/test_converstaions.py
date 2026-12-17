import asyncio
import pytest
from uuid import uuid4
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.models import ConversationParticipant, Message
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

    history = await client.get(
        f"/api/v1/conversations/{data['id']}/messages",
        headers=auth(creator),
    )
    assert history.status_code == 200

    activity_messages = [
        message
        for message in history.json()["messages"]
        if message["message_type"] == "system"
    ]
    assert len(activity_messages) == 1
    assert activity_messages[0]["content"] == (
        "group_creator created the group."
    )
    assert activity_messages[0]["created_at"] is not None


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
async def test_group_member_add_remove_and_rename_activity_is_persisted(client):
    admin = await create_user(client, "activity_admin")
    member = await create_user(client, "activity_member")
    new_member = await create_user(client, "activity_new_member")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(admin),
        json={
            "title": "Activity Group",
            "participant_ids": [member["id"]],
        },
    )

    assert group.status_code == 201
    conversation_id = group.json()["id"]

    added = await client.post(
        f"/api/v1/conversations/{conversation_id}/participants",
        headers=auth(admin),
        json={"user_id": new_member["id"]},
    )
    assert added.status_code == 200

    removed = await client.delete(
        f"/api/v1/conversations/{conversation_id}/participants/{member['id']}",
        headers=auth(admin),
    )
    assert removed.status_code == 200

    renamed = await client.patch(
        f"/api/v1/conversations/{conversation_id}",
        headers=auth(admin),
        json={"title": "Renamed Activity Group"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Renamed Activity Group"

    history = await client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(admin),
    )
    assert history.status_code == 200

    activities = [
        message
        for message in history.json()["messages"]
        if message["message_type"] == "system"
    ]

    activity_contents = [message["content"] for message in activities]

    expected_activities = [
        "activity_admin created the group.",
        "activity_admin added activity_new_member to the group.",
        "activity_admin removed activity_member from the group.",
        (
            "activity_admin changed the group name from "
            "Activity Group to Renamed Activity Group."
        ),
    ]

    for expected in expected_activities:
        assert expected in activity_contents

    for activity in activities:
        assert activity["created_at"] is not None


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
    text_messages = [
        message
        for message in data["messages"]
        if message["message_type"] == "text"
    ]
    assert len(text_messages) == 3
    assert [
        message["content"] for message in text_messages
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

    second_page_text = [
        message
        for message in second_data["messages"]
        if message["message_type"] == "text"
    ]
    assert len(second_page_text) == 1
    assert second_page_text[0]["content"] == "Message 1"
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

    messages = [
        message
        for message in history.json()["messages"]
        if message["message_type"] == "text"
    ]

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

    text_messages = [
        message
        for message in history.json()["messages"]
        if message["message_type"] == "text"
    ]
    assert len(text_messages) == 1
    assert text_messages[0]["content"] == "Original content"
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

    text_messages = [
        message
        for message in history.json()["messages"]
        if message["message_type"] == "text"
    ]
    assert len(text_messages) == 2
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

    messages = [
        message
        for message in history.json()["messages"]
        if message["message_type"] == "text"
    ]

    assert len(messages) == 1
    assert messages[0]["client_message_id"] == client_message_id

@pytest.mark.asyncio
async def test_mark_conversation_read_advances_to_submitted_message(client):
    sender = await create_user(client, "read_cursor_sender")
    reader = await create_user(client, "read_cursor_reader")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Read Cursor Test",
            "participant_ids": [reader["id"]],
        },
    )
    assert group.status_code == 201
    conversation_id = group.json()["id"]

    message_ids = []
    for content in ["First", "Second", "Third"]:
        response = await client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=auth(sender),
            json={
                "client_message_id": str(uuid4()),
                "content": content,
            },
        )
        assert response.status_code == 201
        message_ids.append(response.json()["id"])

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/read",
        headers=auth(reader),
        json={"last_read_message_id": message_ids[1]},
    )

    assert response.status_code == 204

    conversations = await client.get(
        "/api/v1/conversations",
        headers=auth(reader),
    )
    assert conversations.status_code == 200

    item = next(
        c for c in conversations.json()["conversations"]
        if c["id"] == conversation_id
    )
    assert item["unread_count"] == 1


@pytest.mark.asyncio
async def test_mark_conversation_read_rejects_foreign_message(client):
    sender = await create_user(client, "foreign_cursor_sender")
    reader = await create_user(client, "foreign_cursor_reader")
    outsider = await create_user(client, "foreign_cursor_outsider")

    group_one = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Cursor Group One",
            "participant_ids": [reader["id"]],
        },
    )
    group_two = await client.post(
        "/api/v1/conversations/group",
        headers=auth(outsider),
        json={
            "title": "Cursor Group Two",
            "participant_ids": [sender["id"]],
        },
    )

    conversation_one = group_one.json()["id"]
    conversation_two = group_two.json()["id"]

    foreign_message = await client.post(
        f"/api/v1/conversations/{conversation_two}/messages",
        headers=auth(outsider),
        json={
            "client_message_id": str(uuid4()),
            "content": "Foreign message",
        },
    )
    assert foreign_message.status_code == 201

    response = await client.post(
        f"/api/v1/conversations/{conversation_one}/read",
        headers=auth(reader),
        json={
            "last_read_message_id": foreign_message.json()["id"],
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_null_read_cursor_does_not_mark_messages_read(client):
    sender = await create_user(client, "null_cursor_sender")
    reader = await create_user(client, "null_cursor_reader")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Null Cursor Test",
            "participant_ids": [reader["id"]],
        },
    )
    conversation_id = group.json()["id"]

    for content in ["Unread one", "Unread two"]:
        response = await client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=auth(sender),
            json={
                "client_message_id": str(uuid4()),
                "content": content,
            },
        )
        assert response.status_code == 201

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/read",
        headers=auth(reader),
        json={"last_read_message_id": None},
    )
    assert response.status_code == 204

    conversations = await client.get(
        "/api/v1/conversations",
        headers=auth(reader),
    )
    item = next(
        c for c in conversations.json()["conversations"]
        if c["id"] == conversation_id
    )
    assert item["unread_count"] == 2

@pytest.mark.asyncio
async def test_read_cursor_never_regresses_and_duplicate_requests_emit_no_duplicate_event(
    client,
    test_engine,
):
    sender = await create_user(client, "cursor_monotonic_sender")
    reader = await create_user(client, "cursor_monotonic_reader")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Cursor Monotonicity",
            "participant_ids": [reader["id"]],
        },
    )
    assert group.status_code == 201
    conversation_id = group.json()["id"]

    message_ids = []
    for content in ["Cursor A", "Cursor B", "Cursor C"]:
        response = await client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=auth(sender),
            json={
                "client_message_id": str(uuid4()),
                "content": content,
            },
        )
        assert response.status_code == 201
        message_ids.append(response.json()["id"])

    endpoint = f"/api/v1/conversations/{conversation_id}/read"

    # Advance cursor to message C.
    advanced = await client.post(
        endpoint,
        headers=auth(reader),
        json={"last_read_message_id": message_ids[2]},
    )
    assert advanced.status_code == 204

    # Submit stale cursor A; cursor must remain at C.
    stale = await client.post(
        endpoint,
        headers=auth(reader),
        json={"last_read_message_id": message_ids[0]},
    )
    assert stale.status_code == 204

    # Repeating the current cursor must not create another event.
    duplicate = await client.post(
        endpoint,
        headers=auth(reader),
        json={"last_read_message_id": message_ids[2]},
    )
    assert duplicate.status_code == 204

    TestSession = async_sessionmaker(
        bind=test_engine,
        expire_on_commit=False,
    )

    async with TestSession() as session:
        membership = await session.scalar(
            select(ConversationParticipant).where(
                ConversationParticipant.conversation_id == conversation_id,
                ConversationParticipant.user_id == reader["id"],
            )
        )

        events = (
            await session.execute(
                select(OutboxEvent).where(
                    OutboxEvent.aggregate_id == conversation_id,
                    OutboxEvent.event_type == "conversation.read",
                )
            )
        ).scalars().all()

    assert membership.last_read_message_id is not None
    assert str(membership.last_read_message_id) == message_ids[2]
    assert len(events) == 1


@pytest.mark.asyncio
async def test_read_cursor_outbox_payload_matches_advanced_cursor(
    client,
    test_engine,
):
    sender = await create_user(client, "cursor_payload_sender")
    reader = await create_user(client, "cursor_payload_reader")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Cursor Outbox Payload",
            "participant_ids": [reader["id"]],
        },
    )
    assert group.status_code == 201
    conversation_id = group.json()["id"]

    message = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(sender),
        json={
            "client_message_id": str(uuid4()),
            "content": "Payload cursor target",
        },
    )
    assert message.status_code == 201
    message_id = message.json()["id"]

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/read",
        headers=auth(reader),
        json={"last_read_message_id": message_id},
    )
    assert response.status_code == 204

    TestSession = async_sessionmaker(
        bind=test_engine,
        expire_on_commit=False,
    )

    async with TestSession() as session:
        event = await session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.aggregate_id == conversation_id,
                OutboxEvent.event_type == "conversation.read",
            )
        )

    assert event is not None
    assert event.payload["conversation_id"] == conversation_id
    event_data = event.payload["event"]["data"]
    assert event_data["conversation_id"] == conversation_id
    assert event_data["user_id"] == reader["id"]
    assert event_data["last_read_message_id"] == message_id
    assert event_data["last_read_at"]


@pytest.mark.asyncio
async def test_equal_timestamp_read_cursor_uses_message_id_tiebreaker(
    client,
    test_engine,
):
    sender = await create_user(client, "cursor_equal_sender")
    reader = await create_user(client, "cursor_equal_reader")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Equal Timestamp Cursor",
            "participant_ids": [reader["id"]],
        },
    )
    assert group.status_code == 201
    conversation_id = group.json()["id"]

    message_ids = []
    for content in ["Equal time A", "Equal time B"]:
        response = await client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=auth(sender),
            json={
                "client_message_id": str(uuid4()),
                "content": content,
            },
        )
        assert response.status_code == 201
        message_ids.append(response.json()["id"])

    TestSession = async_sessionmaker(
        bind=test_engine,
        expire_on_commit=False,
    )

    async with TestSession() as session:
        messages = (
            await session.execute(
                select(Message).where(Message.id.in_(message_ids))
            )
        ).scalars().all()

        # Force both rows to the same timestamp to exercise the tie-break.
        common_timestamp = messages[0].created_at
        for row in messages:
            row.created_at = common_timestamp
        await session.commit()

    # Establish the smaller UUID cursor first.
    ordered_ids = sorted(message_ids)

    first = await client.post(
        f"/api/v1/conversations/{conversation_id}/read",
        headers=auth(reader),
        json={"last_read_message_id": ordered_ids[0]},
    )
    assert first.status_code == 204

    second = await client.post(
        f"/api/v1/conversations/{conversation_id}/read",
        headers=auth(reader),
        json={"last_read_message_id": ordered_ids[1]},
    )
    assert second.status_code == 204

    async with TestSession() as session:
        membership = await session.scalar(
            select(ConversationParticipant).where(
                ConversationParticipant.conversation_id == conversation_id,
                ConversationParticipant.user_id == reader["id"],
            )
        )

    assert str(membership.last_read_message_id) == ordered_ids[1]


@pytest.mark.asyncio
async def test_read_cursor_current_message_missing_does_not_silently_regress(
    client,
    test_engine,
):
    sender = await create_user(client, "cursor_missing_sender")
    reader = await create_user(client, "cursor_missing_reader")

    group = await client.post(
        "/api/v1/conversations/group",
        headers=auth(sender),
        json={
            "title": "Missing Current Cursor",
            "participant_ids": [reader["id"]],
        },
    )
    assert group.status_code == 201
    conversation_id = group.json()["id"]

    message_ids = []
    for content in ["Old target", "New target"]:
        response = await client.post(
            f"/api/v1/conversations/{conversation_id}/messages",
            headers=auth(sender),
            json={
                "client_message_id": str(uuid4()),
                "content": content,
            },
        )
        assert response.status_code == 201
        message_ids.append(response.json()["id"])

    endpoint = f"/api/v1/conversations/{conversation_id}/read"

    advanced = await client.post(
        endpoint,
        headers=auth(reader),
        json={"last_read_message_id": message_ids[1]},
    )
    assert advanced.status_code == 204

    # Simulate an inconsistent/deleted stored cursor row while the
    # participant record still retains its cursor reference.
    TestSession = async_sessionmaker(
        bind=test_engine,
        expire_on_commit=False,
    )

    async with TestSession() as session:
        current_message = await session.get(Message, message_ids[1])
        assert current_message is not None
        await session.delete(current_message)
        await session.commit()

    stale = await client.post(
        endpoint,
        headers=auth(reader),
        json={"last_read_message_id": message_ids[0]},
    )

    # The desired behavior is rejection rather than silent cursor regression.
    assert stale.status_code in (409, 422)
