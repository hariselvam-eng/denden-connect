
import pytest


async def register_and_get_token(
    client,
    username: str,
    email: str,
) -> str:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": "StrongPassword123!",
        },
    )

    assert response.status_code == 201
    return response.json()["tokens"]["access_token"]


@pytest.mark.asyncio
async def test_get_my_profile(client):
    token = await register_and_get_token(
        client,
        "hari_user",
        "hari@example.com",
    )

    response = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200

    data = response.json()
    assert data["username"] == "hari_user"
    assert data["email"] == "hari@example.com"
    assert "hashed_password" not in data


@pytest.mark.asyncio
async def test_get_profile_without_authentication(client):
    response = await client.get("/api/v1/users/me")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_update_username(client):
    token = await register_and_get_token(
        client,
        "old_username",
        "old@example.com",
    )

    response = await client.patch(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {token}"},
        json={"username": "new_username"},
    )

    assert response.status_code == 200
    assert response.json()["username"] == "new_username"


@pytest.mark.asyncio
async def test_update_to_existing_username_returns_conflict(client):
    token_one = await register_and_get_token(
        client,
        "first_user",
        "first@example.com",
    )

    await register_and_get_token(
        client,
        "second_user",
        "second@example.com",
    )

    response = await client.patch(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {token_one}"},
        json={"username": "second_user"},
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_search_users(client):
    token = await register_and_get_token(
        client,
        "hari_search",
        "hari_search@example.com",
    )

    await register_and_get_token(
        client,
        "harish_dev",
        "harish@example.com",
    )

    response = await client.get(
        "/api/v1/users/search",
        params={"q": "hari"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200

    data = response.json()
    assert data["total"] == 2
    assert len(data["users"]) == 2

    for user in data["users"]:
        assert "username" in user
        assert "email" not in user
        assert "hashed_password" not in user


@pytest.mark.asyncio
async def test_search_requires_authentication(client):
    response = await client.get(
        "/api/v1/users/search",
        params={"q": "hari"},
    )

    assert response.status_code == 401
