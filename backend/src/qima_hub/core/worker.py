"""执行器：领任务 → 在独立子进程里跑子 Agent → 回报结果。服务器和 Windows 上跑的是同一份代码。

为什么每个任务一个子进程：
- 浏览器自动化卡死时可以强制停掉（线程停不掉）
- 某个子 Agent 内存泄漏、崩溃，不会拖垮执行器本身
断网时：结果先存进本机待发箱（var/outbox），联网后自动补发；服务器那边有宽限期，不会因为断网重发。
"""

from __future__ import annotations

import json
import os
import platform
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import httpx
import structlog
from pydantic import SecretStr, ValidationError

from qima_hub.core import logs
from qima_hub.core.alerting import AlertMessage, AlertSender, raise_alert
from qima_hub.core.engine import ConflictError, Engine, JobHeartbeat, JobTicket, NotFoundError
from qima_hub.core.jobrunner import FileEvent, write_json_atomic
from qima_hub.core.registry import AgentNotFound, load_agent_class
from qima_hub.sdk.agent import Agent, InvalidOutput, serialize_result
from qima_hub.sdk.errors import AgentError, NotReady
from qima_hub.sdk.timeutil import now_utc, riyadh_today
from qima_hub.settings import Settings

log = logs.get_logger(__name__)


# ==================================================================== 跑一个任务
def job_log_file(settings: Settings, job_id: str) -> Path:
    return settings.log_dir / "jobs" / riyadh_today().isoformat() / f"{job_id}.log"


def execute_ticket(
    ticket: JobTicket,
    settings: Settings,
    cancel_event: Any,
    *,
    resolve: Callable[[str], type[Agent]] = load_agent_class,
) -> dict[str, Any]:
    """在当前进程里跑一个任务，返回要回报给主 Agent 的内容。子进程、调试命令、测试都用它。"""
    # 任务期间的日志都带上这些字段；任务结束自动恢复，不会串到下一个任务
    with structlog.contextvars.bound_contextvars(
        run_id=ticket.run_id,
        job_id=ticket.job_id,
        flow=ticket.flow_id,
        step=ticket.step,
        agent=ticket.agent,
        business_key=ticket.business_key,
        item_key=ticket.item_key or None,
        attempt=ticket.attempt,
        dry_run=ticket.dry_run or None,
    ):
        return _execute(ticket, settings, cancel_event, resolve)


def _execute(
    ticket: JobTicket,
    settings: Settings,
    cancel_event: Any,
    resolve: Callable[[str], type[Agent]],
) -> dict[str, Any]:
    from qima_hub.core.context import JobContext

    job_log = logs.get_logger(f"qima_hub.agents.{ticket.agent}")
    started = time.monotonic()
    try:
        agent_cls = resolve(ticket.agent)
    except AgentNotFound as error:
        return {
            "status": "failed",
            "kind": "agent_missing",
            "message": f"这台执行器上加载不了子 Agent「{ticket.agent}」：{error.reason}。请更新这台电脑上的代码。",
        }
    try:
        data = agent_cls.input_model.model_validate(ticket.input)
    except ValidationError as error:
        return {"status": "failed", "kind": "invalid_input", "message": f"输入不符合要求：{error}"}

    ctx = JobContext(
        ticket,
        settings=settings,
        cancel_event=cancel_event,
        log=job_log,
        session_factory=_session_factory(settings) if ticket.runs_on == "server" else None,
        llm_factory=_llm_factory(settings),
    )
    job_log.info("子 Agent 开始")
    try:
        result = agent_cls().run(data, ctx)
        outcome, output, note, spawn, signals = serialize_result(agent_cls, result)
    except AgentError as error:
        ctx.finish(success=False)
        job_log.warning("子 Agent 报错", kind=error.kind, error=error.message)
        report: dict[str, Any] = {
            "status": "failed",
            "kind": error.kind,
            "message": error.message,
            "details": dict(error.details),
            "alerts": ctx.alerts,
        }
        if isinstance(error, NotReady):
            report["retry_after_seconds"] = error.retry_after_seconds
        return report
    except InvalidOutput as error:
        ctx.finish(success=False)
        job_log.error("子 Agent 返回的结果不合规", error=str(error))
        return {"status": "failed", "kind": "invalid_output", "message": str(error), "alerts": ctx.alerts}
    except Exception as error:  # noqa: BLE001 - 代码 bug 也要回报，由主 Agent 按规则处理
        ctx.finish(success=False)
        job_log.exception("子 Agent 意外出错")
        return {
            "status": "failed",
            "kind": "crash",
            "message": f"程序出错：{type(error).__name__}: {error}",
            "details": {"traceback": traceback.format_exc()[-6000:]},
            "alerts": ctx.alerts,
        }
    try:
        ctx.finish(success=True)
    except Exception as error:  # noqa: BLE001
        job_log.exception("提交数据库失败")
        return {
            "status": "failed",
            "kind": "crash",
            "message": f"提交数据库失败：{error}",
            "alerts": ctx.alerts,
        }
    seconds = round(time.monotonic() - started, 1)
    job_log.info("子 Agent 完成", outcome=outcome, seconds=seconds)
    return {
        "status": "succeeded",
        "outcome": outcome,
        "output": output,
        "note": note,
        "spawn": spawn,
        "signals": signals,
        "alerts": ctx.alerts,
        "seconds": seconds,
    }


