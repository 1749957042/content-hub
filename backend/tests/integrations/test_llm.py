from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel

from qima_hub.integrations.llm import DeepSeekLLM
from qima_hub.sdk import Fatal, Retryable


class Title(BaseModel):
    title_ar: str
    title_zh: str


def make_llm(replies: list[httpx.Response]) -> tuple[DeepSeekLLM, list[dict]]:
    sent: list[dict] = []
    queue = iter(replies)

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return next(queue)

    llm = DeepSeekLLM("key", client=httpx.Client(transport=httpx.MockTransport(handler)))
    return llm, sent


def reply(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}], "usage": {}})


def test_按格式返回并校验() -> None:
    llm, sent = make_llm([reply('{"title_ar": "عنوان", "title_zh": "标题"}')])
    result = llm.structured("翻译标题", Title)
    assert result.title_zh == "标题"
    assert sent[0]["response_format"] == {"type": "json_object"}


def test_格式不对会让模型改一次() -> None:
    llm, sent = make_llm([reply('{"title_ar": "x"}'), reply('{"title_ar": "x", "title_zh": "y"}')])
    assert llm.structured("翻译", Title).title_zh == "y"
    assert "不符合格式" in sent[1]["messages"][-1]["content"]


def test_两次都不对抛可重试() -> None:
    llm, _ = make_llm([reply("{}"), reply("{}")])
    with pytest.raises(Retryable):
        llm.structured("翻译", Title)


def test_密钥不对直接失败() -> None:
    llm, _ = make_llm([httpx.Response(401, json={})])
    with pytest.raises(Fatal, match="密钥"):
        llm.chat("你好")
