"""巡检：执行器离线、任务排着没人做、流程超时没完成。发现问题就记告警。"""

from __future__ import annotations

import socket
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from qima_hub.core.alerting import raise_alert, resolve_alerts
from qima_hub.core.clock import Clock
from qima_hub.core.flows import FlowCatalog
from qima_hub.core.models import JOB_QUEUED, RUN_ACTIVE, FlowRun, Job, WorkerNode
from qima_hub.sdk.timeutil import format_riyadh

ENGINE_NODE_ID = "engine"
RUNS_ON_LABEL = {"server": "服务器", "windows": "Windows 发布电脑"}


class Monitor:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        catalog: FlowCatalog,
        clock: Clock,
        *,
        offline_minutes: int = 3,
        backlog_minutes: int = 10,
        public_url: str = "",
        version: str = "",
    ) -> None:
        self.sessions = sessions
        self.catalog = catalog
        self.clock = clock
        self.offline = timedelta(minutes=offline_minutes)
        self.backlog = timedelta(minutes=backlog_minutes)
        self.public_url = public_url.rstrip("/")
        self.version = version

    def check_once(self) -> None:
        with self.sessions.begin() as session:
            self._engine_heartbeat(session)
            online = self._workers(session)
            self._backlog(session, online)
            self._stuck_runs(session)

    def _engine_heartbeat(self, session: Session) -> None:
        now = self.clock()
        node = session.get(WorkerNode, ENGINE_NODE_ID)
        if node is None:
            node = WorkerNode(id=ENGINE_NODE_ID, first_seen_at=now, last_seen_at=now, enabled=False)
            session.add(node)
        node.hostname = socket.gethostname()
        node.capabilities = ["engine"]
        node.version = self.version[:64]
        node.last_seen_at = now

    def _workers(self, session: Session) -> set[str]:
        now = self.clock()
        cutoff = now - self.offline
        online: set[str] = set()
        workers = session.scalars(select(WorkerNode).where(WorkerNode.enabled.is_(True))).all()
        for worker in workers:
            if worker.id == ENGINE_NODE_ID:
                continue
            if worker.last_seen_at >= cutoff:
                online.update(worker.capabilities or [])
                continue
            waiting = session.scalar(
                select(func.count())
                .select_from(Job)
                .where(Job.status == JOB_QUEUED, Job.runs_on.in_(worker.capabilities or []))
            )
            raise_alert(
                session,
                level="critical" if waiting else "warning",
                key=f"worker_offline:{worker.id}",
                title=f"执行器 {worker.id} 离线",
                body=(
                    f"最后心跳：{format_riyadh(worker.last_seen_at)}\n主机：{worker.hostname}\n"
                    f"现在有 {waiting or 0} 个任务在等它。\n"
                    "Windows 电脑请检查：是否开机并登录、网络是否正常、执行器窗口是否还开着。"
                ),
                source="monitor",
                link=f"{self.public_url}/status" if self.public_url else None,
                now=now,
            )
        return online

    def _backlog(self, session: Session, online: set[str]) -> None:
        now = self.clock()
        rows = session.execute(
            select(Job.runs_on, func.count())
            .where(Job.status == JOB_QUEUED, Job.not_before < now - self.backlog)
            .group_by(Job.runs_on)
        ).all()
        stuck = {runs_on: count for runs_on, count in rows}
        for runs_on in ("server", "windows"):
            key = f"no_worker:{runs_on}"
            count = stuck.get(runs_on, 0)
            if count and runs_on not in online:
                label = RUNS_ON_LABEL.get(runs_on, runs_on)
                raise_alert(
                    session,
                    level="error",
                    key=key,
                    title=f"有 {count} 个任务没人做：{label}上没有在线的执行器",
                    body=f"这些任务已经排队超过 {int(self.backlog.total_seconds() // 60)} 分钟。请启动{label}上的执行器。",
                    source="monitor",
                    link=f"{self.public_url}/status" if self.public_url else None,
                    now=now,
                )
            else:
                resolve_alerts(session, key=key, by="monitor", now=now)

    def _stuck_runs(self, session: Session) -> None:
        now = self.clock()
        limits = {
            flow.id: flow.stuck_after_minutes for flow in self.catalog.all() if flow.stuck_after_minutes
        }
        if not limits:
            return
        runs = session.scalars(
            select(FlowRun).where(FlowRun.status.in_(RUN_ACTIVE), FlowRun.flow_id.in_(list(limits)))
        ).all()
        for run in runs:
            limit = limits[run.flow_id]
            if limit and now - run.created_at > timedelta(minutes=limit):
                flow = self.catalog.get(run.flow_id)
                raise_alert(
                    session,
                    level="warning",
                    key=f"stuck:{run.id}",
                    title=f"{flow.title}超过 {limit} 分钟还没完成：{run.business_key}",
                    body=f"当前停在「{flow.step_title(run.current_step or '')}」。请到流程详情页看看卡在哪。",
                    source="monitor",
                    link=f"{self.public_url}/runs/{run.id}" if self.public_url else None,
                    now=now,
                )
