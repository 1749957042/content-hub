"""定时启动流程：backend/workflows/schedules.yaml。时间一律按沙特时间写。

两种写法：
- at: ["01:00"]          每天这些时间点（可加 weekdays: [mon, thu]）
- every_minutes: 10      每隔多少分钟（从每天 00:00 开始对齐；可加 between: ["08:00", "18:00"]）

不用记「上次跑没跑」：每个时间点生成固定的业务编号（如 daily_data-2026-12-22-0100），同一个编号只会启动一次。
主 Agent 重启后，错过的时间点在 catchup_minutes 之内会补跑（at 默认 6 小时，every_minutes 默认一个间隔）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from qima_hub.core.clock import Clock
from qima_hub.core.engine import Engine, EngineError
from qima_hub.core.flows import FlowCatalog
from qima_hub.core.logs import get_logger
from qima_hub.sdk.timeutil import RIYADH, to_riyadh

log = get_logger(__name__)
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
TIME_TEXT = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _parse_time(text: str) -> time:
    match = TIME_TEXT.match(text)
    if not match:
        raise ValueError(f"时间「{text}」要写成 HH:MM，如 01:00、18:30")
    return time(int(match.group(1)), int(match.group(2)))


class ScheduleDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str = ""
    flow: str
    at: list[str] | None = None
    every_minutes: int | None = Field(default=None, ge=1, le=1440)
    between: tuple[str, str] | None = None
    weekdays: list[Weekday] | None = None
    key: str = "{flow}-{date}-{time}"
    input: dict[str, Any] = Field(default_factory=dict)
    catchup_minutes: int | None = Field(default=None, ge=1)
    enabled: bool = True
    environments: list[Literal["dev", "test", "prod"]] | None = None

    @model_validator(mode="after")
    def _check(self) -> ScheduleDef:
        if (self.at is None) == (self.every_minutes is None):
            raise ValueError("at 和 every_minutes 必须写一个，且只能写一个")
        for text in self.at or []:
            _parse_time(text)
        if self.between is not None:
            if self.every_minutes is None:
                raise ValueError("between 只能和 every_minutes 一起用")
            start, end = (_parse_time(item) for item in self.between)
            if start > end:
                raise ValueError("between 的开始时间要早于结束时间")
        try:
            self.key.format(flow="f", schedule="s", date="d", time="t")
        except (KeyError, IndexError, ValueError) as error:
            raise ValueError(f"key 里只能用 {{flow}} {{schedule}} {{date}} {{time}}：{error}") from error
        return self

    def available_in(self, env: str) -> bool:
        return self.environments is None or env in self.environments

    def due_slots(self, now: datetime) -> list[datetime]:
        """现在（沙特时间）应该已经触发、且还在补跑窗口内的时间点。"""
        now = to_riyadh(now)
        if self.at:
            catchup = timedelta(minutes=self.catchup_minutes or 360)
            slots = []
            for offset in (-1, 0):
                day = (now + timedelta(days=offset)).date()
                if self.weekdays and WEEKDAYS[day.weekday()] not in self.weekdays:
                    continue
                for text in self.at:
                    moment = datetime.combine(day, _parse_time(text), tzinfo=RIYADH)
                    if now - catchup < moment <= now:
                        slots.append(moment)
            return sorted(slots)
        interval = self.every_minutes or 60
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        minutes = int((now - midnight).total_seconds() // 60)
        slot = midnight + timedelta(minutes=minutes - minutes % interval)
        if self.weekdays and WEEKDAYS[slot.weekday()] not in self.weekdays:
            return []
        if self.between is not None:
            start, end = (_parse_time(item) for item in self.between)
            if not start <= slot.time() <= end:
                return []
        catchup = timedelta(minutes=self.catchup_minutes or interval)
        return [slot] if now - catchup < slot <= now else []

    def business_key(self, slot: datetime) -> str:
        local = to_riyadh(slot)
        return self.key.format(
            flow=self.flow,
            schedule=self.id,
            date=local.date().isoformat(),
            time=local.strftime("%H%M"),
        )


@dataclass(frozen=True)
class ScheduleProblem:
    level: Literal["error", "warning"]
    message: str


def load_schedules(
    path: Path, catalog: FlowCatalog | None = None
) -> tuple[list[ScheduleDef], list[ScheduleProblem]]:
    if not path.exists():
        return [], []
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:
        return [], [ScheduleProblem("error", f"{path.name} 不是合法的 YAML：{error}")]
    items = raw.get("schedules") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return [], [ScheduleProblem("error", f"{path.name} 最外层应该是 schedules: 列表")]
    schedules: list[ScheduleDef] = []
    problems: list[ScheduleProblem] = []
    seen: set[str] = set()
    for index, item in enumerate(items, start=1):
        try:
            schedule = ScheduleDef.model_validate(item)
        except ValidationError as error:
            details = "；".join(f"{'.'.join(map(str, e['loc']))}：{e['msg']}" for e in error.errors())
            problems.append(ScheduleProblem("error", f"第 {index} 个定时任务格式不对：{details}"))
            continue
        if schedule.id in seen:
            problems.append(ScheduleProblem("error", f"定时任务 id「{schedule.id}」重复了"))
            continue
        seen.add(schedule.id)
        if catalog is not None and schedule.enabled:
            reason = catalog.inactive_reason(schedule.flow)
            if reason is not None:
                message = f"定时任务「{schedule.id}」暂不生效：流程「{schedule.flow}」{reason}"
                problems.append(ScheduleProblem("warning", message))
        schedules.append(schedule)
    return schedules, problems


class Scheduler:
    def __init__(self, engine: Engine, schedules: list[ScheduleDef], *, env: str, clock: Clock) -> None:
        self.engine = engine
        self.schedules = schedules
        self.env = env
        self.clock = clock

    def tick(self) -> list[str]:
        now = to_riyadh(self.clock())
        started: list[str] = []
        for schedule in self.schedules:
            if not schedule.enabled or not schedule.available_in(self.env):
                continue
            if not self.engine.catalog.is_active(schedule.flow):
                continue
            for slot in schedule.due_slots(now):
                payload = {**schedule.input, "scheduled_at": slot.isoformat()}
                try:
                    result = self.engine.start_run(
                        schedule.flow,
                        schedule.business_key(slot),
                        payload,
                        started_by=f"schedule:{schedule.id}",
                    )
                except EngineError as error:
                    log.error("定时启动流程失败", schedule=schedule.id, error=str(error))
                    continue
                if result.created:
                    started.append(result.run_id)
        return started
