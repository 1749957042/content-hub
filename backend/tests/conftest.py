from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

import qima_hub.domain.models  # noqa: F401 - 注册业务表
from qhtest.agents import TEST_AGENTS, WORLD
from qhtest.flows import write_workflows
from qima_hub.core.clock import FrozenClock
from qima_hub.core.db import Base
from qima_hub.core.registry import Registry
from qima_hub.core.runtime import Runtime, build_runtime
from qima_hub.core.worker import EngineTransport, InlineExecutor, Outbox, Worker
from qima_hub.settings import Settings

# 2026-12-22 09:00 沙特时间
START = datetime(2026, 12, 22, 6, 0, tzinfo=UTC)
# 默认用内存 SQLite；设置 QIMA_TEST_DATABASE_URL 就在真实 PostgreSQL 上跑（CI 会跑一遍）
TEST_DATABASE_URL = os.environ.get("QIMA_TEST_DATABASE_URL", "sqlite://")


@pytest.fixture(autouse=True)
def _clean_world() -> Iterator[None]:
    WORLD.clear()
    yield
    WORLD.clear()


@pytest.fixture
def settings(tmp_path) -> Settings:  # type: ignore[no-untyped-def]
    return Settings(
        _env_file=None,
        env="test",
        database_url=TEST_DATABASE_URL,
        log_dir=tmp_path / "logs",
        work_dir=tmp_path / "work",
        outbox_dir=tmp_path / "outbox",
        workflows_dir=write_workflows(tmp_path / "workflows"),
        public_url="http://hub.test",
        worker_tokens="win-1:token-1",
        internal_token="internal-1",
        lease_seconds=60,
        uncertain_grace_minutes=15,
        breaker_threshold=2,
    )


@pytest.fixture
def clock() -> FrozenClock:
    return FrozenClock(START)


@pytest.fixture
def runtime(settings: Settings, clock: FrozenClock) -> Iterator[Runtime]:
    built = build_runtime(settings, clock=clock, registry=Registry(TEST_AGENTS))
    if built.db_engine.dialect.name != "sqlite":
        Base.metadata.drop_all(built.db_engine)  # 真实数据库：每个测试从空库开始
    Base.metadata.create_all(built.db_engine)
    yield built
    built.db_engine.dispose()


class Drain:
    """用真实的执行器代码（EngineTransport + 同步执行）把能跑的任务都跑完。"""

    def __init__(self, runtime: Runtime, worker_id: str = "win-1") -> None:
        self.runtime = runtime
        self.worker = Worker(
            EngineTransport(runtime.engine, worker_id, ["server", "windows"], runtime.version),
            InlineExecutor(runtime.settings, resolve=runtime.registry.get),
            worker_id=worker_id,
            concurrency=10,
            poll_seconds=0,
            outbox=Outbox(runtime.settings.outbox_dir),
        )

    def __call__(self, rounds: int = 20) -> None:
        for _ in range(rounds):
            if not self.worker.run_once():
                return


@pytest.fixture
def drain(runtime: Runtime) -> Drain:
    return Drain(runtime)
