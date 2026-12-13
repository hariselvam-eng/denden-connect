
import os
from importlib import import_module

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.session import get_db
from app.main import app as fastapi_app

# Register all SQLAlchemy models with Base.metadata.
import_module("app.models")


@pytest_asyncio.fixture
async def test_engine():
    database_url = os.environ.get("TEST_DATABASE_URL")

    if not database_url:
        raise RuntimeError(
            "TEST_DATABASE_URL must be set before running tests."
        )

    database_name = make_url(database_url).database

    if not database_name or not database_name.endswith("_test"):
        raise RuntimeError(
            "Tests must use a database whose name ends with '_test'."
        )

    engine = create_async_engine(
        database_url,
        pool_pre_ping=True,
    )

    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
            await connection.run_sync(Base.metadata.create_all)

        yield engine

    finally:
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.drop_all)
        finally:
            await engine.dispose()


@pytest_asyncio.fixture
async def client(test_engine):
    test_session_factory = async_sessionmaker(
        bind=test_engine,
        expire_on_commit=False,
    )

    async def override_get_db():
        async with test_session_factory() as session:
            yield session

    fastapi_app.dependency_overrides[get_db] = override_get_db
    previous_testing_state = getattr(fastapi_app.state, "testing", False)
    fastapi_app.state.testing = True

    try:
        transport = ASGITransport(app=fastapi_app)

        async with AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as test_client:
            yield test_client

    finally:
        fastapi_app.state.testing = previous_testing_state
        fastapi_app.dependency_overrides.clear()
