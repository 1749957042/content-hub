"""命令行入口：在 backend/ 目录下运行 uv run qima-hub --help 查看全部命令。"""

from __future__ import annotations

import contextlib
import json
import signal
import socket
import threading
from pathlib import Path
from typing import Any

import typer

from qima_hub import __version__
from qima_hub.settings import Settings, get_settings

app = typer.Typer(
    help="QIMA 内容工厂。所有命令都在 backend/ 目录下用 `uv run qima-hub 命令` 运行。",
    no_args_is_help=True,
    add_completion=False,
)
flow_app = typer.Typer(help="流程：查看、检查、手动启动", no_args_is_help=True)
agent_app = typer.Typer(help="子 Agent：列表、检查、新建、单独运行调试", no_args_is_help=True)
db_app = typer.Typer(help="数据库：升级结构、生成迁移文件", no_args_is_help=True)
alert_app = typer.Typer(help="告警：测试飞书群机器人", no_args_is_help=True)
app.add_typer(flow_app, name="flow")
app.add_typer(agent_app, name="agent")
app.add_typer(db_app, name="db")
app.add_typer(alert_app, name="alert")


def _setup(role: str, settings: Settings, *, to_file: bool = True) -> None:
    from qima_hub.core.logs import setup_logging

    setup_logging(
        role,
        level=settings.log_level,
        log_dir=settings.log_dir if to_file else None,
        json_console=settings.log_json,
    )


def _wait(stop: threading.Event) -> None:
    def handle(_signum: int, _frame: Any) -> None:
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(ValueError, OSError):
            signal.signal(sig, handle)
    try:
        while not stop.wait(1.0):
            pass
    except KeyboardInterrupt:
        stop.set()


def _print_summary(runtime: Any) -> None:
    active = [flow.id for flow in runtime.catalog.all() if runtime.catalog.is_active(flow.id)]
    typer.echo(f"环境：{runtime.settings.env}　版本：{runtime.version}")
    typer.echo(f"子 Agent：{len(runtime.registry.names())} 个　可用流程：{', '.join(active) or '无'}")
    for name, reason in runtime.registry.broken.items():
        typer.secho(f"  ✗ 子 Agent {name} 加载失败：{reason}", fg="red")
    errors = runtime.catalog.errors()
    for problem in errors:
        typer.secho(f"  ✗ 流程 {problem.flow}：{problem.message}", fg="red")


def _parse_input(text: str | None, file: Path | None) -> dict[str, Any]:
    if file is not None:
        text = file.read_text(encoding="utf-8")
    if not text:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise typer.BadParameter(f"输入不是合法的 JSON：{error}") from error
    if not isinstance(data, dict):
        raise typer.BadParameter('输入必须是 JSON 对象，如 {"video_code": "AB-1210-01-TK26"}')
    return data


# ==================================================================== 启动
@app.command()
def dev(
    port: int = typer.Option(8000, help="接口端口"),
    worker: bool = typer.Option(True, help="是否同时启动执行器"),
    inline: bool = typer.Option(False, help="子 Agent 在当前进程里跑（方便打断点；没有超时强制停止）"),
    capabilities: str = typer.Option("server,windows", help="本机执行器能跑哪类子 Agent"),
) -> None:
    """本机开发：一条命令启动 接口 + 主 Agent + 执行器。数据库自动建好（backend/var/dev.db）。"""
    import uvicorn

    from qima_hub.api.app import create_app
    from qima_hub.core.runtime import (
        build_engine_loops,
        build_runtime,
        report_integrity,
        start_loops,
        upgrade_database,
    )
    from qima_hub.core.worker import EngineTransport, InlineExecutor, Outbox, SubprocessExecutor, Worker

    settings = get_settings()
    if settings.is_prod:
        typer.secho("dev 命令不能在正式环境（QIMA_ENV=prod）使用", fg="red")
        raise typer.Exit(1)
    _setup("dev", settings)
    upgrade_database(settings)
    runtime = build_runtime(settings)
    _print_summary(runtime)
    report_integrity(runtime)
    stop = threading.Event()
    start_loops(build_engine_loops(runtime), stop)
    if worker:
        caps = [item.strip() for item in capabilities.split(",") if item.strip()]
        transport = EngineTransport(runtime.engine, settings.worker_id, caps, runtime.version)
        executor = InlineExecutor(settings, threaded=True) if inline else SubprocessExecutor(settings)
        local_worker = Worker(
            transport,
            executor,
            worker_id=settings.worker_id,
            concurrency=settings.worker_concurrency,
            poll_seconds=2.0,
            outbox=Outbox(settings.outbox_dir),
        )
        threading.Thread(target=local_worker.run_forever, args=(stop,), name="worker", daemon=True).start()
    typer.secho(
        f"接口文档：http://127.0.0.1:{port}/api/docs　前端：另开窗口 cd frontend && npm run dev", fg="green"
    )
    try:
        uvicorn.run(create_app(runtime), host="127.0.0.1", port=port, log_config=None)
    finally:
        stop.set()


