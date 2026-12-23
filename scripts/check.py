# /// script
# requires-python = ">=3.11"
# ///
"""提交前的一键检查。人和 AI 工具都用这一条命令：uv run scripts/check.py

  uv run scripts/check.py           全部检查（后端 + 前端 + 冻结区）
  uv run scripts/check.py --fast    只查格式和规则（几秒钟，git 提交前钩子用）
  uv run scripts/check.py --fix     先自动修格式，再检查

全部通过才能提交。哪一项没过，按提示改，不要跳过检查、不要改检查规则。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
FRONTEND = REPO / "frontend"
NPM = "npm.cmd" if os.name == "nt" else "npm"


def run(title: str, command: list[str], cwd: Path) -> bool:
    print(f"\n▶ {title}", flush=True)
    started = time.monotonic()
    env = {**os.environ, "PYTHONUTF8": "1"}
    result = subprocess.run(command, cwd=cwd, env=env, check=False)
    seconds = time.monotonic() - started
    if result.returncode == 0:
        print(f"  ✓ 通过（{seconds:.0f} 秒）", flush=True)
        return True
    print(f"  ✗ 没通过：{title}", flush=True)
    return False


def main(argv: list[str]) -> int:
    fast = "--fast" in argv
    fix = "--fix" in argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    steps: list[tuple[str, list[str], Path]] = []
    if fix:
        steps += [
            ("后端：自动修格式", ["uv", "run", "ruff", "format", "src", "tests"], BACKEND),
            ("后端：自动修规则问题", ["uv", "run", "ruff", "check", "--fix", "src", "tests"], BACKEND),
        ]
        if (FRONTEND / "node_modules").exists():
            steps.append(("前端：自动修格式", [NPM, "run", "format"], FRONTEND))
    guard = ["uv", "run", "--no-project", "python", str(REPO / "scripts" / "guard.py")]
    sync = ["uv", "run", "--no-project", "python", str(REPO / "scripts" / "sync_ai_config.py"), "--check"]
    steps += [
        ("冻结区（主 Agent）没被改动", [*guard, "check"], REPO),
        ("文件编码（UTF-8、没有乱码）", [*guard, "encoding"], REPO),
        ("AI 工具配置两边一致（.agents ↔ .claude）", sync, REPO),
        ("后端：代码格式", ["uv", "run", "ruff", "format", "--check", "src", "tests"], BACKEND),
        ("后端：代码规则", ["uv", "run", "ruff", "check", "src", "tests"], BACKEND),
    ]
    if not fast:
        steps += [
            ("后端：类型检查", ["uv", "run", "mypy"], BACKEND),
            ("后端：子 Agent 能正常加载", ["uv", "run", "qima-hub", "agent", "check"], BACKEND),
            ("后端：流程和定时任务写法", ["uv", "run", "qima-hub", "flow", "check"], BACKEND),
            ("后端：自动测试", ["uv", "run", "pytest", "-q", "-p", "no:warnings"], BACKEND),
        ]
        if shutil.which(NPM) and (FRONTEND / "node_modules").exists():
            steps += [
                ("前端：代码规则", [NPM, "run", "lint"], FRONTEND),
                ("前端：类型检查", [NPM, "run", "type-check"], FRONTEND),
                ("前端：自动测试", [NPM, "run", "test"], FRONTEND),
            ]
        elif (FRONTEND / "package.json").exists():
            print("\n! 前端没有安装依赖，跳过前端检查（cd frontend && npm ci）")

    failed = [title for title, command, cwd in steps if not run(title, command, cwd)]
    print()
    if failed:
        print("没通过的检查：")
        for title in failed:
            print(f"  ✗ {title}")
        print("\n按上面的提示修改。格式问题可以先运行 uv run scripts/check.py --fix")
        return 1
    print("全部通过，可以提交 ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
