"""执行器：列表、启用停用；以及执行器和主 Agent 之间的协议（/api/worker/*，用执行器口令认证）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from qima_hub.api.deps import current_user, get_runtime, worker_identity
from qima_hub.api.platform.schemas import (
    ClaimRequest,
    ClaimResponse,
    CompleteRequest,
    FailRequest,
    JobHeartbeatResponse,
    OkResponse,
    WorkerAlertRequest,
    WorkerHeartbeatRequest,
    WorkerHeartbeatResponse,
)
from qima_hub.core.alerting import raise_alert
from qima_hub.core.runtime import Runtime

router = APIRouter(prefix="/api", tags=["执行器"])


@router.post("/workers/{worker_id}/enable", response_model=OkResponse)
def enable_worker(
    worker_id: str, runtime: Runtime = Depends(get_runtime), _user: str = Depends(current_user)
) -> OkResponse:
    runtime.engine.set_worker_enabled(worker_id, True)
    return OkResponse()


@router.post("/workers/{worker_id}/disable", response_model=OkResponse)
def disable_worker(
    worker_id: str, runtime: Runtime = Depends(get_runtime), _user: str = Depends(current_user)
) -> OkResponse:
    """停用后这台执行器不再领新任务（正在跑的会跑完）。换电脑、维护时用。"""
    runtime.engine.set_worker_enabled(worker_id, False)
    return OkResponse()


# ---------------------------------------------------------------- 执行器协议
@router.post("/worker/heartbeat", response_model=WorkerHeartbeatResponse)
def worker_heartbeat(
    body: WorkerHeartbeatRequest,
    worker_id: str = Depends(worker_identity),
    runtime: Runtime = Depends(get_runtime),
) -> WorkerHeartbeatResponse:
    reply = runtime.engine.worker_heartbeat(
        worker_id,
        hostname=body.hostname,
        capabilities=body.capabilities,
        version=body.version,
        info=body.info,
    )
    return WorkerHeartbeatResponse(**reply)


@router.post("/worker/claim", response_model=ClaimResponse)
def worker_claim(
    body: ClaimRequest,
    worker_id: str = Depends(worker_identity),
    runtime: Runtime = Depends(get_runtime),
) -> ClaimResponse:
    tickets = runtime.engine.claim(worker_id, body.capabilities, body.max_jobs)
    return ClaimResponse(jobs=[ticket.to_dict() for ticket in tickets])


@router.post("/worker/jobs/{job_id}/heartbeat", response_model=JobHeartbeatResponse)
def worker_job_heartbeat(
    job_id: str,
    worker_id: str = Depends(worker_identity),
    runtime: Runtime = Depends(get_runtime),
) -> JobHeartbeatResponse:
    beat = runtime.engine.heartbeat_job(job_id, worker_id)
    return JobHeartbeatResponse(ok=beat.ok, cancel_requested=beat.cancel_requested)


@router.post("/worker/jobs/{job_id}/complete", response_model=OkResponse)
def worker_complete(
    job_id: str,
    body: CompleteRequest,
    worker_id: str = Depends(worker_identity),
    runtime: Runtime = Depends(get_runtime),
) -> OkResponse:
    runtime.engine.complete_job(
        job_id,
        worker_id,
        outcome=body.outcome,
        output=body.output,
        note=body.note or "",
        spawn=body.spawn or [],
        signals=body.signals or [],
    )
    return OkResponse()


@router.post("/worker/jobs/{job_id}/fail", response_model=OkResponse)
def worker_fail(
    job_id: str,
    body: FailRequest,
    worker_id: str = Depends(worker_identity),
    runtime: Runtime = Depends(get_runtime),
) -> OkResponse:
    runtime.engine.fail_job(
        job_id,
        worker_id,
        kind=body.kind,
        message=body.message,
        details=body.details,
        retry_after_seconds=body.retry_after_seconds,
    )
    return OkResponse()


@router.post("/worker/alerts", response_model=OkResponse)
def worker_alert(
    body: WorkerAlertRequest,
    worker_id: str = Depends(worker_identity),
    runtime: Runtime = Depends(get_runtime),
) -> OkResponse:
    with runtime.sessions.begin() as session:
        raise_alert(
            session,
            level=body.level,
            key=body.key or f"{worker_id}:{body.title}",
            title=body.title,
            body=body.body,
            source=worker_id,
            now=runtime.clock(),
        )
    return OkResponse()
