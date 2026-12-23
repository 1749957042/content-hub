"""执行器：断网时结果先存本机、联网后补发；真实子进程能跑通。"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select

from qima_hub.core.engine import JobHeartbeat, JobTicket
from qima_hub.core.models import FlowRun, WorkerNode
from qima_hub.core.runtime import Runtime
from qima_hub.core.worker import (
    EngineTransport,
    InlineExecutor,
    Outbox,
    SubprocessExecutor,
    TransportUnavailable,
    Worker,
)


class FlakyNetwork:
    """包一层 EngineTransport：down=True 时所有请求都像断网一样失败。"""

    def __init__(self, inner: EngineTransport) -> None:
        self.inner = inner
        self.down = False

    def _check(self) -> None:
        if self.down:
            raise TransportUnavailable("断网")

    def heartbeat(self, info: dict[str, Any]) -> dict[str, Any]:
        self._check()
        return self.inner.heartbeat(info)

    def claim(self, max_jobs: int) -> list[JobTicket]:
        self._check()
        return self.inner.claim(max_jobs)

    def job_heartbeat(self, job_id: str) -> JobHeartbeat:
        self._check()
        return self.inner.job_heartbeat(job_id)

    def complete(self, job_id: str, payload: dict[str, Any]) -> None:
        self._check()
        self.inner.complete(job_id, payload)

    def fail(self, job_id: str, payload: dict[str, Any]) -> None:
        self._check()
        self.inner.fail(job_id, payload)

    def alert(self, payload: dict[str, Any]) -> None:
        self._check()
        self.inner.alert(payload)


class DropAfterClaim(FlakyNetwork):
    """领到任务后马上断网：结果交不上去。"""

    def claim(self, max_jobs: int) -> list[JobTicket]:
        tickets = super().claim(max_jobs)
        if tickets:
            self.down = True
        return tickets


def test_断网时结果存进待发箱_联网后补发(runtime: Runtime) -> None:
    network = DropAfterClaim(EngineTransport(runtime.engine, "win-1", ["server"], "v"))
    outbox = Outbox(runtime.settings.outbox_dir)
    worker = Worker(
        network,
        InlineExecutor(runtime.settings, resolve=runtime.registry.get),
        worker_id="win-1",
        concurrency=1,
        poll_seconds=0,
        outbox=outbox,
    )
    run_id = runtime.engine.start_run("simple", "O1", {"value": "a"}).run_id
    worker.run_once()
    assert outbox.count() == 1

    network.down = False
    worker.run_once()  # 心跳恢复 → 补发
    assert outbox.count() == 0
    with runtime.sessions() as session:
        run = session.get(FlowRun, run_id)
        assert run is not None
        assert run.status == "succeeded"


def test_执行器心跳登记在线(runtime: Runtime) -> None:
    worker = Worker(
        EngineTransport(runtime.engine, "win-9", ["windows"], "v"),
        InlineExecutor(runtime.settings, resolve=runtime.registry.get),
        worker_id="win-9",
        concurrency=1,
        poll_seconds=0,
        outbox=Outbox(runtime.settings.outbox_dir),
    )
    worker.run_once()
    with runtime.sessions() as session:
        node = session.scalars(select(WorkerNode).where(WorkerNode.id == "win-9")).one()
        assert node.capabilities == ["windows"]


@pytest.mark.slow
def test_真实子进程能跑通子Agent(settings) -> None:
    """用 python -m qima_hub.core.jobrunner 跑真正的 demo_greeter，验证子进程这条路在本机可用。"""
    executor = SubprocessExecutor(settings)
    ticket = JobTicket(
        job_id="subprocess-test",
        run_id="r",
        flow_id="demo",
        step="greet",
        agent="demo_greeter",
        item_key="",
        attempt=1,
        input={"name": "小王"},
        run_input={},
        business_key="K",
        dry_run=True,
        timeout_seconds=60,
        lease_seconds=60,
        side_effects="none",
        runs_on="server",
    )
    running = executor.start(ticket)
    running.handle.wait(timeout=60)
    report = executor.poll(running)
    assert report is not None
    assert report["status"] == "succeeded", report
    assert "小王" in report["output"]["message"]


def test_停止信号用文件在进程间传递(settings) -> None:
    from qima_hub.core.jobrunner import FileEvent

    settings.work_dir.mkdir(parents=True, exist_ok=True)
    event = FileEvent(settings.work_dir / "cancel-flag")
    assert not event.is_set()
    event.set()
    assert event.is_set()
