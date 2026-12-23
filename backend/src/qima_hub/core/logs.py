"""日志：控制台给人看，文件里每行一条 JSON（方便搜索）。每条日志自动带上流程、步骤、编号、执行器。

- 文件位置：backend/var/logs/<角色>.log（api / engine / worker），每天零点切一个新文件，保留 30 天
- 每个子 Agent 任务另有一份：backend/var/logs/jobs/<日期>/<任务ID>.log，出错时会把最后几十行带回服务器
- 名字里带 secret、token、password、key、cookie 的字段自动打码
"""

from __future__ import annotations

import contextlib
import logging
import re
import sys
from collections.abc import MutableMapping
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Any

import structlog
from structlog.typing import EventDict, Processor

_SECRET_KEY = re.compile(
    r"(secret|token|password|passwd|api_?key|authorization|cookie|webhook)", re.IGNORECASE
)
_SECRET_IN_TEXT = re.compile(r"(open-apis/bot/v2/hook/)[\w-]+")


def _redact(_logger: Any, _method: str, event_dict: EventDict) -> EventDict:
    for key in list(event_dict):
        if key != "event" and _SECRET_KEY.search(key):
            event_dict[key] = "***"
    message = event_dict.get("event")
    if isinstance(message, str) and "hook/" in message:
        event_dict["event"] = _SECRET_IN_TEXT.sub(r"\1***", message)
    return event_dict


def _shared_processors() -> list[Processor]:
    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _redact,
        structlog.processors.StackInfoRenderer(),
    ]


def _json_renderer() -> Processor:
    return structlog.processors.JSONRenderer(ensure_ascii=False, default=str)


def setup_logging(
    role: str,
    *,
    level: str = "INFO",
    log_dir: Path | None = None,
    json_console: bool = False,
    extra_file: Path | None = None,
) -> None:
    """每个进程启动时调一次。role：api、engine、worker、dev、cli、job。"""
    shared = _shared_processors()
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )

    def formatter(renderer: Processor) -> structlog.stdlib.ProcessorFormatter:
        return structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=shared,
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.format_exc_info,
                renderer,
            ],
        )

    stream = sys.stderr
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is not None:
        with contextlib.suppress(ValueError, OSError):
            reconfigure(errors="backslashreplace")
    console = logging.StreamHandler(stream)
    console_renderer: Processor = (
        _json_renderer() if json_console else structlog.dev.ConsoleRenderer(colors=stream.isatty())
    )
    console.setFormatter(formatter(console_renderer))
    handlers: list[logging.Handler] = [console]

    files: list[Path] = []
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        files.append(log_dir / f"{role}.log")
    if extra_file is not None:
        extra_file.parent.mkdir(parents=True, exist_ok=True)
        files.append(extra_file)
    for path in files:
        if path == extra_file:
            handler: logging.Handler = logging.FileHandler(path, encoding="utf-8")
        else:
            handler = TimedRotatingFileHandler(
                path, when="midnight", backupCount=30, encoding="utf-8", utc=True
            )
        handler.setFormatter(formatter(_json_renderer()))
        handlers.append(handler)

    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
        old.close()
    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(level.upper())
    for noisy in ("httpx", "httpcore", "sqlalchemy.engine", "alembic", "uvicorn.access", "multipart"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str = "qima_hub") -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.stdlib.get_logger(name)
    return logger


def bind(**values: Any) -> None:
    """给当前线程之后的所有日志都带上这些字段。"""
    structlog.contextvars.bind_contextvars(**values)


def unbind(*keys: str) -> None:
    structlog.contextvars.unbind_contextvars(*keys)


def clear() -> None:
    structlog.contextvars.clear_contextvars()


def tail(path: Path, lines: int = 60) -> str:
    """文件最后几行，用来把出错任务的日志带回服务器。"""
    if not path.exists():
        return ""
    content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(content[-lines:])


def redact_mapping(values: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    for key in list(values):
        if _SECRET_KEY.search(key):
            values[key] = "***"
    return values
