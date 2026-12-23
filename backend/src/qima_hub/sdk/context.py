"""子 Agent 运行时拿到的 ctx。由主 Agent 创建；子 Agent 只用，不自己造。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

import structlog

from qima_hub.sdk.timeutil import to_riyadh

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from qima_hub.sdk.services import LLM

AlertLevel = Literal["info", "warning", "error", "critical"]


class AgentContext(ABC):
    """常用的几样：

    - ctx.log.info("说明", 字段=值)   写日志，自动带上流程、步骤、编号，不要用 print
    - ctx.dry_run                     预览模式：只读、只算，不发布、不写飞书、不发群消息
    - ctx.now() / ctx.now_riyadh()    现在的时间（UTC / 沙特），不要用 datetime.now()
    - ctx.check_cancelled()           长任务里每做完一小段调一次，收到「停」会自动抛 Cancelled
    - ctx.alert(级别, 标题, 内容)      发告警到飞书群（主 Agent 会去重、限流）
    - ctx.work_dir                    这次任务的临时文件夹，下载的视频放这里，任务结束后清理
    - ctx.db                          数据库（只有 runs_on="server" 的子 Agent 能用）
    - ctx.llm                         大模型（DeepSeek）
    - ctx.run_input                   整个流程启动时的输入（只读）
    """

    def __init__(
        self,
        *,
        run_id: str,
        job_id: str,
        flow_id: str,
        step: str,
        business_key: str,
        item_key: str = "",
        attempt: int = 1,
        dry_run: bool = False,
        run_input: Mapping[str, Any] | None = None,
        runs_on: str = "server",
        log: structlog.stdlib.BoundLogger | None = None,
    ) -> None:
        self.run_id = run_id
        self.job_id = job_id
        self.flow_id = flow_id
        self.step = step
        self.business_key = business_key
        self.item_key = item_key
        self.attempt = attempt
        self.dry_run = dry_run
        self.runs_on = runs_on
        self.run_input: Mapping[str, Any] = MappingProxyType(dict(run_input or {}))
        self.log: structlog.stdlib.BoundLogger = log or structlog.stdlib.get_logger("qima_hub.agent")

    @abstractmethod
    def now(self) -> datetime:
        """现在的时间，带时区（UTC）。"""

    def now_riyadh(self) -> datetime:
        return to_riyadh(self.now())

    @abstractmethod
    def alert(self, level: AlertLevel, title: str, body: str = "", *, key: str | None = None) -> None:
        """发告警。key 相同的告警 30 分钟内只发一次（默认用 子Agent名+标题 当 key）。"""

    @abstractmethod
    def check_cancelled(self) -> None:
        """收到「停」时抛 Cancelled。"""

    @property
    @abstractmethod
    def work_dir(self) -> Path:
        """这次任务专用的临时文件夹。"""

    @property
    @abstractmethod
    def db(self) -> Session:
        """数据库会话。子 Agent 成功返回后自动提交，抛错自动回滚。写数据一律按编号 upsert，可以重复执行。"""

    @property
    @abstractmethod
    def llm(self) -> LLM:
        """大模型客户端。"""
