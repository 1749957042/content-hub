"""系统：健康检查、当前用户、系统状态。"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text

from qima_hub.api.deps import current_user, get_runtime
from qima_hub.api.platform.schemas import (
    BrokenAgentView,
    EngineView,
    FlowProblemView,
    HealthView,
    MeView,
    StatusView,
    WorkerView,
)
from qima_hub.core import queries
from qima_hub.core.models import AlertRecord
from qima_hub.core.monitor import ENGINE_NODE_ID
from qima_hub.core.runtime import Runtime

router = APIRouter(prefix="/api", tags=["系统"])


@router.get("/health", response_model=HealthView)
def health(runtime: Runtime = Depends(get_runtime)) -> HealthView:
    with runtime.sessions() as session:
        session.execute(text("SELECT 1"))
    return HealthView(status="ok", env=runtime.settings.env, version=runtime.version)


@router.get("/me", response_model=MeView)
def me(user: str = Depends(current_user), runtime: Runtime = Depends(get_runtime)) -> MeView:
    return MeView(user=user, env=runtime.settings.env)


@router.get("/status", response_model=StatusView)
def status(runtime: Runtime = Depends(get_runtime), _user: str = Depends(current_user)) -> StatusView:
    now = runtime.clock()
    cutoff = now - timedelta(minutes=runtime.settings.worker_offline_minutes)
    with runtime.sessions() as session:
        nodes = queries.list_workers(session)
        stats = queries.queue_stats(session, now)
        open_alerts = session.scalar(
            select(func.count()).select_from(AlertRecord).where(AlertRecord.status == "open")
        )
        states = queries.agent_states(session)
    engine_node = next((node for node in nodes if node.id == ENGINE_NODE_ID), None)
    workers = [
        WorkerView(
            id=node.id,
            hostname=node.hostname,
            capabilities=list(node.capabilities or []),
            version=node.version,
            enabled=node.enabled,
            online=node.last_seen_at >= cutoff,
            last_seen_at=node.last_seen_at,
            info=dict(node.info or {}),
        )
        for node in nodes
        if node.id != ENGINE_NODE_ID
    ]
    return StatusView(
        env=runtime.settings.env,
        version=runtime.version,
        engine=EngineView(
            online=bool(engine_node and engine_node.last_seen_at >= now - timedelta(minutes=3)),
            last_seen_at=engine_node.last_seen_at if engine_node else None,
            version=engine_node.version if engine_node else "",
        ),
        workers=workers,
        queue=stats,
        open_alerts=int(open_alerts or 0),
        paused_agents=sorted(name for name, state in states.items() if state.paused),
        broken_agents=[
            BrokenAgentView(name=name, reason=reason) for name, reason in runtime.registry.broken.items()
        ],
        flow_problems=[
            FlowProblemView(level=p.level, flow=p.flow, message=p.message) for p in runtime.catalog.problems
        ],
        schedule_problems=[
            f"{'错误' if p.level == 'error' else '提醒'}：{p.message}" for p in runtime.schedule_problems
        ],
    )
