from __future__ import annotations

from datetime import datetime

from qima_hub.core.runtime import Runtime
from qima_hub.core.scheduler import ScheduleDef, Scheduler
from qima_hub.sdk.timeutil import RIYADH


def riyadh(hour: int, minute: int = 0, day: int = 22) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=RIYADH)


def test_每天定点_到点触发并能补跑() -> None:
    schedule = ScheduleDef(id="d", flow="f", at=["01:00"])
    assert schedule.due_slots(riyadh(0, 59)) == []  # 昨天 01:00 已经超出 6 小时补跑窗口
    assert schedule.due_slots(riyadh(1, 0)) == [riyadh(1, 0)]
    assert schedule.due_slots(riyadh(6, 59)) == [riyadh(1, 0)]
    assert schedule.due_slots(riyadh(7, 1)) == []


def test_每隔几分钟_只在时间段内() -> None:
    schedule = ScheduleDef(id="e", flow="f", every_minutes=10, between=("08:00", "18:00"))
    assert schedule.due_slots(riyadh(9, 17)) == [riyadh(9, 10)]
    assert schedule.due_slots(riyadh(7, 55)) == []
    assert schedule.due_slots(riyadh(18, 5)) == [riyadh(18, 0)]  # 18 点是最后一次（包含）
    assert schedule.due_slots(riyadh(18, 15)) == []


def test_业务编号按沙特时间() -> None:
    schedule = ScheduleDef(id="d", flow="daily_data", at=["01:00"])
    assert schedule.business_key(riyadh(1, 0)) == "daily_data-2026-12-22-0100"


def test_按星期() -> None:
    schedule = ScheduleDef(id="w", flow="f", at=["09:00"], weekdays=["mon"])
    assert schedule.due_slots(riyadh(9, 30)) == []  # 2026-12-22 是周二
    assert schedule.due_slots(riyadh(9, 30, day=21)) == [riyadh(9, 0, day=21)]


def test_定时启动_重复触发也只启动一次(runtime: Runtime, clock) -> None:
    clock.current = riyadh(1, 0, day=22).astimezone(clock.current.tzinfo)
    scheduler = Scheduler(runtime.engine, runtime.schedules, env="test", clock=clock)
    first = scheduler.tick()
    second = scheduler.tick()
    assert len(first) == 1
    assert second == []


def test_没启用的流程对应的定时任务只提醒(runtime: Runtime) -> None:
    levels = {problem.level for problem in runtime.schedule_problems}
    assert levels == {"warning"}
