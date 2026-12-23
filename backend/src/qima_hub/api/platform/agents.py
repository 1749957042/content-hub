"""子 Agent：列表、暂停、恢复。"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException

from qima_hub.api.deps import current_user, get_runtime
from qima_hub.api.platform.schemas import AgentList, AgentView, BrokenAgentView, OkResponse, PauseRequest
from qima_hub.core import queries
from qima_hub.core.runtime import Runtime

router = APIRouter(prefix="/api", tags=["子 Agent"])


@router.get("/agents", response_model=AgentList)
def list_agents(runtime: Runtime = Depends(get_runtime), _user: str = Depends(current_user)) -> AgentList:
    now = runtime.clock()
    with runtime.sessions() as session:
        states = queries.agent_states(session)
        stats = queries.agent_job_stats(session, now - timedelta(hours=24))
    used_in: dict[str, list[str]] = {}
    for flow in runtime.catalog.all():
        for step in flow.steps.values():
            if step.agent:
                used_in.setdefault(step.agent, [])
                if flow.id not in used_in[step.agent]:
                    used_in[step.agent].append(flow.id)
    items = []
    for info in runtime.registry.infos():
        state = states.get(info.name)
        items.append(
            AgentView(
                name=info.name,
                title=info.title,
                owner=info.owner,
                description=info.description,
                runs_on=info.runs_on,
                side_effects=info.side_effects,
                outcomes=list(info.outcomes),
                timeout_seconds=info.timeout_seconds,
                max_attempts=info.max_attempts,
                max_concurrency=info.max_concurrency,
                min_interval_seconds=info.min_interval_seconds,
                paused=bool(state and state.paused),
                paused_reason=state.paused_reason if state else None,
                consecutive_page_failures=state.consecutive_page_failures if state else 0,
                stats_24h=stats.get(info.name, {}),
                used_in_flows=used_in.get(info.name, []),
                input_schema=info.input_schema,
                output_schema=info.output_schema,
            )
        )
    broken = [
        BrokenAgentView(name=name, reason=reason) for name, reason in sorted(runtime.registry.broken.items())
    ]
    return AgentList(items=items, broken=broken)


@router.post("/agents/{name}/pause", response_model=OkResponse)
def pause_agent(
    name: str,
    body: PauseRequest,
    runtime: Runtime = Depends(get_runtime),
    user: str = Depends(current_user),
) -> OkResponse:
    if not runtime.registry.has(name):
        raise HTTPException(status_code=404, detail=f"没有子 Agent「{name}」")
    runtime.engine.pause_agent(name, actor=user, reason=body.reason)
    return OkResponse()


@router.post("/agents/{name}/resume", response_model=OkResponse)
def resume_agent(
    name: str, runtime: Runtime = Depends(get_runtime), user: str = Depends(current_user)
) -> OkResponse:
    runtime.engine.resume_agent(name, actor=user)
    return OkResponse()
