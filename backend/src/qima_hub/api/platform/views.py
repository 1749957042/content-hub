"""数据库对象 → 接口返回格式。"""

from __future__ import annotations

from qima_hub.api.platform.schemas import (
    AlertView,
    EventView,
    FlowProblemView,
    FlowStepView,
    FlowView,
    JobView,
    RunSummary,
)
from qima_hub.core.flows import FlowDef, FlowNotFound
from qima_hub.core.models import AlertRecord, FlowRun, Job, RunEvent
from qima_hub.core.runtime import Runtime


def flow_or_none(runtime: Runtime, flow_id: str) -> FlowDef | None:
    try:
        return runtime.catalog.get(flow_id)
    except FlowNotFound:
        return None


def flow_view(runtime: Runtime, flow: FlowDef) -> FlowView:
    reason = runtime.catalog.inactive_reason(flow.id)
    return FlowView(
        id=flow.id,
        title=flow.title,
        description=flow.description,
        owner=flow.owner,
        enabled=flow.enabled,
        active=reason is None,
        inactive_reason=reason,
        environments=list(flow.environments) if flow.environments else None,
        start=flow.start,
        steps=[
            FlowStepView(
                name=name,
                title=flow.step_title(name),
                type=step.type,
                agent=step.agent,
                routes=step.routes(),
                on_uncertain=step.on_uncertain,
                on_failure=step.on_failure,
                exclusive=list(step.exclusive),
            )
            for name, step in flow.steps.items()
        ],
        mermaid=flow.mermaid(),
        problems=[
            FlowProblemView(level=p.level, flow=p.flow, message=p.message)
            for p in runtime.catalog.problems
            if p.flow == flow.id
        ],
    )


def run_summary(runtime: Runtime, run: FlowRun) -> RunSummary:
    flow = flow_or_none(runtime, run.flow_id)
    return RunSummary(
        id=run.id,
        flow_id=run.flow_id,
        flow_title=flow.title if flow else run.flow_id,
        business_key=run.business_key,
        status=run.status,
        current_step=run.current_step,
        current_step_title=flow.step_title(run.current_step)
        if flow and run.current_step
        else run.current_step,
        dry_run=run.dry_run,
        started_by=run.started_by,
        error=run.error,
        created_at=run.created_at,
        updated_at=run.updated_at,
        finished_at=run.finished_at,
    )


def job_view(flow: FlowDef | None, job: Job) -> JobView:
    return JobView(
        id=job.id,
        step=job.step,
        step_title=flow.step_title(job.step) if flow else job.step,
        step_type=job.step_type,
        visit=job.visit,
        agent=job.agent,
        item_key=job.item_key,
        status=job.status,
        attempt=job.attempt,
        max_attempts=job.max_attempts,
        runs_on=job.runs_on,
        lease_owner=job.lease_owner,
        outcome=job.outcome,
        note=job.note,
        error_kind=job.error_kind,
        error_message=job.error_message,
        error_details=job.error_details,
        input=job.input or {},
        output=job.output,
        not_before=job.not_before,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


def event_view(event: RunEvent) -> EventView:
    return EventView(
        id=event.id,
        kind=event.kind,
        step=event.step,
        job_id=event.job_id,
        message=event.message,
        actor=event.actor,
        created_at=event.created_at,
    )


def alert_view(record: AlertRecord) -> AlertView:
    return AlertView(
        id=record.id,
        key=record.key,
        level=record.level,
        title=record.title,
        body=record.body,
        source=record.source,
        link=record.link,
        status=record.status,
        count=record.count,
        first_at=record.first_at,
        last_at=record.last_at,
        sent_at=record.sent_at,
        send_error=record.send_error,
        resolved_at=record.resolved_at,
        resolved_by=record.resolved_by,
    )
