
import pytest
from unittest.mock import AsyncMock

from app.api.v1.endpoints import users as users_endpoint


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
async def test_presence_requires_authentication(client):
    response = await client.get(
        "/api/v1/users/00000000-0000-0000-0000-000000000001/presence"
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_presence_denied_without_shared_conversation(client):
    viewer = await create_user(client, "presence_viewer")
    target = await create_user(client, "presence_target")

    response = await client.get(
        f"/api/v1/users/{target['id']}/presence",
        headers=auth(viewer),
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_presence_visible_with_shared_conversation(
    client,
    monkeypatch,
):
    viewer = await create_user(client, "presence_shared_viewer")
    target = await create_user(client, "presence_shared_target")

    conversation = await client.post(
        "/api/v1/conversations/direct",
        headers=auth(viewer),
        json={"recipient_id": target["id"]},
    )
    assert conversation.status_code == 201

    mock_presence = AsyncMock()
    mock_presence.is_online.return_value = True

    class FakePresenceService:
        def __init__(self, redis):
            pass

        async def is_online(self, user_id):
            return await mock_presence.is_online(user_id)

    monkeypatch.setattr(
        users_endpoint,
        "PresenceService",
        FakePresenceService,
    )

    response = await client.get(
        f"/api/v1/users/{target['id']}/presence",
        headers=auth(viewer),
    )

    assert response.status_code == 200
    data = response.json()
    assert data["user_id"] == target["id"]
    assert data["is_online"] is True
    mock_presence.is_online.assert_awaited_once()


@pytest.mark.asyncio
async def test_presence_unknown_user_returns_404(client):
    viewer = await create_user(client, "presence_unknown_viewer")

    response = await client.get(
        "/api/v1/users/00000000-0000-0000-0000-000000000001/presence",
        headers=auth(viewer),
    )

    assert response.status_code == 404