@app.command()
def api(
    host: str | None = typer.Option(None, help="默认 QIMA_API_HOST"),
    port: int | None = typer.Option(None, help="默认 QIMA_API_PORT"),
) -> None:
    """正式环境的接口服务。前面由 nginx 提供 HTTPS 和工作台统一登录。"""
    import uvicorn

    from qima_hub.api.app import create_app

    settings = get_settings()
    _setup("api", settings)
    uvicorn.run(
        create_app(),
        host=host or settings.api_host,
        port=port or settings.api_port,
        log_config=None,
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1",
    )


@app.command()
def engine() -> None:
    """主 Agent 的后台循环：定时启动流程、处理超时和失联、巡检、发告警。服务器上只开一个。"""
    from qima_hub.core.logs import get_logger
    from qima_hub.core.runtime import (
        EngineSingleton,
        PeriodicLoop,
        build_engine_loops,
        build_runtime,
        report_integrity,
        start_loops,
    )

    settings = get_settings()
    _setup("engine", settings)
    log = get_logger("qima_hub.engine")
    runtime = build_runtime(settings)
    singleton = EngineSingleton(runtime)
    if not singleton.acquire():
        log.critical("已经有一个主 Agent 在运行，本进程退出")
        raise typer.Exit(2)
    report_integrity(runtime)
    _print_summary(runtime)
    stop = threading.Event()
    start_loops([*build_engine_loops(runtime), PeriodicLoop("singleton", 30, singleton.refresh)], stop)
    log.info("主 Agent 已启动")
    _wait(stop)
    singleton.release()
    log.info("主 Agent 已停止")


@app.command()
def worker(
    local: bool = typer.Option(False, help="服务器本机：直接连数据库，不走 HTTP"),
) -> None:
    """执行器：领任务、跑子 Agent、回报结果。Windows 发布电脑上配置 QIMA_WORKER_CAPABILITIES=windows。"""
    from qima_hub.core.alerting import build_sender
    from qima_hub.core.runtime import build_runtime
    from qima_hub.core.version import code_version
    from qima_hub.core.worker import (
        EngineTransport,
        HttpTransport,
        Outbox,
        SubprocessExecutor,
        Transport,
        Worker,
    )

    settings = get_settings()
    _setup("worker", settings)
    caps = settings.capabilities()
    version = code_version()
    transport: Transport
    if local:
        runtime = build_runtime(settings)
        transport = EngineTransport(runtime.engine, settings.worker_id, caps, version)
    else:
        if settings.worker_token is None:
            typer.secho("没有配置 QIMA_WORKER_TOKEN（找架构组要，写进 backend/.env）", fg="red")
            raise typer.Exit(1)
        transport = HttpTransport(
            settings.server_url, settings.worker_id, settings.worker_token.get_secret_value(), caps, version
        )
    webhook = settings.alert_feishu_webhook
    secret = settings.alert_feishu_secret
    direct = (
        build_sender(
            webhook.get_secret_value(), secret.get_secret_value() if secret else None, settings.alert_keyword
        )
        if webhook
        else None
    )
    runner = Worker(
        transport,
        SubprocessExecutor(settings),
        worker_id=settings.worker_id,
        concurrency=settings.worker_concurrency,
        poll_seconds=settings.worker_poll_seconds,
        outbox=Outbox(settings.outbox_dir),
        direct_alert=direct,
    )
    typer.echo(
        f"执行器 {settings.worker_id}（{socket.gethostname()}）能力：{', '.join(caps)}　版本：{version}"
    )
    stop = threading.Event()
    thread = threading.Thread(target=runner.run_forever, args=(stop,), name="worker")
    thread.start()
    _wait(stop)
    thread.join()


