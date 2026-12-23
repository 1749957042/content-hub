"""流程、流程实例、任务：查看、启动、取消、人工确认、重试、跳过。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from qima_hub.api.deps import current_user, get_runtime
from qima_hub.api.platform.schemas import (
    CancelRequest,
    FlowView,
    OkResponse,
    RunDetail,
    RunList,
    SignalRequest,
    StartRunRequest,
    StartRunResponse,
    WaitingStepView,
)
from qima_hub.api.platform.views import event_view, flow_or_none, flow_view, job_view, run_summary
from qima_hub.core import queries
from qima_hub.core.flows import FlowNotFound
from qima_hub.core.models import JOB_WAITING
from qima_hub.core.runtime import Runtime

router = APIRouter(prefix="/api", tags=["流程"])


@router.get("/flows", response_model=list[FlowView])
def list_flows(runtime: Runtime = Depends(get_runtime), _user: str = Depends(current_user)) -> list[FlowView]:
    return [flow_view(runtime, flow) for flow in runtime.catalog.all()]


@router.get("/flows/{flow_id}", response_model=FlowView)
def get_flow(
    flow_id: str, runtime: Runtime = Depends(get_runtime), _user: str = Depends(current_user)
) -> FlowView:
    try:
        return flow_view(runtime, runtime.catalog.get(flow_id))
    except FlowNotFound as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/flows/{flow_id}/runs", response_model=StartRunResponse)
def start_run(
    flow_id: str,
    body: StartRunRequest,
    runtime: Runtime = Depends(get_runtime),
    user: str = Depends(current_user),
) -> StartRunResponse:
    result = runtime.engine.start_run(
        flow_id, body.business_key, body.input, dry_run=body.dry_run, started_by=user
    )
    return StartRunResponse(run_id=result.run_id, created=result.created)


@router.get("/runs", response_model=RunList)
def list_runs(
    flow_id: str | None = None,
    status: str | None = None,
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    runtime: Runtime = Depends(get_runtime),
    _user: str = Depends(current_user),
) -> RunList:
    with runtime.sessions() as session:
        rows, total = queries.list_runs(
            session, flow_id=flow_id, status=status, q=q, limit=limit, offset=offset
        )
        items = [run_summary(runtime, run) for run in rows]
    return RunList(items=items, total=total)


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(
    run_id: str, runtime: Runtime = Depends(get_runtime), _user: str = Depends(current_user)
) -> RunDetail:
    with runtime.sessions() as session:
        found = queries.run_detail(session, run_id)
        if found is None:
            raise HTTPException(status_code=404, detail="没有这个流程实例")
        run, jobs, events = found
        flow = flow_or_none(runtime, run.flow_id)
        waiting = []
        for job in jobs:
            if job.status == JOB_WAITING and flow and job.step in flow.steps:
                waiting.append(
                    WaitingStepView(
                        step=job.step,
                        title=flow.step_title(job.step),
                        outcomes=list(flow.steps[job.step].routes()),
                    )
                )
        summary = run_summary(runtime, run)
        return RunDetail(
            **summary.model_dump(),
            input=dict(run.input or {}),
            outputs=dict(run.outputs or {}),
            jobs=[job_view(flow, job) for job in jobs],
            events=[event_view(event) for event in events],
            waiting=waiting,
        )


@router.post("/runs/{run_id}/cancel", response_model=OkResponse)
def cancel_run(
    run_id: str,
    body: CancelRequest,
    runtime: Runtime = Depends(get_runtime),
    user: str = Depends(current_user),
) -> OkResponse:
    runtime.engine.cancel_run(run_id, actor=user, reason=body.reason)
    return OkResponse()


@router.post("/runs/{run_id}/signal", response_model=OkResponse)
def signal_run(
    run_id: str,
    body: SignalRequest,
    runtime: Runtime = Depends(get_runtime),
    user: str = Depends(current_user),
) -> OkResponse:
    runtime.engine.signal(run_id, body.step, body.outcome, body.data, actor=user)
    return OkResponse()


@router.post("/jobs/{job_id}/retry", response_model=OkResponse)
def retry_job(
    job_id: str, runtime: Runtime = Depends(get_runtime), user: str = Depends(current_user)
) -> OkResponse:
    runtime.engine.retry_job(job_id, actor=user)
    return OkResponse()


@router.post("/jobs/{job_id}/skip", response_model=OkResponse)
def skip_job(
    job_id: str, runtime: Runtime = Depends(get_runtime), user: str = Depends(current_user)
) -> OkResponse:
    runtime.engine.skip_job(job_id, actor=user)
    return OkResponse()
