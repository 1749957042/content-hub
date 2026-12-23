"""飞书客户端：不连真飞书，用 MockTransport 模拟各种返回。"""

from __future__ import annotations

import httpx
import pytest

from qima_hub.integrations.feishu import FeishuClient
from qima_hub.sdk import Fatal, NeedsHuman, Retryable


def make_client(handler) -> FeishuClient:  # type: ignore[no-untyped-def]
    return FeishuClient("app", "secret", client=httpx.Client(transport=httpx.MockTransport(handler)))


def token_response() -> httpx.Response:
    return httpx.Response(200, json={"code": 0, "tenant_access_token": "t-1", "expire": 7200})


def test_自动取令牌并翻页() -> None:
    pages = iter(
        [
            {"code": 0, "data": {"items": [{"record_id": "r1"}], "has_more": True, "page_token": "p2"}},
            {"code": 0, "data": {"items": [{"record_id": "r2"}], "has_more": False}},
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("tenant_access_token/internal"):
            return token_response()
        assert request.headers["Authorization"] == "Bearer t-1"
        return httpx.Response(200, json=next(pages))

    records = make_client(handler).list_records("app_token", "tbl")
    assert [record["record_id"] for record in records] == ["r1", "r2"]


def test_没权限要人处理() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("tenant_access_token/internal"):
            return token_response()
        return httpx.Response(200, json={"code": 91403, "msg": "forbidden"})

    with pytest.raises(NeedsHuman, match="协作者"):
        make_client(handler).request("GET", "/bitable/v1/apps/a/tables")


def test_凭证错误直接失败() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"code": 10014, "msg": "app secret invalid"})

    with pytest.raises(Fatal, match="凭证"):
        make_client(handler).tenant_token()


def test_一直限流最后抛可重试(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("qima_hub.integrations.feishu.time.sleep", lambda _seconds: None)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("tenant_access_token/internal"):
            return token_response()
        return httpx.Response(429)

    with pytest.raises(Retryable):
        make_client(handler).request("GET", "/x")
