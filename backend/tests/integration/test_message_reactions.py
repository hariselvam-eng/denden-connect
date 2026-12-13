import pytest
from uuid import uuid4

from sqlalchemy import select

from app.models.outbox_event import OutboxEvent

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


async def send_message(client, user, conversation_id):
    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=auth(user),
        json={
            "client_message_id": str(uuid4()),
            "content": "Reaction test message",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


@pytest.mark.asyncio
async def test_add_reaction(client):
    user1 = await create_user(client, "react_add1")
    user2 = await create_user(client, "react_add2")
    conversation_id = await create_conversation(client, user1, user2)
    message_id = await send_message(client, user1, conversation_id)

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages/{message_id}/reactions",
        headers=auth(user2),
        json={"emoji": "??"},
    )

    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert response.json()["reacted_by_me"] is True
    assert response.json()["changed"] is True


@pytest.mark.asyncio
async def test_duplicate_add_is_idempotent(client):
    user1 = await create_user(client, "react_dup1")
    user2 = await create_user(client, "react_dup2")
    conversation_id = await create_conversation(client, user1, user2)
    message_id = await send_message(client, user1, conversation_id)
    url = f"/api/v1/conversations/{conversation_id}/messages/{message_id}/reactions"

    first = await client.post(url, headers=auth(user2), json={"emoji": "??"})
    second = await client.post(url, headers=auth(user2), json={"emoji": "??"})

    assert first.status_code == second.status_code == 200
    assert first.json()["changed"] is True
    assert second.json()["changed"] is False
    assert second.json()["count"] == 1
    assert second.json()["reacted_by_me"] is True


@pytest.mark.asyncio
async def test_remove_reaction(client):
    user1 = await create_user(client, "react_rm1")
    user2 = await create_user(client, "react_rm2")
    conversation_id = await create_conversation(client, user1, user2)
    message_id = await send_message(client, user1, conversation_id)
    url = f"/api/v1/conversations/{conversation_id}/messages/{message_id}/reactions"

    await client.post(url, headers=auth(user2), json={"emoji": "??"})
    response = await client.request("DELETE", url, headers=auth(user2), json={"emoji": "??"})

    assert response.status_code == 200
    assert response.json()["count"] == 0
    assert response.json()["reacted_by_me"] is False
    assert response.json()["changed"] is True


@pytest.mark.asyncio
async def test_duplicate_remove_is_idempotent(client):
    user1 = await create_user(client, "react_rmdup1")
    user2 = await create_user(client, "react_rmdup2")
    conversation_id = await create_conversation(client, user1, user2)
    message_id = await send_message(client, user1, conversation_id)
    url = f"/api/v1/conversations/{conversation_id}/messages/{message_id}/reactions"

    first = await client.request("DELETE", url, headers=auth(user2), json={"emoji": "??"})
    second = await client.request("DELETE", url, headers=auth(user2), json={"emoji": "??"})

    assert first.status_code == second.status_code == 200
    assert first.json()["changed"] is False
    assert second.json()["changed"] is False
    assert second.json()["reacted_by_me"] is False


@pytest.mark.asyncio
async def test_reaction_aggregates(client):
    user1 = await create_user(client, "react_agg1")
    user2 = await create_user(client, "react_agg2")
    conversation_id = await create_conversation(client, user1, user2)
    message_id = await send_message(client, user1, conversation_id)
    url = f"/api/v1/conversations/{conversation_id}/messages/{message_id}/reactions"

    await client.post(url, headers=auth(user1), json={"emoji": "👍"})
    await client.post(url, headers=auth(user2), json={"emoji": "🔥"})
    await client.post(url, headers=auth(user2), json={"emoji": "🔥"})

    response = await client.get(url, headers=auth(user1))
    assert response.status_code == 200

    groups = {item["emoji"]: item for item in response.json()["reactions"]}
    assert groups["👍"]["count"] == 1
    assert groups["👍"]["reacted_by_me"] is True
    assert groups["🔥"]["count"] == 1
    assert groups["🔥"]["reacted_by_me"] is False


@pytest.mark.asyncio
async def test_non_member_cannot_react(client):
    user1 = await create_user(client, "react_member1")
    user2 = await create_user(client, "react_member2")
    outsider = await create_user(client, "react_outside")
    conversation_id = await create_conversation(client, user1, user2)
    message_id = await send_message(client, user1, conversation_id)

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages/{message_id}/reactions",
        headers=auth(outsider),
        json={"emoji": "??"},
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_reaction_requires_authentication(client):
    user1 = await create_user(client, "react_auth1")
    user2 = await create_user(client, "react_auth2")
    conversation_id = await create_conversation(client, user1, user2)
    message_id = await send_message(client, user1, conversation_id)

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages/{message_id}/reactions",
        json={"emoji": "??"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_blank_emoji_rejected(client):
    user1 = await create_user(client, "react_blank1")
    user2 = await create_user(client, "react_blank2")
    conversation_id = await create_conversation(client, user1, user2)
    message_id = await send_message(client, user1, conversation_id)

    response = await client.post(
        f"/api/v1/conversations/{conversation_id}/messages/{message_id}/reactions",
        headers=auth(user2),
        json={"emoji": "   "},
    )
    assert response.status_code == 422
