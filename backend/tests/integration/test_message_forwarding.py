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


async def send_message(client, user, conversation_id, content="Original"):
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
async def test_forward_message_success(client):
    alice = await create_user(client, "forward_alice")
    bob = await create_user(client, "forward_bob")
    carol = await create_user(client, "forward_carol")

    source = await create_conversation(client, alice, bob)
    destination = await create_conversation(client, alice, carol)
    original = await send_message(client, bob, source, "Forward this text")

    response = await client.post(
        f"/api/v1/conversations/{source}/messages/{original['id']}/forward",
        headers=auth(alice),
        json={
            "destination_conversation_id": destination,
            "client_message_id": str(uuid4()),
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["content"] == "Forward this text"
    assert data["conversation_id"] == destination
    assert data["sender_id"] == alice["id"]
    assert data["forwarded_from_message_id"] == original["id"]
    assert data["forwarded_from_sender_id"] == bob["id"]
    assert data["reply_to_message_id"] is None


@pytest.mark.asyncio
async def test_forward_idempotency(client):
    alice = await create_user(client, "forward_idem_alice")
    bob = await create_user(client, "forward_idem_bob")
    carol = await create_user(client, "forward_idem_carol")

    source = await create_conversation(client, alice, bob)
    destination = await create_conversation(client, alice, carol)
    original = await send_message(client, bob, source, "Retry forward")
    client_message_id = str(uuid4())

    url = (
        f"/api/v1/conversations/{source}/messages/"
        f"{original['id']}/forward"
    )
    payload = {
        "destination_conversation_id": destination,
        "client_message_id": client_message_id,
    }

    first = await client.post(url, headers=auth(alice), json=payload)
    second = await client.post(url, headers=auth(alice), json=payload)

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]


@pytest.mark.asyncio
async def test_forward_same_key_different_source_conflicts(client):
    alice = await create_user(client, "forward_conflict_alice")
    bob = await create_user(client, "forward_conflict_bob")
    carol = await create_user(client, "forward_conflict_carol")

    source = await create_conversation(client, alice, bob)
    destination = await create_conversation(client, alice, carol)
    original1 = await send_message(client, bob, source, "First")
    original2 = await send_message(client, bob, source, "Second")
    client_message_id = str(uuid4())

    async def forward(message):
        return await client.post(
            f"/api/v1/conversations/{source}/messages/"
            f"{message['id']}/forward",
            headers=auth(alice),
            json={
                "destination_conversation_id": destination,
                "client_message_id": client_message_id,
            },
        )

    first = await forward(original1)
    second = await forward(original2)

    assert first.status_code == 201
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_forward_deleted_message_rejected(client):
    alice = await create_user(client, "forward_deleted_alice")
    bob = await create_user(client, "forward_deleted_bob")
    carol = await create_user(client, "forward_deleted_carol")

    source = await create_conversation(client, alice, bob)
    destination = await create_conversation(client, alice, carol)
    original = await send_message(client, bob, source, "Delete me")

    deleted = await client.delete(
        f"/api/v1/conversations/{source}/messages/{original['id']}",
        headers=auth(bob),
    )
    assert deleted.status_code == 204

    response = await client.post(
        f"/api/v1/conversations/{source}/messages/"
        f"{original['id']}/forward",
        headers=auth(alice),
        json={
            "destination_conversation_id": destination,
            "client_message_id": str(uuid4()),
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_forward_requires_membership_in_destination(client):
    alice = await create_user(client, "forward_access_alice")
    bob = await create_user(client, "forward_access_bob")
    carol = await create_user(client, "forward_access_carol")
    dave = await create_user(client, "forward_access_dave")

    source = await create_conversation(client, alice, bob)
    destination = await create_conversation(client, carol, dave)
    original = await send_message(client, bob, source, "Private")

    response = await client.post(
        f"/api/v1/conversations/{source}/messages/"
        f"{original['id']}/forward",
        headers=auth(alice),
        json={
            "destination_conversation_id": destination,
            "client_message_id": str(uuid4()),
        },
    )

    assert response.status_code == 404
