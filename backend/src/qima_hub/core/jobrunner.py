"""执行器为每个任务启动的子进程入口：python -m qima_hub.core.jobrunner 任务单 结果文件 停止标记

不要手动运行它。调试单个子 Agent 请用：uv run qima-hub agent run 名字 --input '{...}'
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


class FileEvent:
    """用文件当「停止」信号：父进程创建这个文件，子进程里的 ctx.check_cancelled() 就会抛 Cancelled。"""

    def __init__(self, path: Path) -> None:
        self.path = path

    def is_set(self) -> bool:
        return self.path.exists()

    def set(self) -> None:
        self.path.touch()


def write_json_atomic(path: Path, data: object) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, path)


def main(argv: list[str]) -> int:
    from qima_hub.core import logs
    from qima_hub.core.engine import JobTicket
    from qima_hub.core.worker import execute_ticket, job_log_file
    from qima_hub.settings import Settings

    ticket_path, result_path, cancel_path = (Path(item) for item in argv)
    settings = Settings(_env_file=None)  # 配置全部由父进程通过环境变量传入，不再读 .env
    ticket = JobTicket.from_dict(json.loads(ticket_path.read_text(encoding="utf-8")))
    logs.setup_logging(
        "job",
        level=settings.log_level,
        log_dir=None,
        json_console=settings.log_json,
        extra_file=job_log_file(settings, ticket.job_id),
    )
    try:
        report = execute_ticket(ticket, settings, FileEvent(cancel_path))
    except BaseException as error:  # noqa: BLE001 - 任何问题都要写回结果文件
        report = {"status": "failed", "kind": "crash", "message": f"{type(error).__name__}: {error}"}
    write_json_atomic(result_path, report)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