def _session_factory(settings: Settings) -> Any:
    def factory() -> Any:
        from qima_hub.core.db import create_db_engine, make_sessionmaker

        return make_sessionmaker(create_db_engine(settings.database_url))()

    return factory


def _llm_factory(settings: Settings) -> Any:
    def factory() -> Any:
        from qima_hub.integrations.llm import build_llm

        return build_llm(settings)

    return factory


def settings_env(settings: Settings) -> dict[str, str]:
    """把配置转成 QIMA_* 环境变量传给子进程（子进程不再读 .env，保证两边配置完全一样）。"""
    env: dict[str, str] = {}
    for name in Settings.model_fields:
        value = getattr(settings, name)
        if value is None:
            continue
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        elif isinstance(value, bool):
            value = "true" if value else "false"
        env[f"QIMA_{name.upper()}"] = str(value)
    return env


# ==================================================================== 执行方式
@dataclass
class RunningJob:
    ticket: JobTicket
    started: float
    log_file: Path
    cancel_event: Any
    handle: Any = None
    report: dict[str, Any] | None = None
    last_heartbeat: float = 0.0
    cancel_sent_at: float | None = None
    holder: dict[str, Any] = field(default_factory=dict)


class Executor(Protocol):
    def start(self, ticket: JobTicket) -> RunningJob: ...

    def poll(self, job: RunningJob) -> dict[str, Any] | None: ...

    def kill(self, job: RunningJob) -> None: ...


class SubprocessExecutor:
    """正式环境用：每个任务一个子进程（python -m qima_hub.core.jobrunner），超时可以连同浏览器驱动一起强制停掉。"""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.exchange_dir = settings.work_dir / "_jobs"
        self.exchange_dir.mkdir(parents=True, exist_ok=True)
        self._env = {**os.environ, **settings_env(settings), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}

    def start(self, ticket: JobTicket) -> RunningJob:
        ticket_path = self.exchange_dir / f"{ticket.job_id}.ticket.json"
        result_path = self.exchange_dir / f"{ticket.job_id}.result.json"
        cancel_path = self.exchange_dir / f"{ticket.job_id}.cancel"
        for stale in (result_path, cancel_path):
            stale.unlink(missing_ok=True)
        write_json_atomic(ticket_path, ticket.to_dict())
        kwargs: dict[str, Any] = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "qima_hub.core.jobrunner",
                str(ticket_path),
                str(result_path),
                str(cancel_path),
            ],
            env=self._env,
            stdin=subprocess.DEVNULL,
            **kwargs,
        )
        return RunningJob(
            ticket=ticket,
            started=time.monotonic(),
            log_file=job_log_file(self.settings, ticket.job_id),
            cancel_event=FileEvent(cancel_path),
            handle=process,
            last_heartbeat=time.monotonic(),
            holder={"files": [ticket_path, result_path, cancel_path], "result": result_path},
        )

    def poll(self, job: RunningJob) -> dict[str, Any] | None:
        process: subprocess.Popen[bytes] = job.handle
        code = process.poll()
        if code is None:
            return None
        report: dict[str, Any] | None = None
        result_path: Path = job.holder["result"]
        if result_path.exists():
            try:
                report = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                report = None
        self._cleanup(job)
        if report:
            return report
        return {
            "status": "failed",
            "kind": "crash",
            "message": f"子进程异常退出（退出码 {code}），没有回报结果",
        }

    def kill(self, job: RunningJob) -> None:
        process: subprocess.Popen[bytes] = job.handle
        if process.poll() is None:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False
                )
            else:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(10)
                except ProcessLookupError:
                    pass
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                process.kill()
        self._cleanup(job)

    @staticmethod
    def _cleanup(job: RunningJob) -> None:
        for path in job.holder.get("files", []):
            Path(path).unlink(missing_ok=True)


