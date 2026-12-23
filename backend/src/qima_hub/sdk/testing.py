"""写子 Agent 测试用的工具：假的 ctx、假的大模型、内存数据库。测试里不连真实的飞书、平台、大模型。

from qima_hub.sdk.testing import FakeContext, FakeLLM, run_agent

result = run_agent(MyAgent, {"video_code": "AB-1210-01-TK26"}, FakeContext(dry_run=True))
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeVar

from pydantic import BaseModel

from qima_hub.sdk.agent import Agent, serialize_result
from qima_hub.sdk.context import AgentContext, AlertLevel
from qima_hub.sdk.errors import Cancelled, Fatal
from qima_hub.sdk.result import Result

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from qima_hub.sdk.services import LLM

ModelT = TypeVar("ModelT", bound=BaseModel)


class FakeLLM:
    """按顺序返回准备好的回复。replies 里可以放字符串或 dict。"""

    def __init__(self, replies: list[Any] | None = None) -> None:
        self.replies = list(replies or [])
        self.prompts: list[str] = []

    def _next(self) -> Any:
        if not self.replies:
            raise AssertionError("FakeLLM 没有准备好回复：FakeLLM(replies=[...])")
        return self.replies.pop(0)

    def chat(self, prompt: str, *, system: str = "", temperature: float = 0.3) -> str:
        self.prompts.append(prompt)
        reply = self._next()
        return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)

    def structured(
        self,
        prompt: str,
        schema: type[ModelT],
        *,
        system: str = "",
        temperature: float = 0.0,
    ) -> ModelT:
        self.prompts.append(prompt)
        reply = self._next()
        if isinstance(reply, str):
            return schema.model_validate_json(reply)
        return schema.model_validate(reply)


class FakeContext(AgentContext):
    def __init__(
        self,
        *,
        dry_run: bool = False,
        run_input: Mapping[str, Any] | None = None,
        now: datetime | None = None,
        llm: LLM | None = None,
        session: Session | None = None,
        attempt: int = 1,
        business_key: str = "test-key",
        item_key: str = "",
        runs_on: str = "server",
        cancelled: bool = False,
    ) -> None:
        super().__init__(
            run_id="test-run",
            job_id="test-job",
            flow_id="test-flow",
            step="test-step",
            business_key=business_key,
            item_key=item_key,
            attempt=attempt,
            dry_run=dry_run,
            run_input=run_input,
            runs_on=runs_on,
        )
        self._now = now or datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
        self._llm = llm
        self._session = session
        self._work_dir: Path | None = None
        self.cancelled = cancelled
        self.alerts: list[dict[str, Any]] = []

    def now(self) -> datetime:
        return self._now

    def alert(self, level: AlertLevel, title: str, body: str = "", *, key: str | None = None) -> None:
        self.alerts.append({"level": level, "title": title, "body": body, "key": key})

    def check_cancelled(self) -> None:
        if self.cancelled:
            raise Cancelled("测试：收到停止指令")

    @property
    def work_dir(self) -> Path:
        if self._work_dir is None:
            self._work_dir = Path(tempfile.mkdtemp(prefix="qima-test-"))
        return self._work_dir

    @property
    def db(self) -> Session:
        if self.runs_on != "server":
            raise Fatal("Windows 上的子 Agent 不能直接访问数据库")
        if self._session is None:
            raise AssertionError("这个测试没有准备数据库：FakeContext(session=make_test_session())")
        return self._session

    @property
    def llm(self) -> LLM:
        if self._llm is None:
            raise AssertionError("这个测试没有准备大模型：FakeContext(llm=FakeLLM(replies=[...]))")
        return self._llm


def make_test_session() -> Session:
    """内存数据库，主 Agent 和业务的表都建好了。给要读写数据库的子 Agent 测试用。"""
    from sqlalchemy.orm import Session

    import qima_hub.core.models
    import qima_hub.domain.models  # noqa: F401 - 注册业务表
    from qima_hub.core.db import Base, create_db_engine

    engine = create_db_engine("sqlite://")
    Base.metadata.create_all(engine)
    return Session(engine)


def run_agent(agent_cls: type[Agent], data: Mapping[str, Any], ctx: FakeContext | None = None) -> Result:
    """测试里跑一次子 Agent，和主 Agent 一样：校验输入 → run() → 校验输出。"""
    context = ctx or FakeContext(runs_on=agent_cls.runs_on)
    parsed = agent_cls.input_model.model_validate(dict(data))
    result = agent_cls().run(parsed, context)
    serialize_result(agent_cls, result)
    return result
