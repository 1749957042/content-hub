# /// script
# requires-python = ">=3.11"
# ///
"""新电脑第一次拉下代码后运行一次：uv run scripts/setup.py

做的事：
1. 启用仓库自带的 git 钩子（提交前自动检查，防止误改主 Agent）
2. 统一换行符设置（Windows 和 Mac 一起开发不出乱子）
3. 安装后端依赖；有 Node 就安装前端依赖
4. 没有 backend/.env 就从 .env.example 复制一份
5. 建好本机数据库
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NPM = "npm.cmd" if os.name == "nt" else "npm"


def step(title: str, command: list[str], cwd: Path = REPO) -> None:
    print(f"\n▶ {title}", flush=True)
    result = subprocess.run(command, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1"}, check=False)
    if result.returncode != 0:
        print(f"✗ 失败：{title}。把上面的报错截图发给架构组。")
        sys.exit(1)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    step("启用 git 钩子", ["git", "config", "core.hooksPath", ".githooks"])
    if os.name != "nt":
        for hook in (REPO / ".githooks").iterdir():
            hook.chmod(0o755)
        for script in (REPO / "deploy" / "server").glob("*.sh"):
            script.chmod(0o755)
    step("换行符：提交时统一成 LF", ["git", "config", "core.autocrlf", "false"])
    step("中文文件名正常显示", ["git", "config", "core.quotepath", "false"])
    step("安装后端依赖", ["uv", "sync"], REPO / "backend")

    env_file = REPO / "backend" / ".env"
    if not env_file.exists():
        shutil.copyfile(REPO / "backend" / ".env.example", env_file)
        print("\n✓ 已创建 backend/.env（本机开发不用填任何东西）")

    step("建本机数据库", ["uv", "run", "qima-hub", "db", "upgrade"], REPO / "backend")

    if shutil.which(NPM):
        step("安装前端依赖", [NPM, "ci"], REPO / "frontend")
    else:
        print("\n! 没找到 Node.js，跳过前端。需要改页面的同学请安装 Node 22 以上版本后重新运行。")

    print("\n全部完成 ✓")
    print("启动后端：cd backend && uv run qima-hub dev")
    print("启动前端：cd frontend && npm run dev，然后打开 http://localhost:5173")
    return 0


if __name__ == "__main__":
    sys.exit(main())