class InlineExecutor:
    """测试和调试用：在当前进程里跑（threaded=False 时直接同步跑完）。"""

    def __init__(
        self,
        settings: Settings,
        *,
        threaded: bool = False,
        resolve: Callable[[str], type[Agent]] = load_agent_class,
    ) -> None:
        self.settings = settings
        self.threaded = threaded
        self.resolve = resolve

    def start(self, ticket: JobTicket) -> RunningJob:
        cancel_event = threading.Event()
        job = RunningJob(
            ticket=ticket,
            started=time.monotonic(),
            log_file=job_log_file(self.settings, ticket.job_id),
            cancel_event=cancel_event,
            last_heartbeat=time.monotonic(),
        )
        if not self.threaded:
            job.report = execute_ticket(ticket, self.settings, cancel_event, resolve=self.resolve)
            return job

        def target() -> None:
            job.holder["report"] = execute_ticket(ticket, self.settings, cancel_event, resolve=self.resolve)

        job.handle = threading.Thread(target=target, name=f"job-{ticket.job_id[:8]}", daemon=True)
        job.handle.start()
        return job

    def poll(self, job: RunningJob) -> dict[str, Any] | None:
        if job.report is not None:
            return job.report
        if job.handle is not None and not job.handle.is_alive():
            report: dict[str, Any] = job.holder.get("report") or {
                "status": "failed",
                "kind": "crash",
                "message": "线程异常结束",
            }
            return report
        return None

    def kill(self, job: RunningJob) -> None:
        job.cancel_event.set()


# ==================================================================== 和主 Agent 通信
class TransportUnavailable(Exception):
    """连不上服务器（断网、服务器重启）。结果先存待发箱，稍后再发。"""


class TransportRejected(Exception):
    """服务器拒收（任务已不归我、参数不对）。不要再发了。"""


class Transport(Protocol):
    def heartbeat(self, info: dict[str, Any]) -> dict[str, Any]: ...

    def claim(self, max_jobs: int) -> list[JobTicket]: ...

    def job_heartbeat(self, job_id: str) -> JobHeartbeat: ...

    def complete(self, job_id: str, payload: dict[str, Any]) -> None: ...

    def fail(self, job_id: str, payload: dict[str, Any]) -> None: ...

    def alert(self, payload: dict[str, Any]) -> None: ...


