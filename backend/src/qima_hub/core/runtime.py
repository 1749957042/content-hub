"""把主 Agent 的各个零件组装起来。API、主 Agent 循环、执行器、命令行、测试都从这里拿。"""

from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from sqlalchemy import Engine as DbEngine
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from qima_hub.core.alerting import AlertDispatcher, AlertMessage, AlertSender, build_sender, raise_alert
from qima_hub.core.clock import Clock, system_clock
from qima_hub.core.db import Base, create_db_engine, make_sessionmaker
from qima_hub.core.engine import Engine, EngineOptions
from qima_hub.core.flows import FlowCatalog
from qima_hub.core.integrity import check_frozen_zone
from qima_hub.core.logs import get_logger
from qima_hub.core.models import ResourceLock, WorkerNode
from qima_hub.core.monitor import ENGINE_NODE_ID, Monitor
from qima_hub.core.registry import Registry
from qima_hub.core.scheduler import ScheduleDef, ScheduleProblem, Scheduler, load_schedules
from qima_hub.core.version import code_version
from qima_hub.settings import BACKEND_DIR, Settings, get_settings

log = get_logger(__name__)


@dataclass
class Runtime:
    settings: Settings
    db_engine: DbEngine
    sessions: sessionmaker[Session]
    registry: Registry
    catalog: FlowCatalog
    schedules: list[ScheduleDef]
    schedule_problems: list[ScheduleProblem]
    engine: Engine
    clock: Clock
    version: str
    extras: dict[str, Any] = field(default_factory=dict)

    def alert_sender(self) -> AlertSender:
        webhook = self.settings.alert_feishu_webhook
        secret = self.settings.alert_feishu_secret
        return build_sender(
            webhook.get_secret_value() if webhook else None,
            secret.get_secret_value() if secret else None,
            self.settings.alert_keyword,
        )


def build_runtime(
    settings: Settings | None = None,
    *,
    clock: Clock = system_clock,
    registry: Registry | None = None,
    create_tables: bool = False,
) -> Runtime:
    settings = settings or get_settings()
    db_engine = create_db_engine(settings.database_url)
    if create_tables:
        import qima_hub.core.models
        import qima_hub.domain.models  # noqa: F401 - 注册业务表

        Base.metadata.create_all(db_engine)
    sessions = make_sessionmaker(db_engine)
    registry = registry or Registry.discover()
    catalog = FlowCatalog.load(settings.workflows_dir / "flows", registry, settings.env)
    schedules, schedule_problems = load_schedules(settings.workflows_dir / "schedules.yaml", catalog)
    version = code_version()
    engine = Engine(
        sessions,
        registry,
        catalog,
        clock=clock,
        options=EngineOptions(
            lease_seconds=settings.lease_seconds,
            uncertain_grace_minutes=settings.uncertain_grace_minutes,
            breaker_threshold=settings.breaker_threshold,
            public_url=settings.public_url,
            version=version,
        ),
    )
    return Runtime(
        settings=settings,
        db_engine=db_engine,
        sessions=sessions,
        registry=registry,
        catalog=catalog,
        schedules=schedules,
        schedule_problems=schedule_problems,
        engine=engine,
        clock=clock,
        version=version,
    )


def upgrade_database(settings: Settings) -> None:
    """把数据库升级到最新结构（alembic upgrade head）。开发和部署都用它。"""
    from alembic import command
    from alembic.config import Config

    if settings.database_url.startswith("sqlite:///"):
        db_file = settings.database_url.removeprefix("sqlite:///")
        if db_file and db_file != ":memory:":
            from pathlib import Path

            Path(db_file).parent.mkdir(parents=True, exist_ok=True)
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.attributes["database_url"] = settings.database_url
    command.upgrade(config, "head")


# ==================================================================== 主 Agent 的定时循环
class PeriodicLoop:
    """每隔 interval 秒调一次 func。出错只记日志，绝不退出。"""

    def __init__(self, name: str, interval: float, func: Callable[[], object]) -> None:
        self.name = name
        self.interval = interval
        self.func = func

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.func()
            except Exception:
                log.exception("主 Agent 循环出错", loop=self.name)
            stop.wait(self.interval)


def report_integrity(runtime: Runtime) -> None:
    """启动时检查主 Agent 有没有被改过。线上被改过发严重告警（但照常运行，不影响业务）。"""
    problems = check_frozen_zone()
    if not problems:
        return
    summary = "\n".join(problems[:20])
    if runtime.settings.is_prod:
        with runtime.sessions.begin() as session:
            raise_alert(
                session,
                level="critical",
                key="integrity:frozen_zone",
                title="线上主 Agent 的代码和仓库登记的不一致",
                body=f"有人在服务器上直接改了冻结区代码，或者部署不完整：\n{summary}",
                source="engine",
                now=runtime.clock(),
            )
    log.warning("冻结区（主 Agent）和 guard/frozen.lock 不一致", problems=problems[:20])


