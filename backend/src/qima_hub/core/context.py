"""AgentContext 的真实实现：执行器跑任务时创建，交给子 Agent。"""

from __future__ import annotations

import shutil
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import structlog

from qima_hub.core.clock import Clock, system_clock
from qima_hub.sdk.context import AgentContext, AlertLevel
from qima_hub.sdk.errors import Cancelled, Fatal
from qima_hub.settings import Settings

if TYPE_CHECKING:
    from multiprocessing.synchronize import Event as ProcessEvent

    from sqlalchemy.orm import Session

    from qima_hub.core.engine import JobTicket
    from qima_hub.sdk.services import LLM


class JobContext(AgentContext):
    def __init__(
        self,
        ticket: JobTicket,
        *,
        settings: Settings,
        cancel_event: threading.Event | ProcessEvent,
        clock: Clock = system_clock,
        log: structlog.stdlib.BoundLogger | None = None,
        session_factory: Callable[[], Session] | None = None,
        llm_factory: Callable[[], LLM] | None = None,
    ) -> None:
        super().__init__(
            run_id=ticket.run_id,
            job_id=ticket.job_id,
            flow_id=ticket.flow_id,
            step=ticket.step,
            business_key=ticket.business_key,
            item_key=ticket.item_key,
            attempt=ticket.attempt,
            dry_run=ticket.dry_run,
            run_input=ticket.run_input,
            runs_on=ticket.runs_on,
            log=log,
        )
        self._agent = ticket.agent
        self._settings = settings
        self._cancel = cancel_event
        self._clock = clock
        self._session_factory = session_factory
        self._llm_factory = llm_factory
        self._session: Session | None = None
        self._llm: LLM | None = None
        self._work_dir: Path | None = None
        self.alerts: list[dict[str, Any]] = []

    def now(self) -> datetime:
        return self._clock()

    def alert(self, level: AlertLevel, title: str, body: str = "", *, key: str | None = None) -> None:
        self.alerts.append(
            {
                "level": level,
                "title": title,
                "body": body,
                "key": key or f"agent:{self._agent}:{title}",
            }
        )
        self.log.warning("子 Agent 发出告警", level=level, title=title)

    def check_cancelled(self) -> None:
        if self._cancel.is_set():
            raise Cancelled("收到停止指令")

    @property
    def work_dir(self) -> Path:
        if self._work_dir is None:
            self._work_dir = self._settings.work_dir / self.job_id
            self._work_dir.mkdir(parents=True, exist_ok=True)
        return self._work_dir

    @property
    def db(self) -> Session:
        if self.runs_on != "server":
            raise Fatal(
                "Windows 上的子 Agent 不能直接访问数据库：需要的数据请放进输入，结果放进输出，由服务器上的步骤写库"
            )
        if self._session is None:
            if self._session_factory is None:
                raise Fatal("这台执行器没有配置数据库")
            self._session = self._session_factory()
        return self._session

    @property
    def llm(self) -> LLM:
        if self._llm is None:
            if self._llm_factory is None:
                raise Fatal("没有配置大模型（QIMA_LLM_API_KEY）")
            self._llm = self._llm_factory()
        return self._llm

    def finish(self, *, success: bool) -> None:
        """任务结束：成功就提交数据库，失败就回滚；清理临时文件夹。"""
        try:
            if self._session is not None:
                if success:
                    self._session.commit()
                else:
                    self._session.rollback()
        finally:
            if self._session is not None:
                self._session.close()
                self._session = None
            if self._work_dir is not None:
                shutil.rmtree(self._work_dir, ignore_errors=True)
                self._work_dir = None