class EngineTransport:
    """直接调用主 Agent：服务器本机、开发模式、测试用。"""

    def __init__(self, engine: Engine, worker_id: str, capabilities: list[str], version: str) -> None:
        self.engine = engine
        self.worker_id = worker_id
        self.capabilities = capabilities
        self.version = version

    def heartbeat(self, info: dict[str, Any]) -> dict[str, Any]:
        return self.engine.worker_heartbeat(
            self.worker_id,
            hostname=socket.gethostname(),
            capabilities=self.capabilities,
            version=self.version,
            info=info,
        )

    def claim(self, max_jobs: int) -> list[JobTicket]:
        return self.engine.claim(self.worker_id, self.capabilities, max_jobs)

    def job_heartbeat(self, job_id: str) -> JobHeartbeat:
        return self.engine.heartbeat_job(job_id, self.worker_id)

    def complete(self, job_id: str, payload: dict[str, Any]) -> None:
        try:
            self.engine.complete_job(
                job_id,
                self.worker_id,
                outcome=payload["outcome"],
                output=payload.get("output") or {},
                note=payload.get("note") or "",
                spawn=payload.get("spawn") or [],
                signals=payload.get("signals") or [],
            )
        except (ConflictError, NotFoundError) as error:
            raise TransportRejected(str(error)) from error

    def fail(self, job_id: str, payload: dict[str, Any]) -> None:
        try:
            self.engine.fail_job(
                job_id,
                self.worker_id,
                kind=payload["kind"],
                message=payload.get("message") or "",
                details=payload.get("details") or {},
                retry_after_seconds=payload.get("retry_after_seconds"),
            )
        except (ConflictError, NotFoundError) as error:
            raise TransportRejected(str(error)) from error

    def alert(self, payload: dict[str, Any]) -> None:
        with self.engine.sessions.begin() as session:
            raise_alert(
                session,
                level=str(payload.get("level") or "warning"),
                key=str(payload.get("key") or payload.get("title")),
                title=str(payload.get("title") or "执行器告警"),
                body=str(payload.get("body") or ""),
                source=self.worker_id,
                now=self.engine.clock(),
            )


class HttpTransport:
    """Windows 执行器用：通过 HTTPS 找服务器上的主 Agent。"""

    def __init__(
        self,
        base_url: str,
        worker_id: str,
        token: str,
        capabilities: list[str],
        version: str,
        *,
        client: httpx.Client | None = None,
        timeout: float = 20.0,
    ) -> None:
        self.base = base_url.rstrip("/") + "/api/worker"
        self.worker_id = worker_id
        self.capabilities = capabilities
        self.version = version
        self.client = client or httpx.Client(timeout=timeout)
        self.headers = {"Authorization": f"Bearer {token}", "X-Worker-Id": worker_id}

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            response = self.client.post(f"{self.base}{path}", json=payload, headers=self.headers)
        except httpx.HTTPError as error:
            raise TransportUnavailable(f"连不上服务器：{error}") from error
        if response.status_code >= 500:
            raise TransportUnavailable(f"服务器出错（HTTP {response.status_code}）")
        try:
            body: dict[str, Any] = response.json()
        except ValueError:
            body = {}
        if response.status_code in (401, 403):
            raise TransportUnavailable(
                "服务器不认这台执行器的口令，请检查 QIMA_WORKER_ID 和 QIMA_WORKER_TOKEN"
            )
        if response.status_code >= 400:
            raise TransportRejected(str(body.get("error") or f"HTTP {response.status_code}"))
        return body

    def heartbeat(self, info: dict[str, Any]) -> dict[str, Any]:
        return self._post(
            "/heartbeat",
            {
                "hostname": socket.gethostname(),
                "capabilities": self.capabilities,
                "version": self.version,
                "info": info,
            },
        )

    def claim(self, max_jobs: int) -> list[JobTicket]:
        body = self._post("/claim", {"capabilities": self.capabilities, "max_jobs": max_jobs})
        return [JobTicket.from_dict(item) for item in body.get("jobs", [])]

    def job_heartbeat(self, job_id: str) -> JobHeartbeat:
        body = self._post(f"/jobs/{job_id}/heartbeat", {})
        return JobHeartbeat(ok=bool(body.get("ok")), cancel_requested=bool(body.get("cancel_requested")))

    def complete(self, job_id: str, payload: dict[str, Any]) -> None:
        self._post(f"/jobs/{job_id}/complete", payload)

    def fail(self, job_id: str, payload: dict[str, Any]) -> None:
        self._post(f"/jobs/{job_id}/fail", payload)

    def alert(self, payload: dict[str, Any]) -> None:
        self._post("/alerts", payload)


