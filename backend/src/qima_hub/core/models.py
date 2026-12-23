"""主 Agent 自己的表，全部以 core_ 开头。业务表在 domain/models.py。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from qima_hub.core.db import Base, JSONType, UTCDateTime, new_id

# 流程实例状态
RUN_RUNNING = "running"
RUN_WAITING_HUMAN = "waiting_human"
RUN_SUCCEEDED = "succeeded"
RUN_FAILED = "failed"
RUN_CANCELLED = "cancelled"
RUN_ACTIVE = frozenset({RUN_RUNNING, RUN_WAITING_HUMAN})

# 任务状态
JOB_QUEUED = "queued"  # 排队等执行器来领
JOB_RUNNING = "running"  # 执行器正在跑
JOB_WAITING = "waiting"  # wait 步骤：等人或外部信号
JOB_WAITING_HUMAN = "waiting_human"  # 要人处理
JOB_UNCERTAIN = "uncertain"  # 有外部动作但结果不确定
JOB_SUCCEEDED = "succeeded"
JOB_FAILED = "failed"
JOB_CANCELLED = "cancelled"
JOB_SKIPPED = "skipped"
JOB_TERMINAL = frozenset({JOB_SUCCEEDED, JOB_FAILED, JOB_CANCELLED, JOB_SKIPPED})


class FlowRun(Base):
    """一个流程实例：某条业务（business_key，如成片编号）走一遍某个流程。"""

    __tablename__ = "core_flow_runs"
    __table_args__ = (UniqueConstraint("flow_id", "business_key", name="uq_core_runs_flow_key"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    flow_id: Mapped[str] = mapped_column(String(64), index=True)
    business_key: Mapped[str] = mapped_column(String(200), index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    current_step: Mapped[str | None] = mapped_column(String(64))
    step_visit: Mapped[int] = mapped_column(Integer, default=0)
    input: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    outputs: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    started_by: Mapped[str] = mapped_column(String(64), default="system")
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Job(Base):
    """一次子 Agent 调用（或一个等待点）。map 步骤会按 item_key 拆成多个。"""

    __tablename__ = "core_jobs"
    __table_args__ = (
        UniqueConstraint("run_id", "step", "visit", "item_key", name="uq_core_jobs_run_step_visit_item"),
        Index("ix_core_jobs_claim", "status", "runs_on", "priority", "not_before"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("core_flow_runs.id"), index=True)
    flow_id: Mapped[str] = mapped_column(String(64))
    step: Mapped[str] = mapped_column(String(64))
    visit: Mapped[int] = mapped_column(Integer, default=1)
    step_type: Mapped[str] = mapped_column(String(16))
    agent: Mapped[str | None] = mapped_column(String(64), index=True)
    item_key: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), index=True)
    runs_on: Mapped[str] = mapped_column(String(16))
    side_effects: Mapped[str] = mapped_column(String(16), default="none")
    priority: Mapped[int] = mapped_column(Integer, default=100)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=300)
    input: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    outcome: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(Text)
    resources: Mapped[list[str]] = mapped_column(JSONType, default=list)
    max_concurrency: Mapped[int | None] = mapped_column(Integer)
    min_interval_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    not_before: Mapped[datetime] = mapped_column(UTCDateTime)
    deadline_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    lease_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    uncertain_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    error_kind: Mapped[str | None] = mapped_column(String(32))
    error_message: Mapped[str | None] = mapped_column(Text)
    error_details: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ResourceLock(Base):
    """独占资源（如 account:TK26、window:63）。同一时间只有一个任务能拿到，跨电脑也一样。"""

    __tablename__ = "core_resource_locks"

    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(32), index=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)


class WorkerNode(Base):
    """执行器：服务器上的、办公室 Windows 上的。靠心跳判断在不在线。"""

    __tablename__ = "core_workers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hostname: Mapped[str] = mapped_column(String(200), default="")
    capabilities: Mapped[list[str]] = mapped_column(JSONType, default=list)
    version: Mapped[str] = mapped_column(String(64), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    info: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime)


class RunEvent(Base):
    """流程实例的流水账：每一次流转、重试、失败、人工操作都记一笔。"""

    __tablename__ = "core_run_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    job_id: Mapped[str | None] = mapped_column(String(32))
    step: Mapped[str | None] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    actor: Mapped[str] = mapped_column(String(64), default="engine")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)


class AlertRecord(Base):
    """告警。先写进这张表，再由主 Agent 统一发到飞书群（去重、限流、失败重发）。"""

    __tablename__ = "core_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(200), index=True)
    level: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(64), default="engine")
    link: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), index=True, default="open")
    count: Mapped[int] = mapped_column(Integer, default=1)
    sent_count: Mapped[int] = mapped_column(Integer, default=0)
    send_attempts: Mapped[int] = mapped_column(Integer, default=0)
    send_error: Mapped[str | None] = mapped_column(Text)
    first_at: Mapped[datetime] = mapped_column(UTCDateTime)
    last_at: Mapped[datetime] = mapped_column(UTCDateTime)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    resolved_by: Mapped[str | None] = mapped_column(String(64))


class AgentState(Base):
    """子 Agent 的运行状态：熔断暂停、连续失败计数。"""

    __tablename__ = "core_agent_states"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    paused_reason: Mapped[str | None] = mapped_column(Text)
    paused_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    consecutive_page_failures: Mapped[int] = mapped_column(Integer, default=0)
    last_failure_step: Mapped[str | None] = mapped_column(String(200))
    updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
