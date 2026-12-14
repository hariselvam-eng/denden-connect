import pytest
from fastapi import FastAPI
from starlette.requests import Request

from app.middleware import rate_limit as rate_limit_module
from app.middleware.rate_limit import RateLimitMiddleware
from app.schemas.conversation import (
    GroupConversationCreate,
    UpdateConversationRequest,
)


def test_group_title_is_trimmed():
    payload = GroupConversationCreate(
        title="  project team  ",
        participant_ids=["11111111-1111-1111-1111-111111111111"],
    )
    assert payload.title == "project team"


@pytest.mark.parametrize(
    "model,data",
    [
        (
            GroupConversationCreate,
            {
                "title": "   ",
                "participant_ids": ["11111111-1111-1111-1111-111111111111"],
            },
        ),
        (UpdateConversationRequest, {"title": "   "}),
    ],
)
def test_blank_group_titles_are_rejected(model, data):
    with pytest.raises(ValueError):
        model(**data)


@pytest.mark.asyncio
async def test_http_rate_limiter_returns_503_when_redis_is_unavailable(monkeypatch):
    async def unavailable(*args, **kwargs):
        raise RuntimeError("redis offline")

    monkeypatch.setattr(rate_limit_module.redis_client, "eval", unavailable)

    app = FastAPI()
    middleware = RateLimitMiddleware(app)

    scope = {
        "type": "http",
        "app": app,
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": [],
        "query_string": b"",
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 12345),
        "scheme": "http",
        "http_version": "1.1",
    }
    request = Request(scope)

    async def call_next(_request):
        raise AssertionError("Request must not bypass the unavailable limiter")

    response = await middleware.dispatch(request, call_next)
    assert response.status_code == 503