# ==================================================================== 待发箱
class Outbox:
    """断网时没送出去的结果，存成文件，联网后按顺序补发。"""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def save(self, job_id: str, action: str, payload: dict[str, Any]) -> None:
        target = self.directory / f"{job_id}.json"
        temp = target.with_suffix(".tmp")
        record = {"job_id": job_id, "action": action, "payload": payload, "saved_at": now_utc().isoformat()}
        temp.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, target)

    def count(self) -> int:
        return len(list(self.directory.glob("*.json")))

    def flush(self, transport: Transport) -> int:
        delivered = 0
        for path in sorted(self.directory.glob("*.json"), key=lambda item: item.stat().st_mtime):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                log.error("待发箱里有坏文件，已改名跳过", file=str(path))
                path.rename(path.with_suffix(".broken"))
                continue
            try:
                if record["action"] == "complete":
                    transport.complete(record["job_id"], record["payload"])
                else:
                    transport.fail(record["job_id"], record["payload"])
            except TransportUnavailable:
                return delivered
            except TransportRejected as error:
                log.warning(
                    "补发的结果被服务器拒收（已过期），丢弃", job_id=record["job_id"], reason=str(error)
                )
            path.unlink(missing_ok=True)
            delivered += 1
        if delivered:
            log.info("断网期间的结果已补发", count=delivered)
        return delivered


