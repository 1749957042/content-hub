"""主 Agent：按流程定义（workflows/flows/*.yaml）推动子 Agent 流转。

冻结区，运营团队不改。它负责：
1. 启动流程：同一个流程 + 同一个业务编号只会启动一次（重复启动是安全的）
2. 把每一步变成任务，交给能执行它的执行器（服务器 / Windows）
3. 按子 Agent 抛的错误类型统一处理：重试、稍后再查、等人、转核实、失败
4. 独占资源锁：同一个账号、同一个浏览器窗口，同一时间只有一个任务在用（跨电脑也成立）
5. 熔断：同一个子 Agent 连续卡在页面同一步，就自动暂停它
6. 执行器失联：有外部动作的任务绝不直接重发，先等它回来报告，等不到就转核实
7. 每一次流转都记流水账（core_run_events），出了事发告警
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from datetime import datetime, timedelta
from typing import Any, cast

from pydantic import ValidationError
from sqlalchemy import Table, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from qima_hub.core.alerting import raise_alert, resolve_alerts
from qima_hub.core.clock import Clock, system_clock
from qima_hub.core.db import new_id
from qima_hub.core.flows import (
    END,
    FAIL,
    RUN_INPUT,
    SPECIAL_TARGETS,
    FlowCatalog,
    FlowDef,
    FlowNotFound,
    StepDef,
)
from qima_hub.core.logs import get_logger
from qima_hub.core.models import (
    JOB_CANCELLED,
    JOB_FAILED,
    JOB_QUEUED,
    JOB_RUNNING,
    JOB_SKIPPED,
    JOB_SUCCEEDED,
    JOB_TERMINAL,
    JOB_UNCERTAIN,
    JOB_WAITING,
    JOB_WAITING_HUMAN,
    RUN_ACTIVE,
    RUN_CANCELLED,
    RUN_FAILED,
    RUN_RUNNING,
    RUN_SUCCEEDED,
    RUN_WAITING_HUMAN,
    AgentState,
    FlowRun,
    Job,
    ResourceLock,
    RunEvent,
    WorkerNode,
)
from qima_hub.core.registry import AgentNotFound, Registry

log = get_logger(__name__)

# 子 Agent 自己会抛的错误种类（见 sdk/errors.py），加上执行器补充的几种
AGENT_ERROR_KINDS = frozenset(
    {"retryable", "not_ready", "needs_human", "uncertain", "page_changed", "fatal", "cancelled"}
)
WORKER_ERROR_KINDS = frozenset(
    {"crash", "timeout", "lost", "invalid_output", "invalid_input", "agent_missing"}
)
KNOWN_ERROR_KINDS = AGENT_ERROR_KINDS | WORKER_ERROR_KINDS
MAX_DETAIL_CHARS = 8000


class EngineError(Exception):
    """调用主 Agent 的方式不对（参数错、状态不允许）。message 是给人看的中文。"""

    status_code = 400


class NotFoundError(EngineError):
    status_code = 404


class ConflictError(EngineError):
    status_code = 409


@dataclass(frozen=True)
class EngineOptions:
    lease_seconds: int = 120
    uncertain_grace_minutes: int = 15
    breaker_threshold: int = 2
    public_url: str = ""
    version: str = ""


@dataclass(frozen=True)
class StartResult:
    run_id: str
    created: bool


@dataclass(frozen=True)
class JobHeartbeat:
    ok: bool
    cancel_requested: bool


@dataclass(frozen=True)
class JobTicket:
    """交给执行器的一张任务单。执行器只看这张单子干活，不碰数据库。"""

    job_id: str
    run_id: str
    flow_id: str
    step: str
    agent: str
    item_key: str
    attempt: int
    input: dict[str, Any]
    run_input: dict[str, Any]
    business_key: str
    dry_run: bool
    timeout_seconds: int
    lease_seconds: int
    side_effects: str
    runs_on: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> JobTicket:
        return cls(**{item.name: data[item.name] for item in fields(cls)})


def _trim(details: dict[str, Any] | None) -> dict[str, Any] | None:
    if not details:
        return None
    trimmed: dict[str, Any] = {}
    for key, value in details.items():
        if isinstance(value, str) and len(value) > MAX_DETAIL_CHARS:
            trimmed[key] = value[-MAX_DETAIL_CHARS:]
        else:
            trimmed[key] = value
    return trimmed


def _short_validation(error: ValidationError) -> str:
    parts = []
    for item in error.errors()[:5]:
        location = ".".join(str(part) for part in item["loc"]) or "(整体)"
        parts.append(f"{location}：{item['msg']}")
    return "；".join(parts)


class Engine:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        registry: Registry,
        catalog: FlowCatalog,
        *,
        clock: Clock = system_clock,
        options: EngineOptions | None = None,
    ) -> None:
        self.sessions = sessions
        self.registry = registry
        self.catalog = catalog
        self.clock = clock
        self.options = options or EngineOptions()

    # ================================================================ 启动流程
    def start_run(
        self,
        flow_id: str,
        business_key: str,
        input: dict[str, Any] | None = None,
        *,
        dry_run: bool = False,
        started_by: str = "system",
    ) -> StartResult:
        try:
            flow = self.catalog.active(flow_id)
        except FlowNotFound as error:
            raise NotFoundError(str(error)) from error
        key = (business_key or "").strip()
        if not key or len(key) > 200:
            raise EngineError("业务编号（business_key）不能为空，最长 200 个字")
        with self.sessions.begin() as session:
            result = self._start_in_session(
                session, flow, key, dict(input or {}), dry_run=dry_run, started_by=started_by
            )
        if result.created:
            log.info("流程已启动", flow=flow_id, business_key=key, run_id=result.run_id, dry_run=dry_run)
        return result

    def _find_run(self, session: Session, flow_id: str, business_key: str) -> FlowRun | None:
        return session.scalar(
            select(FlowRun).where(FlowRun.flow_id == flow_id, FlowRun.business_key == business_key)
        )

    def _start_in_session(
        self,
        session: Session,
        flow: FlowDef,
        business_key: str,
        payload: dict[str, Any],
        *,
        dry_run: bool,
        started_by: str,
    ) -> StartResult:
        existing = self._find_run(session, flow.id, business_key)
        if existing is not None:
            return StartResult(existing.id, False)
        now = self.clock()
        run = FlowRun(
            id=new_id(),
            flow_id=flow.id,
            business_key=business_key,
            status=RUN_RUNNING,
            step_visit=0,
            input=payload,
            outputs={},
            dry_run=dry_run,
            started_by=started_by[:64],
            created_at=now,
            updated_at=now,
        )
        try:
            with session.begin_nested():
                session.add(run)
        except IntegrityError:
            existing = self._find_run(session, flow.id, business_key)
            if existing is None:
                raise
            return StartResult(existing.id, False)
        suffix = "（预览模式，不会产生外部动作）" if dry_run else ""
        self._event(session, run, "run_started", message=f"{started_by} 启动{suffix}", actor=started_by)
        self._enter_step(session, flow, run, flow.start, payload)
        return StartResult(run.id, True)

    # ================================================================ 进入某一步
    def _enter_step(
        self, session: Session, flow: FlowDef, run: FlowRun, step_name: str, data: dict[str, Any]
    ) -> None:
        now = self.clock()
        if step_name == END:
            self._finish_run(session, flow, run, RUN_SUCCEEDED)
            return
        if step_name == FAIL:
            previous = flow.step_title(run.current_step or "")
            self._finish_run(session, flow, run, RUN_FAILED, error=f"流程走到了 fail（上一步：{previous}）")
            return

        step = flow.steps[step_name]
        title = flow.step_title(step_name)
        visit = (
            session.scalar(select(func.max(Job.visit)).where(Job.run_id == run.id, Job.step == step_name))
            or 0
        ) + 1
        if visit > step.max_visits:
            message = f"「{title}」已经第 {visit} 次进入，超过上限 {step.max_visits} 次，为防止来回循环已停止"
            self._finish_run(session, flow, run, RUN_FAILED, error=message)
            return
        run.current_step = step_name
        run.step_visit = visit
        run.updated_at = now

        if step.type == "wait":
            deadline = now + timedelta(minutes=step.timeout_minutes) if step.timeout_minutes else None
            session.add(
                Job(
                    id=new_id(),
                    run_id=run.id,
                    flow_id=flow.id,
                    step=step_name,
                    visit=visit,
                    step_type="wait",
                    agent=None,
                    item_key="",
                    status=JOB_WAITING,
                    runs_on="signal",
                    side_effects="none",
                    priority=step.priority,
                    attempt=1,
                    max_attempts=1,
                    timeout_seconds=0,
                    input=data,
                    resources=[],
                    min_interval_seconds=0.0,
                    not_before=now,
                    deadline_at=deadline,
                    created_at=now,
                    updated_at=now,
                )
            )
            limit = f"，最长等 {step.timeout_minutes} 分钟" if step.timeout_minutes else ""
            self._event(session, run, "step_waiting", step=step_name, message=f"「{title}」开始等待{limit}")
            return

        try:
            info = self.registry.info(step.agent or "")
        except AgentNotFound as error:
            self._finish_run(session, flow, run, RUN_FAILED, error=f"「{title}」：{error}")
            return

        if step.type == "map":
            split = self._split_items(step, data)
            if isinstance(split, str):
                self._finish_run(session, flow, run, RUN_FAILED, error=f"「{title}」：{split}")
                return
            if not split:
                self._event(
                    session, run, "step_started", step=step_name, message=f"「{title}」列表是空的，直接往下走"
                )
                empty = {"results": [], "failed": [], "skipped": [], "total": 0, "succeeded": 0}
                self._route(session, flow, run, step_name, "ok", empty)
                return
            items = split
        else:
            items = [("", data)]

        prepared: list[tuple[str, dict[str, Any], list[str]]] = []
        for item_key, payload in items:
            label = f"（第「{item_key}」项）" if item_key else ""
            try:
                clean = info.cls.input_model.model_validate(payload).model_dump(mode="json")
            except ValidationError as error:
                message = (
                    f"「{title}」的输入不符合子 Agent「{info.name}」的要求{label}：{_short_validation(error)}"
                )
                self._finish_run(session, flow, run, RUN_FAILED, error=message)
                return
            try:
                resources = [template.format_map(clean)[:200] for template in step.exclusive]
            except (KeyError, ValueError, IndexError) as error:
                message = f"「{title}」的 exclusive 用到的字段在输入里没有{label}：{error}"
                self._finish_run(session, flow, run, RUN_FAILED, error=message)
                return
            prepared.append((item_key, clean, resources))

        for item_key, clean, resources in prepared:
            session.add(
                Job(
                    id=new_id(),
                    run_id=run.id,
                    flow_id=flow.id,
                    step=step_name,
                    visit=visit,
                    step_type=step.type,
                    agent=info.name,
                    item_key=item_key,
                    status=JOB_QUEUED,
                    runs_on=info.runs_on,
                    side_effects=info.side_effects,
                    priority=step.priority,
                    attempt=1,
                    max_attempts=step.retry.max_attempts or info.max_attempts,
                    timeout_seconds=step.timeout_seconds or info.timeout_seconds,
                    input=clean,
                    resources=resources,
                    max_concurrency=info.max_concurrency,
                    min_interval_seconds=info.min_interval_seconds,
                    not_before=now,
                    created_at=now,
                    updated_at=now,
                )
            )
        count = f"，共 {len(prepared)} 项" if step.type == "map" else ""
        where = "Windows 执行器" if info.runs_on == "windows" else "服务器执行器"
        self._event(
            session, run, "step_started", step=step_name, message=f"「{title}」开始{count}，交给{where}"
        )

    @staticmethod
    def _split_items(step: StepDef, data: dict[str, Any]) -> list[tuple[str, dict[str, Any]]] | str:
        sequence = data.get(step.map_over or "")
        if not isinstance(sequence, list):
            return f"要拆分输入里的「{step.map_over}」列表，但输入里没有这个列表"
        items: list[tuple[str, dict[str, Any]]] = []
        seen: set[str] = set()
        for index, item in enumerate(sequence, start=1):
            if not isinstance(item, dict) or step.item_key not in item:
                return f"列表第 {index} 项缺少「{step.item_key}」字段"
            key = str(item[step.item_key])[:200]
            if key in seen:
                return f"列表里「{step.item_key}」={key} 出现了两次"
            seen.add(key)
            items.append((key, item))
        return items

    # ================================================================ 执行器领任务
    def claim(self, worker_id: str, capabilities: list[str], max_jobs: int) -> list[JobTicket]:
        if max_jobs <= 0 or not capabilities:
            return []
        now = self.clock()
        lease = timedelta(seconds=self.options.lease_seconds)
        with self.sessions.begin() as session:
            worker = session.get(WorkerNode, worker_id)
            if worker is not None and not worker.enabled:
                return []
            paused = set(session.scalars(select(AgentState.name).where(AgentState.paused.is_(True))))
            candidates = session.scalars(
                select(Job)
                .where(Job.status == JOB_QUEUED, Job.runs_on.in_(capabilities), Job.not_before <= now)
                .order_by(Job.priority, Job.not_before, Job.created_at)
                .limit(max_jobs * 10 + 20)
                .with_for_update(skip_locked=True)
            ).all()
            last_started: dict[str, datetime | None] = {}
            claimed: list[Job] = []
            for job in candidates:
                if len(claimed) >= max_jobs:
                    break
                if job.agent in paused:
                    continue
                if job.agent and job.min_interval_seconds > 0:
                    if job.agent not in last_started:
                        last_started[job.agent] = session.scalar(
                            select(func.max(Job.started_at)).where(Job.agent == job.agent)
                        )
                    last = last_started[job.agent]
                    if last is not None and now - last < timedelta(seconds=job.min_interval_seconds):
                        continue
                if not self._acquire_locks(session, job, now):
                    continue
                job.status = JOB_RUNNING
                job.lease_owner = worker_id
                job.lease_expires_at = now + lease
                job.started_at = now
                job.updated_at = now
                job.cancel_requested = False
                if job.agent:
                    last_started[job.agent] = now
                claimed.append(job)
            if not claimed:
                return []
            run_ids = {job.run_id for job in claimed}
            runs = {run.id: run for run in session.scalars(select(FlowRun).where(FlowRun.id.in_(run_ids)))}
            tickets = [
                JobTicket(
                    job_id=job.id,
                    run_id=job.run_id,
                    flow_id=job.flow_id,
                    step=job.step,
                    agent=job.agent or "",
                    item_key=job.item_key,
                    attempt=job.attempt,
                    input=dict(job.input or {}),
                    run_input=dict(runs[job.run_id].input or {}),
                    business_key=runs[job.run_id].business_key,
                    dry_run=runs[job.run_id].dry_run,
                    timeout_seconds=job.timeout_seconds,
                    lease_seconds=self.options.lease_seconds,
                    side_effects=job.side_effects,
                    runs_on=job.runs_on,
                )
                for job in claimed
            ]
        for ticket in tickets:
            log.info(
                "任务已领取",
                worker=worker_id,
                job_id=ticket.job_id,
                agent=ticket.agent,
                attempt=ticket.attempt,
            )
        return tickets

    def _try_lock(self, session: Session, key: str, job_id: str, expires: datetime) -> bool:
        # 直接对表插入 + RETURNING 判断有没有抢到：不依赖 rowcount（PostgreSQL 的 ORM 插入拿不到可靠的 rowcount）
        table = cast(Table, ResourceLock.__table__)
        values = {"key": key, "job_id": job_id, "expires_at": expires}
        if session.get_bind().dialect.name == "postgresql":
            statement: Any = pg_insert(table).values(**values).on_conflict_do_nothing()
        else:
            statement = sqlite_insert(table).values(**values).on_conflict_do_nothing()
        return session.execute(statement.returning(table.c.key)).first() is not None

    def _acquire_locks(self, session: Session, job: Job, now: datetime) -> bool:
        keys = list(job.resources or [])
        slots = (
            [f"agent:{job.agent}#{index}" for index in range(job.max_concurrency or 0)] if job.agent else []
        )
        if not keys and not slots:
            return True
        expires = now + timedelta(seconds=self.options.lease_seconds)
        session.execute(
            delete(ResourceLock).where(ResourceLock.key.in_(keys + slots), ResourceLock.expires_at < now)
        )
        acquired: list[str] = []
        for key in keys:
            if not self._try_lock(session, key, job.id, expires):
                self._release_keys(session, acquired, job.id)
                return False
            acquired.append(key)
        if slots:
            for key in slots:
                if self._try_lock(session, key, job.id, expires):
                    acquired.append(key)
                    break
            else:
                self._release_keys(session, acquired, job.id)
                return False
        return True

    @staticmethod
    def _release_keys(session: Session, keys: list[str], job_id: str) -> None:
        if keys:
            session.execute(
                delete(ResourceLock).where(ResourceLock.key.in_(keys), ResourceLock.job_id == job_id)
            )

    @staticmethod
    def _release_locks(session: Session, job_id: str) -> None:
        session.execute(delete(ResourceLock).where(ResourceLock.job_id == job_id))

    # ================================================================ 执行器心跳
    def heartbeat_job(self, job_id: str, worker_id: str) -> JobHeartbeat:
        now = self.clock()
        lease_end = now + timedelta(seconds=self.options.lease_seconds)
        with self.sessions.begin() as session:
            job = session.get(Job, job_id, with_for_update=True)
            if job is None or job.lease_owner != worker_id:
                return JobHeartbeat(ok=False, cancel_requested=True)
            recovering = (
                job.status == JOB_UNCERTAIN
                and job.error_kind == "lost"
                and job.uncertain_until is not None
                and now <= job.uncertain_until
            )
            if job.status != JOB_RUNNING and not recovering:
                return JobHeartbeat(ok=False, cancel_requested=True)
            if recovering:
                job.status = JOB_RUNNING
                job.uncertain_until = None
                job.error_kind = None
                job.error_message = None
                run = session.get(FlowRun, job.run_id)
                if run is not None:
                    self._event(
                        session,
                        run,
                        "job_recovered",
                        step=job.step,
                        job=job,
                        message="执行器恢复联系，任务继续",
                    )
            job.lease_expires_at = lease_end
            job.updated_at = now
            session.execute(
                update(ResourceLock).where(ResourceLock.job_id == job_id).values(expires_at=lease_end)
            )
            return JobHeartbeat(ok=True, cancel_requested=job.cancel_requested)

    def worker_heartbeat(
        self,
        worker_id: str,
        *,
        hostname: str,
        capabilities: list[str],
        version: str,
        info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = self.clock()
        with self.sessions.begin() as session:
            worker = session.get(WorkerNode, worker_id)
            if worker is None:
                worker = WorkerNode(id=worker_id, first_seen_at=now, enabled=True, last_seen_at=now)
                session.add(worker)
                log.info("新的执行器上线", worker=worker_id, hostname=hostname)
            worker.hostname = hostname[:200]
            worker.capabilities = list(capabilities)
            worker.version = version[:64]
            worker.info = dict(info or {})
            worker.last_seen_at = now
            resolve_alerts(
                session,
                key=f"worker_offline:{worker_id}",
                by=worker_id,
                now=now,
                notify_title=f"执行器 {worker_id} 已恢复在线",
            )
            server_version = self.options.version
            if server_version and version and version != server_version:
                raise_alert(
                    session,
                    level="warning",
                    key=f"version:{worker_id}",
                    title=f"执行器 {worker_id} 的代码版本和服务器不一致",
                    body=(
                        f"执行器：{version}\n服务器：{server_version}\n"
                        "请在这台电脑上运行 deploy/windows/update-worker.ps1 更新代码，不要在上面直接改代码。"
                    ),
                    source=worker_id,
                    now=now,
                )
            else:
                resolve_alerts(session, key=f"version:{worker_id}", by=worker_id, now=now)
            paused = sorted(session.scalars(select(AgentState.name).where(AgentState.paused.is_(True))))
            return {"enabled": worker.enabled, "server_version": server_version, "paused_agents": paused}

    # ================================================================ 执行器回报
    def _lock_for_report(
        self, session: Session, job_id: str, worker_id: str, now: datetime
    ) -> tuple[Job, FlowRun]:
        job = session.get(Job, job_id)
        if job is None:
            raise NotFoundError("没有这个任务")
        run = session.scalar(select(FlowRun).where(FlowRun.id == job.run_id).with_for_update())
        if run is None:  # pragma: no cover - 外键保证
            raise NotFoundError("任务对应的流程实例不存在")
        session.refresh(job, with_for_update=True)
        if job.lease_owner != worker_id:
            raise ConflictError("这个任务现在不归你（可能超时后已被收回）")
        if job.status == JOB_RUNNING:
            return job, run
        in_grace = job.uncertain_until is not None and now <= job.uncertain_until
        if job.status == JOB_UNCERTAIN and in_grace:
            return job, run
        raise ConflictError(f"任务当前状态是 {job.status}，不再接收结果")

    def _flow_of(self, run: FlowRun) -> FlowDef | None:
        try:
            return self.catalog.get(run.flow_id)
        except FlowNotFound:
            return None

    def complete_job(
        self,
        job_id: str,
        worker_id: str,
        *,
        outcome: str,
        output: dict[str, Any],
        note: str = "",
        spawn: list[dict[str, Any]] | None = None,
        signals: list[dict[str, Any]] | None = None,
    ) -> None:
        now = self.clock()
        accepted = False
        with self.sessions.begin() as session:
            job, run = self._lock_for_report(session, job_id, worker_id, now)
            source_run_id = run.id
            flow = self._flow_of(run)
            if flow is None or job.step not in flow.steps:
                self._release_locks(session, job.id)
                job.status = JOB_FAILED
                job.finished_at = now
                self._finish_run(
                    session, flow, run, RUN_FAILED, error=f"流程定义里找不到这一步（{job.step}），可能被改过"
                )
                return
            step = flow.steps[job.step]
            self._release_locks(session, job.id)
            if step.type == "agent" and outcome not in step.routes():
                message = f"子 Agent 返回了结果「{outcome}」，但流程里没写这个结果去哪"
                self._apply_failure(session, flow, run, job, "invalid_output", message, {}, None)
                return
            accepted = True
            job.status = JOB_SUCCEEDED
            job.outcome = outcome
            job.output = output
            job.note = note or None
            job.finished_at = now
            job.updated_at = now
            job.lease_expires_at = None
            job.uncertain_until = None
            job.error_kind = None
            job.error_message = None
            self._reset_breaker(session, job.agent, now)
            title = flow.step_title(job.step)
            item = f"「{job.item_key}」" if job.item_key else ""
            detail = f"：{note}" if note else ""
            self._event(
                session,
                run,
                "job_succeeded",
                step=job.step,
                job=job,
                message=f"「{title}」{item}完成，结果 {outcome}{detail}",
                actor=worker_id,
            )
            for item_spec in spawn or []:
                self._spawn(session, run, item_spec)
            if run.status in RUN_ACTIVE:
                self._refresh_run_status(session, run)
                self._maybe_advance(session, flow, run, job.step)
        if accepted and signals:
            self._send_signals(source_run_id, signals)

    def _send_signals(self, source_run_id: str, signals: list[dict[str, Any]]) -> None:
        """在本任务提交之后再发信号，每个信号一个事务：某个信号失败不影响本任务，也不影响别的信号。"""
        for spec in signals:
            flow_id = str(spec.get("flow") or "")
            business_key = str(spec.get("business_key") or "")
            step = str(spec.get("step") or "")
            outcome = str(spec.get("outcome") or "")
            try:
                with self.sessions.begin() as session:
                    target = session.scalar(
                        select(FlowRun)
                        .where(FlowRun.flow_id == flow_id, FlowRun.business_key == business_key)
                        .with_for_update()
                    )
                    if target is None:
                        raise NotFoundError(f"流程「{flow_id}」里没有 {business_key}")
                    source = session.get(FlowRun, source_run_id)
                    actor = f"flow:{source.flow_id}" if source else "flow"
                    self._signal_locked(session, target, step, outcome, dict(spec.get("data") or {}), actor)
            except EngineError as error:
                with self.sessions.begin() as session:
                    source = session.get(FlowRun, source_run_id)
                    if source is not None:
                        self._event(
                            session,
                            source,
                            "signal_skipped",
                            message=f"没能让 {flow_id}「{business_key}」的「{step}」继续：{error}",
                        )

    def fail_job(
        self,
        job_id: str,
        worker_id: str,
        *,
        kind: str,
        message: str,
        details: dict[str, Any] | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        now = self.clock()
        with self.sessions.begin() as session:
            job, run = self._lock_for_report(session, job_id, worker_id, now)
            self._release_locks(session, job.id)
            flow = self._flow_of(run)
            if flow is None or job.step not in flow.steps:
                job.status = JOB_FAILED
                job.finished_at = now
                self._finish_run(
                    session, flow, run, RUN_FAILED, error=f"流程定义里找不到这一步（{job.step}），可能被改过"
                )
                return
            self._apply_failure(session, flow, run, job, kind, message, details or {}, retry_after_seconds)

    # ================================================================ 失败处理（统一规则）
    def _apply_failure(
        self,
        session: Session,
        flow: FlowDef,
        run: FlowRun,
        job: Job,
        kind: str,
        message: str,
        details: dict[str, Any],
        retry_after_seconds: int | None,
    ) -> None:
        now = self.clock()
        step = flow.steps[job.step]
        title = flow.step_title(job.step)
        effective = kind
        if kind in ("crash", "timeout", "lost"):
            # 不知道外部动作做没做：有外部动作的绝不重试，转核实
            effective = "uncertain" if job.side_effects == "external" else "retryable"
        elif kind not in AGENT_ERROR_KINDS:
            effective = "fatal"

        previous_message = job.error_message
        job.error_kind = kind if kind in KNOWN_ERROR_KINDS else "fatal"
        job.error_message = (message or "")[:2000]
        job.error_details = _trim(details)
        job.updated_at = now
        job.lease_expires_at = None
        if kind != "lost":
            job.uncertain_until = None
        log.warning(
            "子 Agent 失败", job_id=job.id, agent=job.agent, kind=kind, effective=effective, error=message
        )

        if effective == "not_ready":
            if job.deadline_at is None:
                job.deadline_at = job.created_at + timedelta(minutes=step.max_wait_minutes)
            if now >= job.deadline_at:
                self._job_dead(
                    session, flow, run, job, f"等了 {step.max_wait_minutes} 分钟还没准备好：{message}"
                )
                return
            wait = retry_after_seconds or 600
            job.status = JOB_QUEUED
            job.not_before = now + timedelta(seconds=wait)
            if message != previous_message:
                self._event(
                    session,
                    run,
                    "job_not_ready",
                    step=job.step,
                    job=job,
                    message=f"「{title}」条件还没满足，{wait} 秒后再查：{message}",
                )
            return

        if effective in ("retryable", "page_changed"):
            if effective == "page_changed":
                self._count_page_failure(session, flow, job, details, message, now)
            if job.attempt < job.max_attempts:
                delay = step.backoff_seconds(job.attempt)
                job.attempt += 1
                job.status = JOB_QUEUED
                job.not_before = now + timedelta(seconds=delay)
                self._event(
                    session,
                    run,
                    "job_retry_scheduled",
                    step=job.step,
                    job=job,
                    message=f"「{title}」第 {job.attempt - 1} 次失败，{delay} 秒后自动重试：{message}",
                )
            else:
                self._job_dead(session, flow, run, job, f"试了 {job.attempt} 次都失败：{message}")
            return

        if effective == "needs_human":
            self._park_for_human(session, flow, run, job, f"需要人处理：{message}")
            return

        if effective == "uncertain":
            self._resolve_uncertain(session, flow, run, job, message)
            return

        if effective == "cancelled":
            job.status = JOB_CANCELLED
            job.finished_at = now
            self._event(
                session, run, "job_cancelled", step=job.step, job=job, message=f"「{title}」已停止：{message}"
            )
            if run.status in RUN_ACTIVE:
                if step.type == "map":
                    self._maybe_advance(session, flow, run, job.step)
                else:
                    self._park_for_human(session, flow, run, job, f"任务被停止，流程停在这一步：{message}")
            return

        self._job_dead(session, flow, run, job, message)

    def _job_dead(self, session: Session, flow: FlowDef, run: FlowRun, job: Job, message: str) -> None:
        now = self.clock()
        step = flow.steps[job.step]
        title = flow.step_title(job.step)
        job.status = JOB_FAILED
        job.finished_at = now
        job.updated_at = now
        item = f"「{job.item_key}」" if job.item_key else ""
        self._event(
            session, run, "job_failed", step=job.step, job=job, message=f"「{title}」{item}失败：{message}"
        )
        if run.status not in RUN_ACTIVE:
            return
        if step.type == "map":
            self._refresh_run_status(session, run)
            self._maybe_advance(session, flow, run, job.step)
            return
        if step.on_failure:
            target = flow.step_title(step.on_failure)
            self._alert(
                session,
                "warning",
                f"job_failed:{job.id}",
                f"{flow.title}：「{title}」失败，已转到「{target}」",
                self._describe(flow, run, job, message),
                run,
            )
            run.outputs = {**run.outputs, job.step: {"error_kind": job.error_kind, "error_message": message}}
            failure_input = {
                **job.input,
                "failed_step": job.step,
                "error_kind": job.error_kind,
                "error_message": message,
            }
            self._enter_step(session, flow, run, step.on_failure, failure_input)
            return
        self._finish_run(session, flow, run, RUN_FAILED, error=f"「{title}」失败：{message}", job=job)

    def _park_for_human(self, session: Session, flow: FlowDef, run: FlowRun, job: Job, message: str) -> None:
        now = self.clock()
        job.status = JOB_WAITING_HUMAN
        job.updated_at = now
        if run.status == RUN_RUNNING:
            run.status = RUN_WAITING_HUMAN
        run.updated_at = now
        title = flow.step_title(job.step)
        self._event(
            session, run, "job_waiting_human", step=job.step, job=job, message=f"「{title}」{message}"
        )
        self._alert(
            session,
            "warning",
            f"human:{job.id}",
            f"{flow.title}：「{title}」需要人处理",
            self._describe(flow, run, job, message),
            run,
        )

    def _resolve_uncertain(
        self, session: Session, flow: FlowDef, run: FlowRun, job: Job, message: str
    ) -> None:
        now = self.clock()
        step = flow.steps[job.step]
        title = flow.step_title(job.step)
        self._release_locks(session, job.id)
        job.status = JOB_UNCERTAIN
        job.uncertain_until = None
        job.finished_at = now
        job.updated_at = now
        if step.type == "agent" and step.on_uncertain and run.status in RUN_ACTIVE:
            target = flow.step_title(step.on_uncertain)
            self._event(
                session,
                run,
                "job_uncertain",
                step=job.step,
                job=job,
                message=f"「{title}」结果不确定，不重试，转到「{target}」核实：{message}",
            )
            run.outputs = {**run.outputs, job.step: {"uncertain": True, "message": message}}
            self._enter_step(session, flow, run, step.on_uncertain, dict(job.input))
            return
        self._park_for_human(
            session,
            flow,
            run,
            job,
            f"结果不确定，请人去后台核对，确认没发出去再点重试（不要直接重发）：{message}",
        )

    def _count_page_failure(
        self,
        session: Session,
        flow: FlowDef,
        job: Job,
        details: dict[str, Any],
        message: str,
        now: datetime,
    ) -> None:
        if not job.agent:
            return
        state = self._agent_state(session, job.agent, now)
        page_step = str(details.get("page_step") or message[:80])
        if state.last_failure_step == page_step:
            state.consecutive_page_failures += 1
        else:
            state.consecutive_page_failures = 1
            state.last_failure_step = page_step[:200]
        state.updated_at = now
        threshold = self.options.breaker_threshold
        if state.consecutive_page_failures >= threshold and not state.paused:
            state.paused = True
            state.paused_at = now
            state.paused_reason = f"连续 {state.consecutive_page_failures} 次卡在「{page_step}」"
            agent_title = self.registry.info(job.agent).title if self.registry.has(job.agent) else job.agent
            body = (
                f"连续 {state.consecutive_page_failures} 次卡在页面的「{page_step}」这一步，多半是平台页面改版了。\n"
                f"这个子 Agent 的所有任务已暂停，修好后到「子 Agent」页面点「恢复」。\n最后一次报错：{message}"
            )
            link = f"{self.options.public_url.rstrip('/')}/agents" if self.options.public_url else None
            raise_alert(
                session,
                level="critical",
                key=f"breaker:{job.agent}",
                title=f"子 Agent「{agent_title}」已自动暂停",
                body=body,
                link=link,
                now=now,
            )

    def _agent_state(self, session: Session, name: str, now: datetime) -> AgentState:
        state = session.get(AgentState, name, with_for_update=True)
        if state is not None:
            return state
        table = cast(Table, AgentState.__table__)
        values = {"name": name, "paused": False, "consecutive_page_failures": 0, "updated_at": now}
        statement: Any = (
            pg_insert(table).values(**values).on_conflict_do_nothing()
            if session.get_bind().dialect.name == "postgresql"
            else sqlite_insert(table).values(**values).on_conflict_do_nothing()
        )
        session.execute(statement)
        state = session.get(AgentState, name, with_for_update=True, populate_existing=True)
        if state is None:  # pragma: no cover - 上面刚插入
            raise RuntimeError(f"无法创建子 Agent 状态：{name}")
        return state

    @staticmethod
    def _reset_breaker(session: Session, agent: str | None, now: datetime) -> None:
        if agent:
            session.execute(
                update(AgentState)
                .where(AgentState.name == agent, AgentState.consecutive_page_failures > 0)
                .values(consecutive_page_failures=0, last_failure_step=None, updated_at=now)
            )

    # ================================================================ 流转
    def _maybe_advance(self, session: Session, flow: FlowDef, run: FlowRun, step_name: str) -> None:
        if run.current_step != step_name or run.status not in RUN_ACTIVE:
            return
        jobs = session.scalars(
            select(Job).where(Job.run_id == run.id, Job.step == step_name, Job.visit == run.step_visit)
        ).all()
        if not jobs or any(job.status not in JOB_TERMINAL for job in jobs):
            return
        step = flow.steps[step_name]
        if step.type == "map":
            results = [
                {"item_key": job.item_key, "outcome": job.outcome, "output": job.output or {}}
                for job in jobs
                if job.status == JOB_SUCCEEDED
            ]
            failed = [
                {"item_key": job.item_key, "error_kind": job.error_kind, "error_message": job.error_message}
                for job in jobs
                if job.status == JOB_FAILED
            ]
            skipped = [job.item_key for job in jobs if job.status in (JOB_SKIPPED, JOB_CANCELLED)]
            outcome = "ok" if not failed else ("partial" if results else "failed")
            output: dict[str, Any] = {
                "results": results,
                "failed": failed,
                "skipped": skipped,
                "total": len(jobs),
                "succeeded": len(results),
            }
        else:
            job = jobs[0]
            if job.status != JOB_SUCCEEDED:
                return
            outcome = job.outcome or "ok"
            output = dict(job.output or {})
            if step.type == "wait":
                output = {**dict(job.input or {}), **output}
        self._route(session, flow, run, step_name, outcome, output)

    def _route(
        self,
        session: Session,
        flow: FlowDef,
        run: FlowRun,
        step_name: str,
        outcome: str,
        output: dict[str, Any],
    ) -> None:
        step = flow.steps[step_name]
        title = flow.step_title(step_name)
        target = step.routes().get(outcome)
        if target is None and step.type == "map" and outcome == "failed" and step.on_failure:
            target = step.on_failure
        if target is None:
            if step.type == "map" and outcome == "failed":
                error = f"「{title}」全部 {output.get('total')} 项都失败了"
            else:
                error = f"「{title}」得到结果「{outcome}」，但流程里没写这个结果下一步去哪"
            self._finish_run(session, flow, run, RUN_FAILED, error=error)
            return
        run.outputs = {**run.outputs, step_name: output}
        self._event(
            session,
            run,
            "step_finished",
            step=step_name,
            message=f"「{title}」完成，结果 {outcome} → {flow.step_title(target)}",
        )
        self._enter_step(session, flow, run, target, self._input_for(flow, run, target, output))

    @staticmethod
    def _input_for(flow: FlowDef, run: FlowRun, target: str, default: dict[str, Any]) -> dict[str, Any]:
        if target in SPECIAL_TARGETS:
            return default
        source = flow.steps[target].input_from
        if source is None:
            return default
        if source == RUN_INPUT:
            return dict(run.input or {})
        return dict((run.outputs or {}).get(source) or {})

    def _refresh_run_status(self, session: Session, run: FlowRun) -> None:
        if run.status not in RUN_ACTIVE:
            return
        waiting = session.scalar(
            select(func.count()).select_from(Job).where(Job.run_id == run.id, Job.status == JOB_WAITING_HUMAN)
        )
        run.status = RUN_WAITING_HUMAN if waiting else RUN_RUNNING
        run.updated_at = self.clock()

    def _finish_run(
        self,
        session: Session,
        flow: FlowDef | None,
        run: FlowRun,
        status: str,
        *,
        error: str | None = None,
        actor: str = "engine",
        job: Job | None = None,
    ) -> None:
        now = self.clock()
        run.status = status
        run.finished_at = now
        run.updated_at = now
        run.error = error
        open_jobs = session.scalars(
            select(Job).where(
                Job.run_id == run.id,
                Job.status.in_((JOB_QUEUED, JOB_WAITING, JOB_WAITING_HUMAN, JOB_RUNNING)),
            )
        ).all()
        for open_job in open_jobs:
            if open_job.status == JOB_RUNNING:
                open_job.cancel_requested = True
            else:
                open_job.status = JOB_CANCELLED
                open_job.finished_at = now
                self._release_locks(session, open_job.id)
        label = {RUN_SUCCEEDED: "完成", RUN_FAILED: "失败", RUN_CANCELLED: "已取消"}.get(status, status)
        self._event(
            session,
            run,
            "run_finished",
            message=f"流程{label}" + (f"：{error}" if error else ""),
            actor=actor,
        )
        log.info(
            "流程结束",
            run_id=run.id,
            flow=run.flow_id,
            business_key=run.business_key,
            status=status,
            error=error,
        )
        if status == RUN_FAILED:
            flow_title = flow.title if flow else run.flow_id
            self._alert(
                session,
                "error",
                f"run_failed:{run.id}",
                f"{flow_title}失败：{run.business_key}",
                self._describe(flow, run, job, error or ""),
                run,
            )

    def _spawn(self, session: Session, parent: FlowRun, spec: dict[str, Any]) -> None:
        flow_id = str(spec.get("flow") or "")
        business_key = str(spec.get("business_key") or "").strip()
        reason = self.catalog.inactive_reason(flow_id)
        if reason is not None or not business_key:
            why = reason or "business_key 为空"
            self._event(
                session,
                parent,
                "spawn_skipped",
                message=f"没能启动流程「{flow_id}」（{business_key}）：{why}",
            )
            raise_alert(
                session,
                level="warning",
                key=f"spawn_failed:{parent.flow_id}:{flow_id}",
                title=f"流程「{parent.flow_id}」想启动「{flow_id}」但没成功",
                body=why,
                now=self.clock(),
            )
            return
        child_flow = self.catalog.get(flow_id)
        result = self._start_in_session(
            session,
            child_flow,
            business_key[:200],
            dict(spec.get("input") or {}),
            dry_run=parent.dry_run,
            started_by=f"flow:{parent.flow_id}",
        )
        if result.created:
            self._event(
                session,
                parent,
                "spawned",
                message=f"启动了流程「{child_flow.title}」：{business_key}",
                data={"run_id": result.run_id, "flow": flow_id},
            )

    # ================================================================ 人工操作
    def signal(
        self,
        run_id: str,
        step: str,
        outcome: str,
        data: dict[str, Any] | None = None,
        *,
        actor: str,
    ) -> None:
        with self.sessions.begin() as session:
            run = session.scalar(select(FlowRun).where(FlowRun.id == run_id).with_for_update())
            if run is None:
                raise NotFoundError("没有这个流程实例")
            self._signal_locked(session, run, step, outcome, data or {}, actor)

    def signal_by_key(
        self,
        flow_id: str,
        business_key: str,
        step: str,
        outcome: str,
        data: dict[str, Any] | None = None,
        *,
        actor: str,
    ) -> str:
        with self.sessions.begin() as session:
            run = session.scalar(
                select(FlowRun)
                .where(FlowRun.flow_id == flow_id, FlowRun.business_key == business_key)
                .with_for_update()
            )
            if run is None:
                raise NotFoundError(f"流程「{flow_id}」里没有业务编号 {business_key}")
            self._signal_locked(session, run, step, outcome, data or {}, actor)
            return run.id

    def _signal_locked(
        self,
        session: Session,
        run: FlowRun,
        step_name: str,
        outcome: str,
        data: dict[str, Any],
        actor: str,
    ) -> None:
        now = self.clock()
        if run.status not in RUN_ACTIVE:
            raise ConflictError("流程已经结束了")
        flow = self._flow_of(run)
        if flow is None:
            raise ConflictError("流程定义已经不存在")
        step = flow.steps.get(step_name)
        if step is None or step.type != "wait":
            raise EngineError(f"「{step_name}」不是等待步骤")
        title = flow.step_title(step_name)
        job = session.scalar(
            select(Job)
            .where(
                Job.run_id == run.id,
                Job.step == step_name,
                Job.visit == run.step_visit,
                Job.status == JOB_WAITING,
            )
            .with_for_update()
        )
        if job is None or run.current_step != step_name:
            raise ConflictError(f"这个流程现在没有在等「{title}」")
        routes = step.routes()
        if outcome not in routes:
            raise EngineError(f"「{title}」可选的结果是：{'、'.join(routes)}")
        job.status = JOB_SUCCEEDED
        job.outcome = outcome
        job.output = data
        job.note = f"{actor} 操作"
        job.finished_at = now
        job.updated_at = now
        self._event(
            session,
            run,
            "signal_received",
            step=step_name,
            job=job,
            message=f"{actor}：「{title}」→ {outcome}",
            actor=actor,
        )
        self._maybe_advance(session, flow, run, step_name)

    def retry_job(self, job_id: str, *, actor: str) -> None:
        now = self.clock()
        with self.sessions.begin() as session:
            job = session.get(Job, job_id)
            if job is None:
                raise NotFoundError("没有这个任务")
            run = session.scalar(select(FlowRun).where(FlowRun.id == job.run_id).with_for_update())
            if run is None:  # pragma: no cover
                raise NotFoundError("任务对应的流程实例不存在")
            session.refresh(job, with_for_update=True)
            if job.status not in (JOB_WAITING_HUMAN, JOB_FAILED, JOB_UNCERTAIN) or job.step_type == "wait":
                raise ConflictError("这个任务现在不需要重试")
            if run.current_step != job.step or job.visit != run.step_visit:
                raise ConflictError("流程已经走到别的步骤了，不能重试这个旧任务")
            if run.status not in (RUN_RUNNING, RUN_WAITING_HUMAN, RUN_FAILED):
                raise ConflictError("流程已经完成或取消，不能重试")
            flow = self._flow_of(run)
            if flow is None:
                raise ConflictError("流程定义已经不存在")
            step = flow.steps[job.step]
            budget = step.retry.max_attempts or (
                self.registry.info(job.agent).max_attempts
                if job.agent and self.registry.has(job.agent)
                else 3
            )
            job.max_attempts = job.attempt + budget
            job.attempt += 1
            job.status = JOB_QUEUED
            job.not_before = now
            job.lease_owner = None
            job.lease_expires_at = None
            job.uncertain_until = None
            job.deadline_at = None
            job.finished_at = None
            job.cancel_requested = False
            job.updated_at = now
            if run.status == RUN_FAILED:
                run.status = RUN_RUNNING
                run.finished_at = None
                run.error = None
            self._refresh_run_status(session, run)
            self._event(
                session,
                run,
                "job_retried",
                step=job.step,
                job=job,
                message=f"{actor} 手动重试「{flow.step_title(job.step)}」",
                actor=actor,
            )
            resolve_alerts(session, key=f"human:{job.id}", by=actor, now=now)

    def skip_job(self, job_id: str, *, actor: str) -> None:
        """跳过 map 步骤里的某一项（比如某个账号暂时处理不了，先让其余的继续）。"""
        now = self.clock()
        with self.sessions.begin() as session:
            job = session.get(Job, job_id)
            if job is None:
                raise NotFoundError("没有这个任务")
            run = session.scalar(select(FlowRun).where(FlowRun.id == job.run_id).with_for_update())
            if run is None:  # pragma: no cover
                raise NotFoundError("任务对应的流程实例不存在")
            session.refresh(job, with_for_update=True)
            if job.step_type != "map":
                raise ConflictError("只有逐项处理（map）步骤里的单项可以跳过")
            if job.status not in (JOB_WAITING_HUMAN, JOB_UNCERTAIN, JOB_QUEUED):
                raise ConflictError("这一项现在不能跳过")
            if run.current_step != job.step or job.visit != run.step_visit or run.status not in RUN_ACTIVE:
                raise ConflictError("流程已经走到别的步骤了")
            flow = self._flow_of(run)
            if flow is None:
                raise ConflictError("流程定义已经不存在")
            self._release_locks(session, job.id)
            job.status = JOB_SKIPPED
            job.finished_at = now
            job.updated_at = now
            self._event(
                session,
                run,
                "job_skipped",
                step=job.step,
                job=job,
                message=f"{actor} 跳过了「{job.item_key}」",
                actor=actor,
            )
            resolve_alerts(session, key=f"human:{job.id}", by=actor, now=now)
            self._refresh_run_status(session, run)
            self._maybe_advance(session, flow, run, job.step)

    def cancel_run(self, run_id: str, *, actor: str, reason: str = "") -> None:
        with self.sessions.begin() as session:
            run = session.scalar(select(FlowRun).where(FlowRun.id == run_id).with_for_update())
            if run is None:
                raise NotFoundError("没有这个流程实例")
            if run.status not in RUN_ACTIVE:
                raise ConflictError("流程已经结束了")
            self._finish_run(
                session,
                self._flow_of(run),
                run,
                RUN_CANCELLED,
                error=reason or f"{actor} 取消",
                actor=actor,
            )

    def pause_agent(self, name: str, *, actor: str, reason: str) -> None:
        now = self.clock()
        with self.sessions.begin() as session:
            state = self._agent_state(session, name, now)
            state.paused = True
            state.paused_at = now
            state.paused_reason = f"{actor} 手动暂停：{reason}" if reason else f"{actor} 手动暂停"
            state.updated_at = now

    def resume_agent(self, name: str, *, actor: str) -> None:
        now = self.clock()
        with self.sessions.begin() as session:
            state = session.get(AgentState, name, with_for_update=True)
            if state is None or not state.paused:
                raise ConflictError("这个子 Agent 没有被暂停")
            state.paused = False
            state.paused_reason = None
            state.paused_at = None
            state.consecutive_page_failures = 0
            state.last_failure_step = None
            state.updated_at = now
            resolve_alerts(
                session, key=f"breaker:{name}", by=actor, now=now, notify_title=f"子 Agent「{name}」已恢复"
            )

    def set_worker_enabled(self, worker_id: str, enabled: bool) -> None:
        with self.sessions.begin() as session:
            worker = session.get(WorkerNode, worker_id)
            if worker is None:
                raise NotFoundError("没有这个执行器")
            worker.enabled = enabled

    # ================================================================ 定期巡检（主 Agent 循环调用）
    def sweep(self) -> dict[str, int]:
        """处理：执行器失联、宽限期到了还没回报、等待超时、过期的锁。"""
        now = self.clock()
        counts = {"lost": 0, "uncertain": 0, "wait_timeout": 0, "locks": 0}
        grace = timedelta(minutes=self.options.uncertain_grace_minutes)

        with self.sessions.begin() as session:
            lost_ids = list(
                session.scalars(
                    select(Job.id).where(Job.status == JOB_RUNNING, Job.lease_expires_at < now).limit(200)
                )
            )
        for job_id in lost_ids:
            with self.sessions.begin() as session:
                job = session.get(Job, job_id)
                if job is None:
                    continue
                run = session.scalar(select(FlowRun).where(FlowRun.id == job.run_id).with_for_update())
                session.refresh(job, with_for_update=True)
                if (
                    run is None
                    or job.status != JOB_RUNNING
                    or not job.lease_expires_at
                    or job.lease_expires_at >= now
                ):
                    continue
                flow = self._flow_of(run)
                owner = job.lease_owner or "执行器"
                if job.side_effects == "external":
                    job.status = JOB_UNCERTAIN
                    job.uncertain_until = now + grace
                    job.error_kind = "lost"
                    job.error_message = f"{owner} 失联（心跳超时），等它回来报告结果"
                    job.updated_at = now
                    # 锁继续保留到宽限期结束，防止别的任务抢同一个账号或窗口
                    session.execute(
                        update(ResourceLock)
                        .where(ResourceLock.job_id == job.id)
                        .values(expires_at=now + grace)
                    )
                    minutes = self.options.uncertain_grace_minutes
                    self._event(
                        session,
                        run,
                        "job_lost",
                        step=job.step,
                        job=job,
                        message=f"{owner} 失联，{minutes} 分钟内等它回报；等不到就转核实，不会直接重发",
                    )
                elif flow is not None and job.step in flow.steps:
                    self._release_locks(session, job.id)
                    self._apply_failure(
                        session, flow, run, job, "lost", f"{owner} 失联（心跳超时）", {}, None
                    )
                else:
                    self._release_locks(session, job.id)
                    job.status = JOB_FAILED
                    job.finished_at = now
                counts["lost"] += 1

        with self.sessions.begin() as session:
            grace_ids = list(
                session.scalars(
                    select(Job.id).where(
                        Job.status == JOB_UNCERTAIN,
                        Job.uncertain_until.is_not(None),
                        Job.uncertain_until < now,
                    )
                )
            )
        for job_id in grace_ids:
            with self.sessions.begin() as session:
                job = session.get(Job, job_id)
                if job is None:
                    continue
                run = session.scalar(select(FlowRun).where(FlowRun.id == job.run_id).with_for_update())
                session.refresh(job, with_for_update=True)
                if (
                    run is None
                    or job.status != JOB_UNCERTAIN
                    or job.uncertain_until is None
                    or job.uncertain_until >= now
                ):
                    continue
                flow = self._flow_of(run)
                if flow is None or job.step not in flow.steps or run.status not in RUN_ACTIVE:
                    self._release_locks(session, job.id)
                    job.uncertain_until = None
                    continue
                self._resolve_uncertain(
                    session, flow, run, job, job.error_message or "执行器失联后一直没回报结果"
                )
                counts["uncertain"] += 1

        with self.sessions.begin() as session:
            wait_ids = list(
                session.scalars(select(Job.id).where(Job.status == JOB_WAITING, Job.deadline_at < now))
            )
        for job_id in wait_ids:
            with self.sessions.begin() as session:
                job = session.get(Job, job_id)
                if job is None:
                    continue
                run = session.scalar(select(FlowRun).where(FlowRun.id == job.run_id).with_for_update())
                session.refresh(job, with_for_update=True)
                if run is None or job.status != JOB_WAITING or run.status not in RUN_ACTIVE:
                    continue
                flow = self._flow_of(run)
                if flow is None or job.step not in flow.steps:
                    continue
                step = flow.steps[job.step]
                title = flow.step_title(job.step)
                if "timeout" in step.routes():
                    job.status = JOB_SUCCEEDED
                    job.outcome = "timeout"
                    job.output = {}
                    job.finished_at = now
                    self._event(
                        session,
                        run,
                        "wait_timeout",
                        step=job.step,
                        job=job,
                        message=f"「{title}」等待超时，按 timeout 往下走",
                    )
                    self._maybe_advance(session, flow, run, job.step)
                else:
                    self._job_dead(session, flow, run, job, f"等了 {step.timeout_minutes} 分钟没有结果")
                counts["wait_timeout"] += 1

        with self.sessions.begin() as session:
            result = session.execute(delete(ResourceLock).where(ResourceLock.expires_at < now))
            counts["locks"] = int(getattr(result, "rowcount", 0) or 0)
        return counts

    # ================================================================ 工具
    def _event(
        self,
        session: Session,
        run: FlowRun,
        kind: str,
        *,
        step: str | None = None,
        job: Job | None = None,
        message: str = "",
        data: dict[str, Any] | None = None,
        actor: str = "engine",
    ) -> None:
        session.add(
            RunEvent(
                run_id=run.id,
                job_id=job.id if job else None,
                step=step,
                kind=kind,
                message=message[:2000],
                data=data,
                actor=actor[:64],
                created_at=self.clock(),
            )
        )

    def _alert(
        self,
        session: Session,
        level: str,
        key: str,
        title: str,
        body: str,
        run: FlowRun | None,
    ) -> None:
        link = None
        if run is not None and self.options.public_url:
            link = f"{self.options.public_url.rstrip('/')}/runs/{run.id}"
        if run is not None and run.dry_run:
            title = f"（预览）{title}"
        raise_alert(
            session,
            level=level,
            key=key,
            title=title,
            body=body,
            source="engine",
            link=link,
            now=self.clock(),
        )

    def _describe(self, flow: FlowDef | None, run: FlowRun, job: Job | None, message: str) -> str:
        lines = [f"**业务编号**：{run.business_key}"]
        if flow is not None:
            lines.append(f"**流程**：{flow.title}（{flow.id}）")
        if job is not None:
            title = flow.step_title(job.step) if flow else job.step
            agent = f"，子 Agent {job.agent}" if job.agent else ""
            item = f"，第「{job.item_key}」项" if job.item_key else ""
            lines.append(f"**步骤**：{title}{agent}{item}，第 {job.attempt} 次")
            if job.lease_owner:
                lines.append(f"**执行器**：{job.lease_owner}")
        if message:
            lines.append(f"**原因**：{message}")
        return "\n".join(lines)
