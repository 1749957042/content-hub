# /// script
# requires-python = ">=3.11"
# ///
"""AI 工具（Claude Code、Codex）的守护钩子：AI 改文件、执行命令之前先过这里，越界就拦下。

拦什么：
1. 改冻结区（主 Agent、规则、守护脚本）
2. 改 base/（移交资料，只读参考）
3. 读或改 .env（密钥）
4. 绕过检查的命令：--no-verify、强制推送、guard.py lock、QIMA_ALLOW_FROZEN、改 git 钩子设置
评审区不拦，只提醒。

输入：工具从 stdin 传来的 JSON（tool_name、tool_input、cwd）。拦下 = 退出码 2 + 原因写到 stderr。
注意：钩子本身出错时两个工具都会放行，所以它只是第一道防线；真正的关卡是 git 钩子和 CI。
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from guard import REPO, load_zones, zone_of  # noqa: E402

PATCH_FILE = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\s*$|^\*\*\* Move to: (.+?)\s*$", re.MULTILINE)
SHELL_TOOLS = {"Bash", "shell", "shell_command", "PowerShell", "exec_command", "local_shell"}
READ_TOOLS = {"Read", "NotebookRead"}
DANGEROUS_COMMANDS = [
    (re.compile(r"git\s+commit\b[^\n]*(--no-verify|\s-[a-zA-Z]*n\b)"), "不能用 --no-verify 跳过提交检查"),
    (re.compile(r"git\s+push\b[^\n]*(--force|\s-f\b)"), "不能强制推送"),
    (re.compile(r"guard\.py\W+lock"), "只有架构组能更新冻结区指纹"),
    (re.compile(r"QIMA_ALLOW_FROZEN"), "只有架构组能跳过冻结区检查"),
    (re.compile(r"core\.hooksPath"), "不能修改 git 钩子设置"),
    (re.compile(r"git\s+(reset\s+--hard|clean\s+-[a-zA-Z]*f)"), "这个命令会丢掉未提交的改动，请让人来执行"),
    (
        re.compile(r"(cat|type|more|less|head|tail|Get-Content|gc|Select-String)\b[^\n|;&]*\.env(?!\.example)\b"),
        "不能读取 .env（里面是密钥）",
    ),
]


def strings_in(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings_in(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings_in(item)


def paths_in(tool_input: dict[str, Any]) -> list[str]:
    paths = [tool_input[key] for key in ("file_path", "path", "notebook_path") if isinstance(tool_input.get(key), str)]
    for edit in tool_input.get("edits") or []:
        if isinstance(edit, dict) and isinstance(edit.get("file_path"), str):
            paths.append(edit["file_path"])
    # Codex 的 apply_patch：文件名写在补丁文本里
    for text in strings_in(tool_input):
        for match in PATCH_FILE.finditer(text):
            paths.append(match.group(1) or match.group(2))
    return paths


def relative_to_repo(path_text: str, cwd: str) -> str | None:
    path = Path(path_text)
    if not path.is_absolute():
        path = Path(cwd) / path
    try:
        return path.resolve().relative_to(REPO.resolve()).as_posix()
    except ValueError:
        return None


def deny(reason: str) -> int:
    print(reason, file=sys.stderr)
    return 2


def check(data: dict[str, Any]) -> int:
    tool = str(data.get("tool_name") or "")
    tool_input = data.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {"value": tool_input}
    cwd = str(data.get("cwd") or os.getcwd())

    if tool in SHELL_TOOLS:
        command = tool_input.get("command")
        text = " ".join(command) if isinstance(command, list) else str(command or "")
        for pattern, reason in DANGEROUS_COMMANDS:
            if pattern.search(text):
                return deny(f"【已拦截】{reason}。如果确实需要，请停下来告诉负责人，由人手动执行。")
        return 0

    zones = load_zones()
    for raw in paths_in(tool_input):
        relative = relative_to_repo(raw, cwd)
        if relative is None:
            continue
        name = relative.rsplit("/", 1)[-1]
        if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            return deny("【已拦截】.env 里是密钥，AI 工具不能读也不能改。需要新的配置项，请改 backend/.env.example 并告诉负责人。")
        if tool in READ_TOOLS:
            continue
        if relative.startswith("base/"):
            return deny("【已拦截】base/ 是移交资料，只读参考，不能修改。要用里面的旧代码，复制到你的子 Agent 文件夹里再改。")
        zone = zone_of(relative, zones)
        if zone == "frozen":
            return deny(
                f"【已拦截】{relative} 属于冻结区（主 Agent / 规则），AI 工具不能修改。\n"
                "如果需求确实要改这里：停下来，不要尝试其他方式绕过；用 change-request 技能写一份变更申请交给架构组。"
            )
        if zone == "review":
            print(f"提醒：{relative} 属于评审区，可以改，但 PR 需要架构组批准，请在 PR 里写清原因。", file=sys.stderr)
    return 0


def main() -> int:
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    except ValueError:
        return 0
    return check(data if isinstance(data, dict) else {})


if __name__ == "__main__":
    sys.exit(main())