# ==================================================================== 数据库
def _alembic_config(settings: Settings) -> Any:
    from alembic.config import Config

    from qima_hub.settings import BACKEND_DIR

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.attributes["database_url"] = settings.database_url
    return config


@db_app.command("upgrade")
def db_upgrade() -> None:
    """把数据库升级到最新结构。部署时、拉了新代码后运行。"""
    from qima_hub.core.runtime import upgrade_database

    settings = get_settings()
    _setup("cli", settings, to_file=False)
    upgrade_database(settings)
    typer.secho("数据库已是最新结构", fg="green")


@db_app.command("revision")
def db_revision(
    message: str = typer.Option(..., "-m", "--message", help="这次改了什么，如「帖子表加播放倍数」"),
) -> None:
    """改了 domain/models.py 后运行：自动生成迁移文件。生成后必须打开检查，再交架构组评审。"""
    from alembic import command

    from qima_hub.core.runtime import upgrade_database

    settings = get_settings()
    _setup("cli", settings, to_file=False)
    upgrade_database(settings)
    command.revision(_alembic_config(settings), message=message, autogenerate=True)
    typer.secho("已生成迁移文件（backend/migrations/versions/），请检查内容是否只包含你想改的表", fg="yellow")


# ==================================================================== 流程
@flow_app.command("list")
def flow_list() -> None:
    """列出所有流程和状态。"""
    from qima_hub.core.runtime import build_runtime

    settings = get_settings()
    _setup("cli", settings, to_file=False)
    runtime = build_runtime(settings)
    for flow in runtime.catalog.all():
        reason = runtime.catalog.inactive_reason(flow.id)
        mark = typer.style("可用", fg="green") if reason is None else typer.style("未启用", fg="yellow")
        typer.echo(f"{mark}  {flow.id:<20} {flow.title}" + (f"（{reason}）" if reason else ""))


@flow_app.command("check")
def flow_check() -> None:
    """检查所有流程和定时任务的写法。有错误时退出码为 1（CI 会拦下）。"""
    from qima_hub.core.runtime import build_runtime

    settings = get_settings()
    _setup("cli", settings, to_file=False)
    runtime = build_runtime(settings)
    failed = False
    for name, reason in runtime.registry.broken.items():
        failed = True
        typer.secho(f"✗ 子 Agent {name} 加载失败：{reason}", fg="red")
    for problem in runtime.catalog.problems:
        color = "red" if problem.level == "error" else "yellow"
        failed = failed or problem.level == "error"
        typer.secho(
            f"{'✗' if problem.level == 'error' else '!'} 流程 {problem.flow}：{problem.message}", fg=color
        )
    for schedule_problem in runtime.schedule_problems:
        color = "red" if schedule_problem.level == "error" else "yellow"
        failed = failed or schedule_problem.level == "error"
        typer.secho(
            f"{'✗' if schedule_problem.level == 'error' else '!'} 定时：{schedule_problem.message}", fg=color
        )
    if failed:
        raise typer.Exit(1)
    typer.secho("流程和定时任务检查通过（黄色是提醒，不影响运行）", fg="green")


