"""服务器内部程序调用（如飞书机器人收到群里的「发布」）：启动流程、给等待中的流程发信号。

飞书机器人改造方式：原来写「发布请求表」，改成调这里（Authorization: Bearer QIMA_INTERNAL_TOKEN）。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from qima_hub.api.deps import get_runtime, internal_identity
from qima_hub.api.platform.schemas import (
    InternalSignalRequest,
    InternalStartRequest,
    OkResponse,
    StartRunResponse,
)
from qima_hub.core.runtime import Runtime

router = APIRouter(prefix="/api/internal", tags=["内部调用"])


@router.post("/start", response_model=StartRunResponse)
def internal_start(
    body: InternalStartRequest,
    caller: str = Depends(internal_identity),
    runtime: Runtime = Depends(get_runtime),
) -> StartRunResponse:
    result = runtime.engine.start_run(
        body.flow_id, body.business_key, body.input, dry_run=body.dry_run, started_by=caller
    )
    return StartRunResponse(run_id=result.run_id, created=result.created)


@router.post("/signal", response_model=OkResponse)
def internal_signal(
    body: InternalSignalRequest,
    caller: str = Depends(internal_identity),
    runtime: Runtime = Depends(get_runtime),
) -> OkResponse:
    runtime.engine.signal_by_key(
        body.flow_id, body.business_key, body.step, body.outcome, body.data, actor=caller
    )
    return OkResponse()
