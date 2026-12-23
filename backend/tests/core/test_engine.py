"""主 Agent 的流转和失败处理规则。这些规则是整个系统稳定的基础，任何改动都必须让这里全部通过。"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from qhtest.agents import WORLD
from qima_hub.core.engine import ConflictError, EngineError, NotFoundError
from qima_hub.core.models import AgentState, AlertRecord, FlowRun, Job, ResourceLock, RunEvent
from qima_hub.core.runtime import Runtime

PUBLISH_INPUT = {"account": "TK01"}


def run_of(runtime: Runtime, run_id: str) -> FlowRun:
    with runtime.sessions() as session:
        run = session.get(FlowRun, run_id)
        assert run is not None
        return run


def jobs_of(runtime: Runtime, run_id: str, step: str | None = None) -> list[Job]:
    with runtime.sessions() as session:
        query = select(Job).where(Job.run_id == run_id)
        if step:
            query = query.where(Job.step == step)
        return list(session.scalars(query.order_by(Job.created_at, Job.visit, Job.item_key)))


def events_of(runtime: Runtime, run_id: str) -> list[RunEvent]:
    with runtime.sessions() as session:
        return list(session.scalars(select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.id)))


def alerts_of(runtime: Runtime) -> list[AlertRecord]:
    with runtime.sessions() as session:
        return list(session.scalars(select(AlertRecord).order_by(AlertRecord.id)))


def publish(runtime: Runtime, code: str, account: str = "TK01") -> str:
    return runtime.engine.start_run("publish", code, {"video_code": code, "account": account}).run_id


# ---------------------------------------------------------------- 正常流转
def test_正常流转到结束(runtime, drain) -> None:
    result = runtime.engine.start_run("simple", "AB-1210-01-TK26", {"value": "hello"})
    assert result.created
    drain()
    run = run_of(runtime, result.run_id)
    assert run.status == "succeeded"
    assert run.outputs["echo"] == {"value": "hello"}
    kinds = [event.kind for event in events_of(runtime, result.run_id)]
    assert kinds[0] == "run_started"
    assert kinds[-1] == "run_finished"


def test_同一业务编号只启动一次(runtime) -> None:
    first = runtime.engine.start_run("simple", "K1", {"value": "a"})
    second = runtime.engine.start_run("simple", "K1", {"value": "b"})
    assert first.created
    assert not second.created
    assert first.run_id == second.run_id


def test_按子Agent返回的结果分支走(runtime, drain) -> None:
    run_id = runtime.engine.start_run("simple", "K2", {"value": "skip"}).run_id
    drain()
    run = run_of(runtime, run_id)
    assert run.status == "succeeded"
    assert run.outputs["echo"] == {"value": "skipped"}


def test_没启用的流程不能启动(runtime) -> None:
    with pytest.raises(NotFoundError, match="没有启用"):
        runtime.engine.start_run("disabled", "K3")


def test_输入不合格时流程直接失败并告警(runtime) -> None:
    run_id = runtime.engine.start_run("publish", "V0", {"video_code": "V0"}).run_id
    run = run_of(runtime, run_id)
    assert run.status == "failed"
    assert "输入不符合" in (run.error or "")
    assert any(alert.key == f"run_failed:{run_id}" for alert in alerts_of(runtime))


def test_预览模式传给子Agent(runtime, drain) -> None:
    runtime.engine.start_run("simple", "K4", {"value": "a"}, dry_run=True)
    drain()
    assert WORLD["echo_dry_run"] == [True]


# ---------------------------------------------------------------- 重试
def test_可重试错误按退避时间自动重试(runtime, drain, clock) -> None:
    run_id = runtime.engine.start_run("retry", "R1", {"fail_times": 2}).run_id
    drain()
    job = jobs_of(runtime, run_id)[0]
    assert (job.status, job.attempt) == ("queued", 2)

    drain()  # 退避时间没到，不会再跑
    assert jobs_of(runtime, run_id)[0].attempt == 2

    clock.advance(seconds=10)
    drain()
    assert jobs_of(runtime, run_id)[0].attempt == 3

    clock.advance(seconds=20)
    drain()
    run = run_of(runtime, run_id)
    assert run.status == "succeeded"
    assert run.outputs["flaky"] == {"attempt": 3}


def test_重试次数用完流程失败并告警(runtime, drain, clock) -> None:
    run_id = runtime.engine.start_run("retry", "R2", {"fail_times": 9}).run_id
    for _ in range(3):
        drain()
        clock.advance(seconds=30)
    run = run_of(runtime, run_id)
    assert run.status == "failed"
    assert "试了 3 次" in (run.error or "")
    alert = next(alert for alert in alerts_of(runtime) if alert.key == f"run_failed:{run_id}")
    assert alert.level == "error"


# ---------------------------------------------------------------- 有外部动作的任务：绝不盲目重发
def test_结果不确定时不重发而是转去核实(runtime, drain) -> None:
    WORLD["publish:V1"] = "uncertain"
    run_id = publish(runtime, "V1")
    drain()
    assert run_of(runtime, run_id).status == "succeeded"
    assert WORLD["publish_calls"] == ["V1"]
    assert WORLD["verify_calls"] == ["V1"]
    upload = jobs_of(runtime, run_id, "upload")[0]
    assert (upload.status, upload.attempt) == ("uncertain", 1)


def test_程序崩溃按结果不确定处理_核实没找到才重发_有次数上限(runtime, drain) -> None:
    WORLD["publish:V2"] = "crash"
    run_id = publish(runtime, "V2")
    drain()
    run = run_of(runtime, run_id)
    assert run.status == "failed"
    assert "超过上限" in (run.error or "")
    assert WORLD["publish_calls"] == ["V2", "V2"]  # max_visits=2
    assert WORLD["verify_calls"] == ["V2", "V2"]


def test_需要人处理时等人_人点重试后继续(runtime, drain) -> None:
    WORLD["publish:V3"] = "login"
    run_id = publish(runtime, "V3")
    drain()
    upload = jobs_of(runtime, run_id, "upload")[0]
    assert upload.status == "waiting_human"
    assert run_of(runtime, run_id).status == "waiting_human"
    alert = next(alert for alert in alerts_of(runtime) if alert.key == f"human:{upload.id}")
    assert alert.status == "open"

    WORLD["publish:V3"] = "ok"
    runtime.engine.retry_job(upload.id, actor="小王")
    drain()
    assert run_of(runtime, run_id).status == "succeeded"
    assert next(a for a in alerts_of(runtime) if a.key == f"human:{upload.id}").status == "resolved"


def test_连续卡在页面同一步就熔断暂停_恢复后继续(runtime, drain, clock) -> None:
    WORLD["publish:V4"] = "page"
    WORLD["publish:V5"] = "page"
    first = publish(runtime, "V4", "TK01")
    second = publish(runtime, "V5", "TK02")
    drain()
    with runtime.sessions() as session:
        state = session.get(AgentState, "t_publish")
        assert state is not None
        assert state.paused
    assert any(a.key == "breaker:t_publish" and a.level == "critical" for a in alerts_of(runtime))

    clock.advance(seconds=600)
    drain()
    assert len(WORLD["publish_calls"]) == 2  # 暂停期间不再领任务

    WORLD["publish:V4"] = WORLD["publish:V5"] = "ok"
    runtime.engine.resume_agent("t_publish", actor="小王")
    drain()
    assert run_of(runtime, first).status == "succeeded"
    assert run_of(runtime, second).status == "succeeded"


# ---------------------------------------------------------------- 资源锁
def test_同一个账号同一时间只有一个任务(runtime) -> None:
    publish(runtime, "V6", "TK01")
    publish(runtime, "V7", "TK01")
    publish(runtime, "V8", "TK02")
    tickets = runtime.engine.claim("win-1", ["windows"], 10)
    accounts = sorted(ticket.input["account"] for ticket in tickets)
    assert accounts == ["TK01", "TK02"]


def test_并发上限(runtime) -> None:
    items = [{"id": key, "value": 1} for key in "abc"]
    runtime.engine.start_run("batch", "B1", {"items": items})
    assert len(runtime.engine.claim("w", ["server"], 10)) == 1


# ---------------------------------------------------------------- 执行器失联
def test_有外部动作的任务失联后先等宽限期_锁不释放_到期转核实(runtime, drain, clock) -> None:
    run_id = publish(runtime, "V9", "TK01")
    other = publish(runtime, "V10", "TK01")
    [ticket] = runtime.engine.claim("win-1", ["windows"], 10)
    assert ticket.input["video_code"] == "V9"

    clock.advance(seconds=61)
    runtime.engine.sweep()
    upload = jobs_of(runtime, run_id, "upload")[0]
    assert upload.status == "uncertain"
    assert runtime.engine.claim("win-1", ["windows"], 10) == []  # 锁还在，同账号的别的任务不能抢

    clock.advance(minutes=16)
    runtime.engine.sweep()
    assert run_of(runtime, run_id).current_step == "verify"
    drain()
    # 核实没找到（失联的那次其实没发出去）→ 重新上传一次；同账号的另一条在锁释放后正常发出
    assert run_of(runtime, run_id).status == "succeeded"
    assert run_of(runtime, other).status == "succeeded"
    assert sorted(WORLD["publish_calls"]) == ["V10", "V9"]


def test_失联的执行器在宽限期内回来_结果照收(runtime, clock) -> None:
    run_id = publish(runtime, "V11")
    [ticket] = runtime.engine.claim("win-1", ["windows"], 1)
    clock.advance(seconds=61)
    runtime.engine.sweep()
    beat = runtime.engine.heartbeat_job(ticket.job_id, "win-1")
    assert beat.ok
    assert jobs_of(runtime, run_id, "upload")[0].status == "running"
    runtime.engine.complete_job(ticket.job_id, "win-1", outcome="ok", output={"post_id": "p1"})
    assert run_of(runtime, run_id).current_step == "verify"


def test_没有外部动作的任务失联后直接重排(runtime, clock) -> None:
    run_id = runtime.engine.start_run("simple", "S1", {"value": "a"}).run_id
    runtime.engine.claim("w", ["server"], 1)
    clock.advance(seconds=61)
    runtime.engine.sweep()
    job = jobs_of(runtime, run_id)[0]
    assert (job.status, job.attempt, job.error_kind) == ("queued", 2, "lost")


def test_重复回报会被拒收(runtime) -> None:
    runtime.engine.start_run("simple", "S2", {"value": "a"})
    [ticket] = runtime.engine.claim("w", ["server"], 1)
    runtime.engine.complete_job(ticket.job_id, "w", outcome="ok", output={"value": "a"})
    with pytest.raises(ConflictError):
        runtime.engine.complete_job(ticket.job_id, "w", outcome="ok", output={"value": "a"})


def test_取消流程后正在跑的任务收到停止信号(runtime) -> None:
    run_id = publish(runtime, "V12")
    [ticket] = runtime.engine.claim("win-1", ["windows"], 1)
    runtime.engine.cancel_run(run_id, actor="小王", reason="先不发了")
    assert run_of(runtime, run_id).status == "cancelled"
    assert runtime.engine.heartbeat_job(ticket.job_id, "win-1").cancel_requested


# ---------------------------------------------------------------- 等待、逐项、稍后再查、启动子流程
def test_等人确认(runtime, drain) -> None:
    run_id = runtime.engine.start_run("approval", "A1", {"value": "v"}).run_id
    assert jobs_of(runtime, run_id)[0].status == "waiting"
    with pytest.raises(EngineError, match="可选的结果"):
        runtime.engine.signal(run_id, "approve", "maybe", actor="小王")
    runtime.engine.signal(run_id, "approve", "approved", {"comment": "可以"}, actor="小王")
    drain()
    run = run_of(runtime, run_id)
    assert run.status == "succeeded"
    assert run.outputs["approve"] == {"value": "v", "comment": "可以"}


def test_等待超时按timeout走(runtime, clock) -> None:
    run_id = runtime.engine.start_run("approval", "A2", {"value": "v"}).run_id
    clock.advance(minutes=61)
    runtime.engine.sweep()
    assert run_of(runtime, run_id).status == "failed"


def test_逐项处理_部分失败时汇总(runtime, drain) -> None:
    items = [{"id": "a", "value": 1}, {"id": "b", "value": -1}, {"id": "c", "value": 3}]
    run_id = runtime.engine.start_run("batch", "B2", {"items": items}).run_id
    drain()
    run = run_of(runtime, run_id)
    assert run.status == "succeeded"
    summary = run.outputs["items"]
    assert (summary["total"], summary["succeeded"]) == (3, 2)
    assert [item["item_key"] for item in summary["failed"]] == ["b"]


def test_条件没满足时稍后再查_不算失败次数(runtime, drain, clock) -> None:
    run_id = runtime.engine.start_run("waitfile", "W1", {"video_code": "W1"}).run_id
    drain()
    clock.advance(seconds=60)
    drain()
    job = jobs_of(runtime, run_id)[0]
    assert (job.status, job.attempt) == ("queued", 1)
    assert sum(1 for e in events_of(runtime, run_id) if e.kind == "job_not_ready") == 1

    WORLD["file:W1"] = True
    clock.advance(seconds=60)
    drain()
    assert run_of(runtime, run_id).status == "succeeded"


def test_条件一直不满足_超过最长等待就失败(runtime, drain, clock) -> None:
    run_id = runtime.engine.start_run("waitfile", "W2", {"video_code": "W2"}).run_id
    drain()
    clock.advance(minutes=31)
    drain()
    run = run_of(runtime, run_id)
    assert run.status == "failed"
    assert "等了 30 分钟" in (run.error or "")


def test_子Agent可以启动别的流程_重复启动无副作用(runtime, drain) -> None:
    runtime.engine.start_run("simple", "P1", {"value": "spawn-1"})
    runtime.engine.start_run("simple", "P2", {"value": "spawn-1"})
    drain()
    with runtime.sessions() as session:
        children = list(session.scalars(select(FlowRun).where(FlowRun.flow_id == "child")))
    assert [child.business_key for child in children] == ["child-spawn-1"]
    assert children[0].status == "succeeded"


def test_流程结束后锁全部释放(runtime, drain) -> None:
    publish(runtime, "V13")
    drain()
    with runtime.sessions() as session:
        assert session.scalars(select(ResourceLock)).all() == []


def test_子Agent可以让等待中的流程继续(runtime, drain) -> None:
    waiting = runtime.engine.start_run("approval", "A9", {"value": "v"}).run_id
    sender = runtime.engine.start_run("approver", "S9", {"target_key": "A9"}).run_id
    drain()
    assert run_of(runtime, sender).status == "succeeded"
    run = run_of(runtime, waiting)
    assert run.status == "succeeded"
    assert run.outputs["approve"] == {"value": "v", "by": "bot"}


def test_信号发给不在等待的流程_只记一笔不影响自己(runtime, drain) -> None:
    sender = runtime.engine.start_run("approver", "S10", {"target_key": "nobody"}).run_id
    drain()
    assert run_of(runtime, sender).status == "succeeded"
    skipped = [event for event in events_of(runtime, sender) if event.kind == "signal_skipped"]
    assert len(skipped) == 1
    assert "nobody" in skipped[0].message