@flow_app.command("show")
def flow_show(flow_id: str, mermaid: bool = typer.Option(False, help="输出 Mermaid 流程图")) -> None:
    """查看一个流程的步骤。"""
    from qima_hub.core.runtime import build_runtime

    settings = get_settings()
    _setup("cli", settings, to_file=False)
    runtime = build_runtime(settings)
    flow = runtime.catalog.get(flow_id)
    if mermaid:
        typer.echo(flow.mermaid())
        return
    typer.echo(f"{flow.title}（{flow.id}）{flow.description}")
    for name, step in flow.steps.items():
        routes = "，".join(f"{outcome}→{target}" for outcome, target in step.routes().items())
        typer.echo(
            f"  {name:<16} [{step.type}] {step.title or ''}  子 Agent：{step.agent or '-'}  去向：{routes}"
        )


@flow_app.command("start")
def flow_start(
    flow_id: str,
    key: str = typer.Option(..., "--key", help="业务编号，如成片编号"),
    input_json: str | None = typer.Option(None, "--input", help='输入 JSON，如 \'{"name": "小王"}\''),
    input_file: Path | None = typer.Option(None, "--input-file", help="输入 JSON 文件"),
    dry_run: bool = typer.Option(False, "--dry-run", help="预览模式：不产生外部动作"),
) -> None:
    """手动启动一个流程（同一个业务编号只会启动一次）。"""
    from qima_hub.core.runtime import build_runtime

    settings = get_settings()
    _setup("cli", settings, to_file=False)
    runtime = build_runtime(settings)
    result = runtime.engine.start_run(
        flow_id, key, _parse_input(input_json, input_file), dry_run=dry_run, started_by="命令行"
    )
    state = "已启动" if result.created else "已经存在（没有重复启动）"
    typer.echo(f"{state}：{result.run_id}")


# ==================================================================== 子 Agent
@agent_app.command("list")
def agent_list() -> None:
    """列出所有子 Agent。"""
    from qima_hub.core.registry import Registry

    registry = Registry.discover()
    for info in registry.infos():
        typer.echo(
            f"{info.name:<24} {info.title:<16} 负责人：{info.owner:<8} 在：{info.runs_on:<8} 外部动作：{info.side_effects}"
        )
    for name, reason in registry.broken.items():
        typer.secho(f"✗ {name} 加载失败：{reason}", fg="red")


@agent_app.command("check")
def agent_check() -> None:
    """检查所有子 Agent 能否正常加载。有问题时退出码为 1。"""
    from qima_hub.core.registry import Registry

    registry = Registry.discover()
    if registry.broken:
        for name, reason in registry.broken.items():
            typer.secho(f"✗ {name}：{reason}", fg="red")
        raise typer.Exit(1)
    typer.secho(f"{len(registry.names())} 个子 Agent 全部正常", fg="green")


@agent_app.command("new")
def agent_new(
    name: str = typer.Argument(..., help="英文名，小写加下划线，如 tiktok_publisher"),
    title: str = typer.Option(..., "--title", help="中文名，如「TikTok 发布」"),
    owner: str = typer.Option(..., "--owner", help="负责人"),
    runs_on: str = typer.Option("server", "--runs-on", help="server（服务器）或 windows（发布电脑）"),
    side_effects: str = typer.Option("none", "--side-effects", help="none / internal / external"),
) -> None:
    """按模板新建一个子 Agent（代码、说明、测试都生成好）。"""
    from qima_hub.core.scaffold import ScaffoldError, create_agent

    try:
        target = create_agent(name, title=title, owner=owner, runs_on=runs_on, side_effects=side_effects)
    except ScaffoldError as error:
        typer.secho(str(error), fg="red")
        raise typer.Exit(1) from error
    typer.secho(f"已创建：{target}", fg="green")
    typer.echo("接下来：")
    typer.echo(f"  1. 先写 {name}/AGENT.md：职责、输入输出、业务规则")
    typer.echo(f"  2. 再改 {name}/agent.py 和 {name}/tests/test_agent.py")
    typer.echo("  3. 运行 uv run scripts/check.py（在仓库根目录），全部通过再提交")
    typer.echo("  4. 要接进流程，在 PR 里说明，由架构组改 workflows/flows/*.yaml")


