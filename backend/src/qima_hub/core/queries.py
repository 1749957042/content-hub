"""给页面和接口用的查询（只读）。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from qima_hub.core.models import (
    JOB_QUEUED,
    JOB_RUNNING,
    JOB_UNCERTAIN,
    JOB_WAITING,
    JOB_WAITING_HUMAN,
    AgentState,
    AlertRecord,
    FlowRun,
    Job,
    RunEvent,
    WorkerNode,
)


def list_runs(
    session: Session,
    *,
    flow_id: str | None = None,
    status: str | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[FlowRun], int]:
    query = select(FlowRun)
    if flow_id:
        query = query.where(FlowRun.flow_id == flow_id)
    if status:
        query = query.where(FlowRun.status == status)
    if q:
        like = f"%{q.strip()}%"
        query = query.where(or_(FlowRun.business_key.like(like), FlowRun.id == q.strip()))
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(query.order_by(FlowRun.created_at.desc()).limit(limit).offset(offset)).all()
    return list(rows), int(total)


def run_detail(session: Session, run_id: str) -> tuple[FlowRun, list[Job], list[RunEvent]] | None:
    run = session.get(FlowRun, run_id)
    if run is None:
        return None
    jobs = session.scalars(
        select(Job).where(Job.run_id == run_id).order_by(Job.created_at, Job.item_key)
    ).all()
    events = session.scalars(select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.id)).all()
    return run, list(jobs), list(events)


def queue_stats(session: Session, now: datetime) -> dict[str, Any]:
    by_status = dict(
        session.execute(
            select(Job.status, func.count())
            .where(Job.status.in_((JOB_QUEUED, JOB_RUNNING, JOB_WAITING, JOB_WAITING_HUMAN, JOB_UNCERTAIN)))
            .group_by(Job.status)
        ).all()
    )
    day_ago = now - timedelta(hours=24)
    finished = dict(
        session.execute(
            select(Job.status, func.count()).where(Job.finished_at >= day_ago).group_by(Job.status)
        ).all()
    )
    runs = dict(session.execute(select(FlowRun.status, func.count()).group_by(FlowRun.status)).all())
    return {
        "jobs": {status: int(count) for status, count in by_status.items()},
        "jobs_last_24h": {status: int(count) for status, count in finished.items()},
        "runs": {status: int(count) for status, count in runs.items()},
    }


def list_workers(session: Session) -> list[WorkerNode]:
    return list(session.scalars(select(WorkerNode).order_by(WorkerNode.id)).all())


def agent_states(session: Session) -> dict[str, AgentState]:
    return {state.name: state for state in session.scalars(select(AgentState)).all()}


def agent_job_stats(session: Session, since: datetime) -> dict[str, dict[str, int]]:
    rows = session.execute(
        select(Job.agent, Job.status, func.count())
        .where(Job.agent.is_not(None), or_(Job.finished_at >= since, Job.finished_at.is_(None)))
        .group_by(Job.agent, Job.status)
    ).all()
    stats: dict[str, dict[str, int]] = {}
    for agent, status, count in rows:
        if agent is not None:
            stats.setdefault(agent, {})[status] = int(count)
    return stats


def list_alerts(session: Session, *, status: str | None = None, limit: int = 100) -> list[AlertRecord]:
    query = select(AlertRecord)
    if status:
        query = query.where(AlertRecord.status == status)
    return list(session.scalars(query.order_by(AlertRecord.last_at.desc()).limit(limit)).all())
