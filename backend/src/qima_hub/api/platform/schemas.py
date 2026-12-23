"""平台接口的数据格式。前端的类型由这里自动生成（npm run gen:api），改了要重新生成。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class OkResponse(BaseModel):
    ok: bool = True


class ErrorResponse(BaseModel):
    error: str
    request_id: str = ""


class MeView(BaseModel):
    user: str
    env: str


class HealthView(BaseModel):
    status: str
    env: str
    version: str


# ---------------------------------------------------------------- 流程
class FlowStepView(BaseModel):
    name: str
    title: str
    type: str
    agent: str | None
    routes: dict[str, str]
    on_uncertain: str | None
    on_failure: str | None
    exclusive: list[str]


class FlowProblemView(BaseModel):
    level: str
    flow: str
    message: str


class FlowView(BaseModel):
    id: str
    title: str
    description: str
    owner: str
    enabled: bool
    active: bool
    inactive_reason: str | None
    environments: list[str] | None
    start: str
    steps: list[FlowStepView]
    mermaid: str
    problems: list[FlowProblemView]


class StartRunRequest(BaseModel):
    business_key: str = Field(min_length=1, max_length=200, description="业务编号，如成片编号")
    input: dict[str, Any] = Field(default_factory=dict)
    dry_run: bool = Field(default=False, description="预览模式：不产生任何外部动作")


class StartRunResponse(BaseModel):
    run_id: str
    created: bool


# ---------------------------------------------------------------- 流程实例
class RunSummary(BaseModel):
    id: str
    flow_id: str
    flow_title: str
    business_key: str
    status: str
    current_step: str | None
    current_step_title: str | None
    dry_run: bool
    started_by: str
    error: str | None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None


class RunList(BaseModel):
    items: list[RunSummary]
    total: int


class JobView(BaseModel):
    id: str
    step: str
    step_title: str
    step_type: str
    visit: int
    agent: str | None
    item_key: str
    status: str
    attempt: int
    max_attempts: int
    runs_on: str
    lease_owner: str | None
    outcome: str | None
    note: str | None
    error_kind: str | None
    error_message: str | None
    error_details: dict[str, Any] | None
    input: dict[str, Any]
    output: dict[str, Any] | None
    not_before: datetime
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class EventView(BaseModel):
    id: int
    kind: str
    step: str | None
    job_id: str | None
    message: str
    actor: str
    created_at: datetime


class WaitingStepView(BaseModel):
    step: str
    title: str
    outcomes: list[str]


class RunDetail(RunSummary):
    input: dict[str, Any]
    outputs: dict[str, Any]
    jobs: list[JobView]
    events: list[EventView]
    waiting: list[WaitingStepView]


class SignalRequest(BaseModel):
    step: str
    outcome: str
    data: dict[str, Any] = Field(default_factory=dict)


class CancelRequest(BaseModel):
    reason: str = ""


# ---------------------------------------------------------------- 子 Agent
class AgentView(BaseModel):
    name: str
    title: str
    owner: str
    description: str
    runs_on: str
    side_effects: str
    outcomes: list[str]
    timeout_seconds: int
    max_attempts: int
    max_concurrency: int | None
    min_interval_seconds: float
    paused: bool
    paused_reason: str | None
    consecutive_page_failures: int
    stats_24h: dict[str, int]
    used_in_flows: list[str]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]


class BrokenAgentView(BaseModel):
    name: str
    reason: str


class AgentList(BaseModel):
    items: list[AgentView]
    broken: list[BrokenAgentView]


class PauseRequest(BaseModel):
    reason: str = ""


# ---------------------------------------------------------------- 执行器、告警、状态
class WorkerView(BaseModel):
    id: str
    hostname: str
    capabilities: list[str]
    version: str
    enabled: bool
    online: bool
    last_seen_at: datetime
    info: dict[str, Any]


class AlertView(BaseModel):
    id: int
    key: str
    level: str
    title: str
    body: str
    source: str
    link: str | None
    status: str
    count: int
    first_at: datetime
    last_at: datetime
    sent_at: datetime | None
    send_error: str | None
    resolved_at: datetime | None
    resolved_by: str | None


class EngineView(BaseModel):
    online: bool
    last_seen_at: datetime | None
    version: str


class StatusView(BaseModel):
    env: str
    version: str
    engine: EngineView
    workers: list[WorkerView]
    queue: dict[str, Any]
    open_alerts: int
    paused_agents: list[str]
    broken_agents: list[BrokenAgentView]
    flow_problems: list[FlowProblemView]
    schedule_problems: list[str]


# ---------------------------------------------------------------- 执行器协议
class WorkerHeartbeatRequest(BaseModel):
    hostname: str = ""
    capabilities: list[str] = Field(default_factory=list)
    version: str = ""
    info: dict[str, Any] = Field(default_factory=dict)


class WorkerHeartbeatResponse(BaseModel):
    enabled: bool
    server_version: str
    paused_agents: list[str]


class ClaimRequest(BaseModel):
    capabilities: list[str]
    max_jobs: int = Field(default=1, ge=1, le=20)


class ClaimResponse(BaseModel):
    jobs: list[dict[str, Any]]


class JobHeartbeatResponse(BaseModel):
    ok: bool
    cancel_requested: bool


class CompleteRequest(BaseModel):
    outcome: str
    output: dict[str, Any] = Field(default_factory=dict)
    note: str | None = ""
    spawn: list[dict[str, Any]] | None = Field(default_factory=list)
    signals: list[dict[str, Any]] | None = Field(default_factory=list)


class FailRequest(BaseModel):
    kind: str
    message: str = ""
    details: dict[str, Any] = Field(default_factory=dict)
    retry_after_seconds: int | None = None


class WorkerAlertRequest(BaseModel):
    level: str = "warning"
    title: str
    body: str = ""
    key: str | None = None


class InternalSignalRequest(BaseModel):
    flow_id: str
    business_key: str
    step: str
    outcome: str
    data: dict[str, Any] = Field(default_factory=dict)


class InternalStartRequest(BaseModel):
    flow_id: str
    business_key: str
    input: dict[str, Any] = Field(default_factory=dict)
    dry_run: bool = False
