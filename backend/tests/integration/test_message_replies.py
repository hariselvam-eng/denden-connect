import pytest
from uuid import uuid4


PASSWORD = "StrongPassword123!"


async def create_user(client, username):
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


async def create_conversation(client, user1, user2):
    response = await client.post(
        "/api/v1/conversations/direct",
        headers=auth(user1),
        json={"recipient_id": user2["id"]},
    )
    assert response.status_code == 201
    return response.json()["id"]


async def send_message(client, user, conversation_id, content="Parent"):
    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(user),
        json={
            "client_message_id": str(uuid4()),
            "content": content,
        },
    )
    assert response.status_code == 201
    return response.json()


@pytest.mark.asyncio
async def test_create_reply(client):
    user1 = await create_user(client, "reply_create1")
    user2 = await create_user(client, "reply_create2")
    conversation_id = await create_conversation(client, user1, user2)
    parent = await send_message(client, user1, conversation_id)

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(user2),
        json={
            "client_message_id": str(uuid4()),
            "content": "This is a reply",
            "reply_to_message_id": parent["id"],
        },
    )

    assert response.status_code == 201
    assert response.json()["content"] == "This is a reply"
    assert response.json()["reply_to_message_id"] == parent["id"]


@pytest.mark.asyncio
async def test_reply_to_nonexistent_message_rejected(client):
    user1 = await create_user(client, "reply_invalid1")
    user2 = await create_user(client, "reply_invalid2")
    conversation_id = await create_conversation(client, user1, user2)

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(user1),
        json={
            "client_message_id": str(uuid4()),
            "content": "Invalid reply",
            "reply_to_message_id": str(uuid4()),
        },
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_reply_to_message_in_another_conversation_rejected(client):
    user1 = await create_user(client, "reply_cross1")
    user2 = await create_user(client, "reply_cross2")
    user3 = await create_user(client, "reply_cross3")

    conversation1 = await create_conversation(client, user1, user2)
    conversation2 = await create_conversation(client, user1, user3)

    parent = await send_message(client, user1, conversation1)

    response = await client.post(
        f"/api/v1/conversations/{conversation2}/messages",
        headers=auth(user1),
        json={
            "client_message_id": str(uuid4()),
            "content": "Cross conversation reply",
            "reply_to_message_id": parent["id"],
        },
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_reply_to_deleted_message_rejected(client):
    user1 = await create_user(client, "reply_deleted1")
    user2 = await create_user(client, "reply_deleted2")
    conversation_id = await create_conversation(client, user1, user2)
    parent = await send_message(client, user1, conversation_id)

    delete_response = await client.delete(
        f"/api/v1/conversations/{conversation_id}/messages/{parent['id']}",
        headers=auth(user1),
    )
    assert delete_response.status_code == 204

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(user2),
        json={
            "client_message_id": str(uuid4()),
            "content": "Reply to deleted",
            "reply_to_message_id": parent["id"],
        },
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_reply_idempotency(client):
    user1 = await create_user(client, "reply_idem1")
    user2 = await create_user(client, "reply_idem2")
    conversation_id = await create_conversation(client, user1, user2)
    parent = await send_message(client, user1, conversation_id)

    client_message_id = str(uuid4())
    url = f"/api/v1/conversations/{conversation_id}/messages"

    payload = {
        "client_message_id": client_message_id,
        "content": "Idempotent reply",
        "reply_to_message_id": parent["id"],
    }

    first = await client.post(url, headers=auth(user2), json=payload)
    second = await client.post(url, headers=auth(user2), json=payload)

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["reply_to_message_id"] == parent["id"]


@pytest.mark.asyncio
async def test_reusing_idempotency_key_with_different_reply_target_conflicts(client):
    user1 = await create_user(client, "reply_conflict1")
    user2 = await create_user(client, "reply_conflict2")
    conversation_id = await create_conversation(client, user1, user2)

    parent1 = await send_message(client, user1, conversation_id, "Parent one")
    parent2 = await send_message(client, user1, conversation_id, "Parent two")

    client_message_id = str(uuid4())
    url = f"/api/v1/conversations/{conversation_id}/messages"

    first = await client.post(
        url,
        headers=auth(user2),
        json={
            "client_message_id": client_message_id,
            "content": "Same reply text",
            "reply_to_message_id": parent1["id"],
        },
    )

    second = await client.post(
        url,
        headers=auth(user2),
        json={
            "client_message_id": client_message_id,
            "content": "Same reply text",
            "reply_to_message_id": parent2["id"],
        },
    )

    assert first.status_code == 201
    assert second.status_code == 409
