"""代码版本：执行器上报给服务器，对不上就告警（防止有人直接在 Windows 上改代码而仓库里没有）。"""

from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path

from qima_hub import __version__

REPO_DIR = Path(__file__).resolve().parents[4]


@lru_cache
def code_version() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short=8", "HEAD"],
            cwd=REPO_DIR,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return __version__
    commit = result.stdout.strip()
    if result.returncode != 0 or not commit:
        return __version__
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no"],
        cwd=REPO_DIR,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    ).stdout.strip()
    return f"{__version__}+{commit}" + ("-改动未提交" if dirty else "")
