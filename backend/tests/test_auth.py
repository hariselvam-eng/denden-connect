
import pytest


REGISTER_DATA = {
    "username": "test_user",
    "email": "test_user@example.com",
    "password": "StrongPassword123!",
}


async def register_user(client):
    return await client.post(
        "/api/v1/auth/register",
        json=REGISTER_DATA,
    )


@pytest.mark.asyncio
async def test_register_user(client):
    response = await register_user(client)

    assert response.status_code == 201

    data = response.json()

    assert data["user"]["username"] == "test_user"
    assert data["user"]["email"] == "test_user@example.com"
    assert data["tokens"]["access_token"]
    assert data["tokens"]["refresh_token"]


@pytest.mark.asyncio
async def test_duplicate_registration(client):
    first = await register_user(client)
    second = await register_user(client)

    assert first.status_code == 201
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_login_with_username(client):
    await register_user(client)

    response = await client.post(
        "/api/v1/auth/login",
        json={
            "identifier": "test_user",
            "password": REGISTER_DATA["password"],
        },
    )

    assert response.status_code == 200
    assert response.json()["tokens"]["access_token"]


@pytest.mark.asyncio
async def test_login_with_email(client):
    await register_user(client)

    response = await client.post(
        "/api/v1/auth/login",
        json={
            "identifier": "test_user@example.com",
            "password": REGISTER_DATA["password"],
        },
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_wrong_password(client):
    await register_user(client)

    response = await client.post(
        "/api/v1/auth/login",
        json={
            "identifier": "test_user",
            "password": "WrongPassword123!",
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_authenticated_me(client):
    registration = await register_user(client)
    access_token = registration.json()["tokens"]["access_token"]

    response = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )

    assert response.status_code == 200
    assert response.json()["username"] == "test_user"


@pytest.mark.asyncio
async def test_me_without_token(client):
    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_refresh_rotation(client):
    registration = await register_user(client)
    old_refresh = registration.json()["tokens"]["refresh_token"]

    response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh},
    )

    assert response.status_code == 200

    new_refresh = response.json()["refresh_token"]

    assert new_refresh != old_refresh

    old_token_response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh},
    )

    assert old_token_response.status_code == 401

    # Reuse detection revokes all active refresh tokens for this user.
    new_token_response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": new_refresh},
    )

    assert new_token_response.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_refresh_token(client):
    registration = await register_user(client)
    refresh_token = registration.json()["tokens"]["refresh_token"]

    logout_response = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": refresh_token},
    )

    assert logout_response.status_code == 200

    refresh_response = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": refresh_token},
    )

    assert refresh_response.status_code == 401