@agent_app.command("run")
def agent_run(
    name: str,
    input_json: str | None = typer.Option(None, "--input", help="输入 JSON"),
    input_file: Path | None = typer.Option(None, "--input-file", help="输入 JSON 文件"),
    real: bool = typer.Option(False, "--real", help="真的执行（默认是预览模式，不产生外部动作）"),
    business_key: str = typer.Option("manual", "--key", help="业务编号（日志里显示用）"),
) -> None:
    """单独跑一个子 Agent 调试，不经过主 Agent。默认预览模式。"""
    from qima_hub.core.db import new_id
    from qima_hub.core.engine import JobTicket
    from qima_hub.core.registry import Registry
    from qima_hub.core.worker import execute_ticket

    settings = get_settings()
    _setup("cli", settings, to_file=False)
    registry = Registry.discover()
    info = registry.info(name)
    if real and info.side_effects == "external":
        confirmed = typer.confirm(
            f"「{info.title}」会产生外部动作（发布、写飞书、发消息），确定真的执行？", default=False
        )
        if not confirmed:
            raise typer.Exit(1)
    payload = _parse_input(input_json, input_file)
    ticket = JobTicket(
        job_id=new_id(),
        run_id="manual",
        flow_id="manual",
        step="manual",
        agent=name,
        item_key="",
        attempt=1,
        input=payload,
        run_input=payload,
        business_key=business_key,
        dry_run=not real,
        timeout_seconds=info.timeout_seconds,
        lease_seconds=settings.lease_seconds,
        side_effects=info.side_effects,
        runs_on=info.runs_on,
    )
    report = execute_ticket(ticket, settings, threading.Event())
    typer.echo(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    if report.get("status") != "succeeded":
        raise typer.Exit(1)


# ==================================================================== 告警、接口定义
@alert_app.command("test")
def alert_test(level: str = typer.Option("info", help="info / warning / error / critical")) -> None:
    """直接发一条测试告警到飞书群，确认 QIMA_ALERT_FEISHU_WEBHOOK 配置正确。"""
    from qima_hub.core.alerting import AlertMessage, LogSender, build_sender
    from qima_hub.sdk.timeutil import now_utc

    settings = get_settings()
    _setup("cli", settings, to_file=False)
    webhook = settings.alert_feishu_webhook
    secret = settings.alert_feishu_secret
    sender = build_sender(
        webhook.get_secret_value() if webhook else None,
        secret.get_secret_value() if secret else None,
        settings.alert_keyword,
    )
    if isinstance(sender, LogSender):
        typer.secho("没有配置 QIMA_ALERT_FEISHU_WEBHOOK，告警只会写日志", fg="yellow")
    now = now_utc()
    sender.send(
        AlertMessage(
            level=level,
            title="测试告警",
            body=f"来自 {socket.gethostname()} 的命令行测试。收到说明配置正确。",
            source="cli",
            count=1,
            first_at=now,
            last_at=now,
        )
    )
    typer.secho("已发送", fg="green")


@app.command()
def openapi(
    out: Path = typer.Option(Path("../frontend/src/api/openapi.json"), help="输出文件"),
) -> None:
    """导出接口定义（前端 npm run gen:api 会调用它，再生成 TypeScript 类型）。"""
    from qima_hub.api.app import create_app
    from qima_hub.core.runtime import build_runtime

    settings = Settings(_env_file=None, env="test", database_url="sqlite://")
    spec = create_app(build_runtime(settings), background=False).openapi()
    spec["info"]["version"] = __version__
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(spec, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    typer.echo(f"已导出：{out}")


if __name__ == "__main__":
    app()