def build_engine_loops(runtime: Runtime) -> list[PeriodicLoop]:
    settings = runtime.settings
    scheduler = Scheduler(runtime.engine, runtime.schedules, env=settings.env, clock=runtime.clock)
    monitor = Monitor(
        runtime.sessions,
        runtime.catalog,
        runtime.clock,
        offline_minutes=settings.worker_offline_minutes,
        public_url=settings.public_url,
        version=runtime.version,
    )
    dispatcher = AlertDispatcher(
        runtime.sessions,
        runtime.alert_sender(),
        runtime.clock,
        repeat_minutes=settings.alert_repeat_minutes,
        max_per_round=settings.alert_max_per_round,
    )
    return [
        PeriodicLoop("scheduler", 30, scheduler.tick),
        PeriodicLoop("sweeper", 15, runtime.engine.sweep),
        PeriodicLoop("monitor", 60, monitor.check_once),
        PeriodicLoop("alerts", 10, dispatcher.dispatch_once),
    ]


def start_loops(loops: list[PeriodicLoop], stop: threading.Event) -> list[threading.Thread]:
    threads = []
    for loop in loops:
        thread = threading.Thread(target=loop.run, args=(stop,), name=f"loop-{loop.name}", daemon=True)
        thread.start()
        threads.append(thread)
    return threads


class EngineSingleton:
    """保证同一时间只有一个主 Agent 循环在跑（否则告警会重复发）。用一把 90 秒自动过期的锁。"""

    KEY = "engine:singleton"

    def __init__(self, runtime: Runtime, *, ttl_seconds: int = 90) -> None:
        self.runtime = runtime
        self.ttl = timedelta(seconds=ttl_seconds)
        self.instance = uuid.uuid4().hex

    def try_acquire(self) -> bool:
        now = self.runtime.clock()
        try:
            with self.runtime.sessions.begin() as session:
                lock = session.get(ResourceLock, self.KEY, with_for_update=True)
                if lock is None:
                    session.add(ResourceLock(key=self.KEY, job_id=self.instance, expires_at=now + self.ttl))
                    return True
                if lock.job_id == self.instance or lock.expires_at < now:
                    lock.job_id = self.instance
                    lock.expires_at = now + self.ttl
                    return True
                return False
        except IntegrityError:
            return False

    def acquire(self, *, wait_seconds: int = 120) -> bool:
        deadline = time.monotonic() + wait_seconds
        while True:
            if self.try_acquire():
                return True
            if time.monotonic() >= deadline:
                return False
            log.warning("已经有一个主 Agent 在运行，等它的锁过期")
            time.sleep(10)

    def refresh(self) -> None:
        if not self.try_acquire():
            log.critical("主 Agent 的锁被另一个进程拿走了，本进程退出，避免重复处理")
            os._exit(3)

    def release(self) -> None:
        with self.runtime.sessions.begin() as session:
            session.execute(
                delete(ResourceLock).where(ResourceLock.key == self.KEY, ResourceLock.job_id == self.instance)
            )


class EngineWatchdog:
    """API 进程里盯着主 Agent：主 Agent 超过 5 分钟没心跳，直接发飞书（不经过数据库）。互相监控。"""

    def __init__(self, runtime: Runtime, *, stale_minutes: int = 5) -> None:
        self.runtime = runtime
        self.stale = timedelta(minutes=stale_minutes)
        self.alerted = False

    def check_once(self) -> None:
        now = self.runtime.clock()
        with self.runtime.sessions() as session:
            node = session.get(WorkerNode, ENGINE_NODE_ID)
        if node is None or now - node.last_seen_at <= self.stale:
            self.alerted = False
            return
        if self.alerted:
            return
        self.alerted = True
        message = AlertMessage(
            level="critical",
            title="主 Agent（engine）停止工作",
            body=f"主 Agent 超过 {int(self.stale.total_seconds() // 60)} 分钟没有心跳，定时任务、告警、重试都停了。"
            "请登录服务器检查 qima-hub-engine 服务。",
            source="api-watchdog",
            count=1,
            first_at=now,
            last_at=now,
        )
        try:
            self.runtime.alert_sender().send(message)
        except Exception:
            log.exception("看门狗告警发送失败")
