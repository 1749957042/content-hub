"""告警：列表、标记已处理、发测试告警。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from qima_hub.api.deps import current_user, get_runtime
from qima_hub.api.platform.schemas import AlertView, OkResponse
from qima_hub.api.platform.views import alert_view
from qima_hub.core import queries
from qima_hub.core.alerting import raise_alert
from qima_hub.core.models import AlertRecord
from qima_hub.core.runtime import Runtime

router = APIRouter(prefix="/api", tags=["告警"])


@router.get("/alerts", response_model=list[AlertView])
def list_alerts(
    status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    runtime: Runtime = Depends(get_runtime),
    _user: str = Depends(current_user),
) -> list[AlertView]:
    with runtime.sessions() as session:
        return [alert_view(record) for record in queries.list_alerts(session, status=status, limit=limit)]


@router.post("/alerts/{alert_id}/resolve", response_model=OkResponse)
def resolve_alert(
    alert_id: int, runtime: Runtime = Depends(get_runtime), user: str = Depends(current_user)
) -> OkResponse:
    with runtime.sessions.begin() as session:
        record = session.get(AlertRecord, alert_id)
        if record is None:
            raise HTTPException(status_code=404, detail="没有这条告警")
        record.status = "resolved"
        record.resolved_at = runtime.clock()
        record.resolved_by = user
    return OkResponse()


@router.post("/alerts/test", response_model=OkResponse)
def send_test_alert(runtime: Runtime = Depends(get_runtime), user: str = Depends(current_user)) -> OkResponse:
    """发一条测试告警，用来确认飞书群机器人配置对不对（10 秒内会出现在群里）。"""
    now = runtime.clock()
    with runtime.sessions.begin() as session:
        raise_alert(
            session,
            level="info",
            key=f"test:{now.isoformat()}",
            title="测试告警",
            body=f"{user} 在内容工厂页面上发的测试告警。收到说明飞书群机器人配置正确。",
            source="api",
            now=now,
        )
    return OkResponse()
