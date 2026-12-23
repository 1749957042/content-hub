"""告警：先写进 core_alerts 表，再由主 Agent 的发送循环统一发到飞书群。

为什么不直接发：
1. 同一件事 30 分钟内只发一次（同一个 key 只累计次数），不会刷屏
2. 飞书发送失败会自动重发，发送失败不会影响业务流程
3. 每轮最多发几条，超过的合并成一条摘要（飞书机器人每分钟最多 100 条）
4. 所有进程（API、主 Agent、Windows 执行器）的告警都走同一个出口，页面上也能查到

级别：info 通知 / warning 警告（要人看一眼）/ error 错误（流程失败了）/ critical 严重（整条线停了）
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

import httpx
from sqlalchemy import case, select
from sqlalchemy.orm import Session, sessionmaker

from qima_hub.core.clock import Clock
from qima_hub.core.logs import get_logger
from qima_hub.core.models import AlertRecord
from qima_hub.sdk.context import AlertLevel
from qima_hub.sdk.timeutil import format_riyadh

LEVELS: tuple[AlertLevel, ...] = ("info", "warning", "error", "critical")
LEVEL_LABEL = {"info": "通知", "warning": "警告", "error": "错误", "critical": "严重"}
LEVEL_COLOR = {"info": "blue", "warning": "orange", "error": "red", "critical": "carmine"}
LEVEL_RANK: dict[str, int] = {level: rank for rank, level in enumerate(LEVELS)}

log = get_logger(__name__)


def raise_alert(
    session: Session,
    *,
    level: str,
    key: str,
    title: str,
    body: str = "",
    source: str = "engine",
    link: str | None = None,
    now: datetime,
) -> AlertRecord:
    """记一条告警。同一个 key 还没解决的，只累计次数、更新内容，不新建。"""
    if level not in LEVEL_RANK:
        level = "error"
    key = key[:200]
    record = session.scalar(
        select(AlertRecord)
        .where(AlertRecord.key == key, AlertRecord.status == "open")
        .order_by(AlertRecord.id.desc())
        .limit(1)
    )
    if record is not None:
        record.count += 1
        record.last_at = now
        record.body = body
        record.title = title[:200]
        if LEVEL_RANK[level] > LEVEL_RANK.get(record.level, 0):
            record.level = level
        return record
    record = AlertRecord(
        key=key,
        level=level,
        title=title[:200],
        body=body,
        source=source,
        link=link,
        status="open",
        count=1,
        sent_count=0,
        send_attempts=0,
        first_at=now,
        last_at=now,
    )
    session.add(record)
    session.flush()
    return record


def resolve_alerts(
    session: Session,
    *,
    key: str,
    by: str,
    now: datetime,
    notify_title: str | None = None,
) -> int:
    """把某个 key 的告警标为已解决。notify_title 有值且之前发出去过，就再发一条「已恢复」。"""
    records = session.scalars(
        select(AlertRecord).where(AlertRecord.key == key, AlertRecord.status == "open")
    ).all()
    was_sent = False
    for record in records:
        record.status = "resolved"
        record.resolved_at = now
        record.resolved_by = by
        was_sent = was_sent or record.sent_at is not None
    if records and notify_title and was_sent:
        raise_alert(
            session, level="info", key=f"{key}:resolved:{now.isoformat()}", title=notify_title, now=now
        )
    return len(records)


@dataclass(frozen=True)
class AlertMessage:
    level: str
    title: str
    body: str
    source: str
    count: int
    first_at: datetime
    last_at: datetime
    link: str | None = None


class AlertSender(Protocol):
    def send(self, message: AlertMessage) -> None: ...


class AlertSendError(Exception):
    pass


def feishu_sign(secret: str, timestamp: int) -> str:
    """飞书自定义机器人的签名校验（机器人设置里开了「签名校验」才需要）。"""
    string_to_sign = f"{timestamp}\n{secret}"
    digest = hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


class FeishuWebhookSender:
    """发到飞书群的自定义机器人（群设置 → 群机器人 → 添加自定义机器人，复制 Webhook 地址）。"""

    def __init__(
        self,
        webhook: str,
        *,
        secret: str | None = None,
        keyword: str = "",
        client: httpx.Client | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.webhook = webhook
        self.secret = secret
        self.keyword = keyword
        self.client = client or httpx.Client(timeout=timeout)

    def build_payload(self, message: AlertMessage, timestamp: int | None = None) -> dict[str, Any]:
        label = LEVEL_LABEL.get(message.level, message.level)
        prefix = f"{self.keyword} " if self.keyword else ""
        lines = [
            f"**级别**：{label}",
            f"**来源**：{message.source}",
            f"**时间**：{format_riyadh(message.last_at)}",
        ]
        if message.count > 1:
            lines.append(f"**次数**：{message.count} 次（首次 {format_riyadh(message.first_at)}）")
        if message.body:
            lines.append("")
            lines.append(message.body[:3000])
        elements: list[dict[str, Any]] = [
            {"tag": "div", "text": {"tag": "lark_md", "content": "\n".join(lines)}}
        ]
        if message.link:
            elements.append(
                {
                    "tag": "action",
                    "actions": [
                        {
                            "tag": "button",
                            "text": {"tag": "plain_text", "content": "去看看"},
                            "url": message.link,
                            "type": "primary",
                        }
                    ],
                }
            )
        payload: dict[str, Any] = {
            "msg_type": "interactive",
            "card": {
                "config": {"wide_screen_mode": True},
                "header": {
                    "title": {"tag": "plain_text", "content": f"{prefix}【{label}】{message.title}"[:200]},
                    "template": LEVEL_COLOR.get(message.level, "red"),
                },
                "elements": elements,
            },
        }
        if self.secret:
            ts = timestamp if timestamp is not None else int(time.time())
            payload["timestamp"] = str(ts)
            payload["sign"] = feishu_sign(self.secret, ts)
        return payload

    def send(self, message: AlertMessage) -> None:
        try:
            response = self.client.post(self.webhook, json=self.build_payload(message))
        except httpx.HTTPError as error:
            raise AlertSendError(f"连不上飞书：{error}") from error
        if response.status_code != 200:
            raise AlertSendError(f"飞书返回 HTTP {response.status_code}：{response.text[:200]}")
        try:
            data = response.json()
        except ValueError as error:
            raise AlertSendError(f"飞书返回的不是 JSON：{response.text[:200]}") from error
        code = data.get("code", data.get("StatusCode", 0))
        if code not in (0, None):
            raise AlertSendError(
                f"飞书拒绝了这条消息：code={code} {data.get('msg') or data.get('StatusMessage')}"
            )


class LogSender:
    """没配飞书 Webhook 时（本机开发），告警只写日志。"""

    def send(self, message: AlertMessage) -> None:
        log.warning(
            "告警（未配置飞书，只写日志）",
            level=message.level,
            title=message.title,
            body=message.body,
            count=message.count,
        )


class AlertDispatcher:
    """把还没发的告警发出去。只在主 Agent（engine）进程里跑一个，不会重复发。"""

    MAX_SEND_ATTEMPTS = 5

    def __init__(
        self,
        sessions: sessionmaker[Session],
        sender: AlertSender,
        clock: Clock,
        *,
        repeat_minutes: int = 30,
        max_per_round: int = 5,
    ) -> None:
        self.sessions = sessions
        self.sender = sender
        self.clock = clock
        self.repeat = timedelta(minutes=repeat_minutes)
        self.max_per_round = max(2, max_per_round)

    def _pending(self, session: Session, now: datetime) -> list[AlertRecord]:
        severity = case(
            {level: -rank for level, rank in LEVEL_RANK.items()},
            value=AlertRecord.level,
            else_=0,
        )
        candidates = session.scalars(
            select(AlertRecord)
            .where(AlertRecord.status == "open", AlertRecord.send_attempts < self.MAX_SEND_ATTEMPTS)
            .order_by(severity, AlertRecord.first_at)
            .limit(200)
        ).all()
        due = []
        for record in candidates:
            if record.sent_at is None or (
                record.count > record.sent_count and now - record.sent_at >= self.repeat
            ):
                due.append(record)
        return due

    def dispatch_once(self) -> int:
        now = self.clock()
        with self.sessions.begin() as session:
            pending = self._pending(session, now)
            snapshot = [
                (
                    record.id,
                    AlertMessage(
                        level=record.level,
                        title=record.title,
                        body=record.body,
                        source=record.source,
                        count=record.count,
                        first_at=record.first_at,
                        last_at=record.last_at,
                        link=record.link,
                    ),
                    record.count,
                )
                for record in pending
            ]
        if not snapshot:
            return 0

        to_send = snapshot
        summarized: list[int] = []
        if len(snapshot) > self.max_per_round:
            to_send = snapshot[: self.max_per_round - 1]
            rest = snapshot[self.max_per_round - 1 :]
            summarized = [alert_id for alert_id, _, _ in rest]
            titles = "\n".join(f"- 【{LEVEL_LABEL.get(m.level, m.level)}】{m.title}" for _, m, _ in rest[:15])
            more = f"\n……另外还有 {len(rest) - 15} 条" if len(rest) > 15 else ""
            summary = AlertMessage(
                level=max((m.level for _, m, _ in rest), key=lambda level: LEVEL_RANK.get(level, 0)),
                title=f"还有 {len(rest)} 条告警，已合并",
                body=f"{titles}{more}\n\n完整列表请到内容工厂「告警」页面查看。",
                source="engine",
                count=1,
                first_at=now,
                last_at=now,
            )
            to_send = [*to_send, (0, summary, 1)]

        sent = 0
        results: dict[int, tuple[bool, str | None, int]] = {}
        for alert_id, message, count in to_send:
            try:
                self.sender.send(message)
            except Exception as error:  # noqa: BLE001 - 发告警失败绝不能影响主流程，下一轮重发
                log.error("告警发送失败", title=message.title, error=str(error))
                results[alert_id] = (False, str(error)[:500], count)
                if alert_id == 0:
                    summarized = []
                continue
            sent += 1
            results[alert_id] = (True, None, count)

        with self.sessions.begin() as session:
            for alert_id, (ok, error_text, count) in results.items():
                if alert_id == 0:
                    continue
                record = session.get(AlertRecord, alert_id)
                if record is None:
                    continue
                if ok:
                    record.sent_at = now
                    record.sent_count = count
                    record.send_error = None
                else:
                    record.send_attempts += 1
                    record.send_error = error_text
            for alert_id in summarized:
                record = session.get(AlertRecord, alert_id)
                if record is not None:
                    record.sent_at = now
                    record.sent_count = record.count
        return sent


def build_sender(webhook: str | None, secret: str | None, keyword: str) -> AlertSender:
    if webhook:
        return FeishuWebhookSender(webhook, secret=secret, keyword=keyword)
    return LogSender()
