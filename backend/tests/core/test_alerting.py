from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select

from qima_hub.core.alerting import (
    AlertDispatcher,
    AlertMessage,
    AlertSendError,
    FeishuWebhookSender,
    feishu_sign,
    raise_alert,
)
from qima_hub.core.models import AlertRecord
from qima_hub.core.runtime import Runtime


class Collector:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[AlertMessage] = []
        self.fail = fail

    def send(self, message: AlertMessage) -> None:
        if self.fail:
            raise AlertSendError("飞书挂了")
        self.sent.append(message)


def record(runtime: Runtime, key: str, level: str = "warning") -> None:
    with runtime.sessions.begin() as session:
        raise_alert(session, level=level, key=key, title=f"标题 {key}", body="内容", now=runtime.clock())


def test_同一件事只累计次数不刷屏(runtime: Runtime, clock) -> None:
    sender = Collector()
    dispatcher = AlertDispatcher(runtime.sessions, sender, clock, repeat_minutes=30)
    record(runtime, "k1")
    record(runtime, "k1")
    assert dispatcher.dispatch_once() == 1
    record(runtime, "k1")
    assert dispatcher.dispatch_once() == 0  # 30 分钟内不重复发
    clock.advance(minutes=31)
    assert dispatcher.dispatch_once() == 1  # 过了 30 分钟还在发生，再提醒一次
    assert sender.sent[-1].count == 3


def test_告警太多时合并成一条(runtime: Runtime, clock) -> None:
    sender = Collector()
    dispatcher = AlertDispatcher(runtime.sessions, sender, clock, max_per_round=3)
    for index in range(6):
        record(runtime, f"k{index}")
    dispatcher.dispatch_once()
    assert len(sender.sent) == 3
    assert "还有 4 条" in sender.sent[-1].title
    assert dispatcher.dispatch_once() == 0


def test_发送失败下轮重发_不影响业务(runtime: Runtime, clock) -> None:
    record(runtime, "k1", level="critical")
    AlertDispatcher(runtime.sessions, Collector(fail=True), clock).dispatch_once()
    with runtime.sessions() as session:
        alert = session.scalars(select(AlertRecord)).one()
        assert (alert.sent_at, alert.send_attempts) == (None, 1)
    sender = Collector()
    AlertDispatcher(runtime.sessions, sender, clock).dispatch_once()
    assert len(sender.sent) == 1


def test_飞书签名() -> None:
    assert feishu_sign("secret", 1700000000) == feishu_sign("secret", 1700000000)
    assert feishu_sign("secret", 1700000000) != feishu_sign("secret", 1700000001)


def test_飞书卡片格式_级别颜色_签名_失败报错(clock) -> None:
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        code = 0 if len(seen) == 1 else 19021
        return httpx.Response(200, json={"code": code, "msg": "sign match fail" if code else "success"})

    sender = FeishuWebhookSender(
        "https://open.feishu.cn/open-apis/bot/v2/hook/x",
        secret="s",
        keyword="QIMA",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    message = AlertMessage(
        "critical", "执行器离线", "详情", "monitor", 2, clock(), clock(), "http://hub/status"
    )
    sender.send(message)
    card = seen[0]["card"]
    assert card["header"]["template"] == "carmine"
    assert card["header"]["title"]["content"].startswith("QIMA 【严重】")
    assert "sign" in seen[0]
    assert "timestamp" in seen[0]
    with pytest.raises(AlertSendError, match="19021"):
        sender.send(message)