# ==================================================================== 执行器主循环
class Worker:
    HEARTBEAT_SECONDS = 30.0
    CANCEL_GRACE_SECONDS = 30.0
    SERVER_LOST_ALERT_MINUTES = 10.0

    def __init__(
        self,
        transport: Transport,
        executor: Executor,
        *,
        worker_id: str,
        concurrency: int,
        poll_seconds: float,
        outbox: Outbox,
        direct_alert: AlertSender | None = None,
    ) -> None:
        self.transport = transport
        self.executor = executor
        self.worker_id = worker_id
        self.concurrency = max(1, concurrency)
        self.poll_seconds = poll_seconds
        self.outbox = outbox
        self.direct_alert = direct_alert
        self.running: dict[str, RunningJob] = {}
        self.enabled = True
        self._last_worker_heartbeat = 0.0
        self._offline_since: float | None = None
        self._offline_alerted = False

    # ---------------------------------------------------------------- 主循环
    def run_forever(self, stop: threading.Event) -> None:
        log.info("执行器启动", worker=self.worker_id, concurrency=self.concurrency)
        while not stop.is_set():
            try:
                busy = self.run_once()
            except Exception:
                log.exception("执行器循环出错，稍后继续")
                busy = False
            stop.wait(1.0 if busy or self.running else self.poll_seconds)
        log.info("执行器正在停止，等待正在跑的任务结束", running=len(self.running))
        deadline = time.monotonic() + 120
        while self.running and time.monotonic() < deadline:
            self._check_running()
            time.sleep(1.0)
        for job in list(self.running.values()):
            log.warning(
                "任务还没跑完就停止了执行器，强制结束（主 Agent 会按失联处理）", job_id=job.ticket.job_id
            )
            self.executor.kill(job)
        log.info("执行器已停止")

    def run_once(self) -> bool:
        now = time.monotonic()
        # 断网期间每一轮都探测一次，网一通马上补发结果、继续领任务
        heartbeat_due = now - self._last_worker_heartbeat >= self.HEARTBEAT_SECONDS
        if heartbeat_due or self._last_worker_heartbeat == 0.0 or self._offline_since is not None:
            self._send_worker_heartbeat(now)
        if self._offline_since is None:
            self.outbox.flush(self.transport)
        self._check_running()
        free = self.concurrency - len(self.running)
        if free <= 0 or not self.enabled or self._offline_since is not None:
            return False
        try:
            tickets = self.transport.claim(free)
        except TransportUnavailable as error:
            self._mark_offline(str(error))
            return False
        for ticket in tickets:
            log.info("开始任务", job_id=ticket.job_id, agent=ticket.agent, business_key=ticket.business_key)
            self.running[ticket.job_id] = self.executor.start(ticket)
        if tickets:
            self._check_running()
        return bool(tickets)

    def _send_worker_heartbeat(self, now: float) -> None:
        info = {
            "pid": os.getpid(),
            "os": platform.platform(),
            "python": platform.python_version(),
            "running_jobs": sorted(self.running),
            "outbox": self.outbox.count(),
        }
        try:
            reply = self.transport.heartbeat(info)
        except (TransportUnavailable, TransportRejected) as error:
            self._mark_offline(str(error))
            return
        self._last_worker_heartbeat = now
        self.enabled = bool(reply.get("enabled", True))
        if self._offline_since is not None:
            log.info("重新连上服务器")
        self._offline_since = None
        self._offline_alerted = False

    def _mark_offline(self, reason: str) -> None:
        now = time.monotonic()
        if self._offline_since is None:
            self._offline_since = now
            log.warning("连不上服务器，任务结果会先存本机，联网后补发", reason=reason)
        minutes = (now - self._offline_since) / 60
        if minutes >= self.SERVER_LOST_ALERT_MINUTES and not self._offline_alerted and self.direct_alert:
            self._offline_alerted = True
            message = AlertMessage(
                level="critical",
                title=f"执行器 {self.worker_id} 连不上服务器已 {int(minutes)} 分钟",
                body=f"最后一次错误：{reason}\n可能是办公室断网或服务器宕机。发布和采集都会暂停，恢复后自动继续。",
                source=self.worker_id,
                count=1,
                first_at=now_utc(),
                last_at=now_utc(),
            )
            try:
                self.direct_alert.send(message)
            except Exception:
                log.exception("直接发飞书告警失败")

    # ---------------------------------------------------------------- 正在跑的任务
    def _check_running(self) -> None:
        now = time.monotonic()
        for job_id, job in list(self.running.items()):
            report = self.executor.poll(job)
            if report is not None:
                del self.running[job_id]
                self._deliver(job, report)
                continue
            limit = job.ticket.timeout_seconds
            if now - job.started > limit + 5:
                log.error("任务超时，强制停止", job_id=job_id, seconds=limit)
                self.executor.kill(job)
                del self.running[job_id]
                self._deliver(
                    job,
                    {"status": "failed", "kind": "timeout", "message": f"超过 {limit} 秒没跑完，已强制停止"},
                )
                continue
            if job.cancel_sent_at is not None and now - job.cancel_sent_at > self.CANCEL_GRACE_SECONDS:
                self.executor.kill(job)
                del self.running[job_id]
                self._deliver(
                    job, {"status": "failed", "kind": "cancelled", "message": "收到停止指令后强制结束"}
                )
                continue
            if now - job.last_heartbeat >= max(5.0, job.ticket.lease_seconds / 3):
                try:
                    beat = self.transport.job_heartbeat(job_id)
                except (TransportUnavailable, TransportRejected):
                    continue
                job.last_heartbeat = now
                if (beat.cancel_requested or not beat.ok) and job.cancel_sent_at is None:
                    log.warning("收到停止指令", job_id=job_id, lost=not beat.ok)
                    job.cancel_event.set()
                    job.cancel_sent_at = now

    def _deliver(self, job: RunningJob, report: dict[str, Any]) -> None:
        ticket = job.ticket
        for alert in report.pop("alerts", None) or []:
            try:
                self.transport.alert(alert)
            except (TransportUnavailable, TransportRejected):
                log.warning("子 Agent 的告警没送出去", title=alert.get("title"))
        if report.get("status") == "succeeded":
            action = "complete"
            payload = {key: report.get(key) for key in ("outcome", "output", "note", "spawn", "signals")}
        else:
            action = "fail"
            details = dict(report.get("details") or {})
            tail = logs.tail(job.log_file)
            if tail:
                details["log_tail"] = tail
            payload = {
                "kind": report.get("kind") or "crash",
                "message": report.get("message") or "",
                "details": details,
                "retry_after_seconds": report.get("retry_after_seconds"),
            }
        try:
            if action == "complete":
                self.transport.complete(ticket.job_id, payload)
            else:
                self.transport.fail(ticket.job_id, payload)
        except TransportUnavailable as error:
            log.warning("结果暂时送不出去，先存待发箱", job_id=ticket.job_id, reason=str(error))
            self.outbox.save(ticket.job_id, action, payload)
            self._mark_offline(str(error))
        except TransportRejected as error:
            log.warning("结果被服务器拒收", job_id=ticket.job_id, reason=str(error))
