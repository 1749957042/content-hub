# /// script
# requires-python = ">=3.11"
# ///
"""冻结区守护。只用 Python 标准库，任何电脑上都能直接跑：uv run scripts/guard.py 命令

命令：
  check                   主 Agent（冻结区）有没有被改动（和 guard/frozen.lock 比较）
  encoding                文本文件是不是 UTF-8、有没有乱码（AI 工具在 Windows 上偶尔会写坏中文）
  staged                  这次提交有没有碰冻结区（git 提交前钩子调用）
  diff BASE               和 BASE 分支比，改了哪些区（CI 调用；会在 PR 页面标出冻结区、评审区的改动）
  zone 文件路径...        查某个文件属于哪个区（AI 工具改文件前也会调用）
  lock                    重新计算冻结区指纹。只有架构组在确实要改主 Agent 时运行

算法必须和 backend/src/qima_hub/core/integrity.py 一致（有测试保证）。
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ZONES_FILE = REPO / "guard" / "zones.toml"
LOCK_FILE = REPO / "guard" / "frozen.lock"
SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", "var", "dist", ".mypy_cache", ".ruff_cache"}
ALLOW_ENV = "QIMA_ALLOW_FROZEN"  # 架构组改冻结区时临时设置：QIMA_ALLOW_FROZEN=1 git commit ...

LABEL = {"frozen": "冻结区", "review": "评审区", "free": "自由区"}


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    out = ""
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if pattern.startswith("**/", index):
            out += "(?:.*/)?"
            index += 3
            continue
        if pattern.startswith("**", index):
            out += ".*"
            index += 2
            continue
        if char == "*":
            out += "[^/]*"
        elif char == "?":
            out += "[^/]"
        else:
            out += re.escape(char)
        index += 1
    return re.compile(f"^{out}$")


def load_zones(zones_file: Path = ZONES_FILE) -> dict[str, list[str]]:
    data = tomllib.loads(zones_file.read_text(encoding="utf-8"))
    return {name: list(section.get("paths", [])) for name, section in data.items() if isinstance(section, dict)}


def file_digest(path: Path) -> str:
    content = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(content).hexdigest()


def walk_files(root: Path, skip: set[str]) -> Iterator[Path]:
    """遍历文件，遇到 skip 里的目录直接剪掉（不进 node_modules、.venv，快很多）。"""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name not in skip]
        for name in filenames:
            yield Path(dirpath) / name


def frozen_files(repo_dir: Path = REPO, zones_file: Path | None = None) -> list[str]:
    zones = load_zones(zones_file or repo_dir / "guard" / "zones.toml")
    include = [glob_to_regex(item) for item in zones.get("frozen", [])]
    exclude = [glob_to_regex(item) for item in zones.get("frozen_exclude", [])]
    found: list[str] = []
    for path in walk_files(repo_dir, SKIP_DIRS):
        relative = path.relative_to(repo_dir).as_posix()
        if any(rule.match(relative) for rule in include) and not any(rule.match(relative) for rule in exclude):
            found.append(relative)
    return sorted(found)


def compute_lock(repo_dir: Path = REPO) -> dict[str, str]:
    return {relative: file_digest(repo_dir / relative) for relative in frozen_files(repo_dir)}


def read_lock(lock_file: Path = LOCK_FILE) -> dict[str, str]:
    entries: dict[str, str] = {}
    if not lock_file.exists():
        return entries
    for line in lock_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            digest, _, relative = line.partition("  ")
            entries[relative] = digest
    return entries


def zone_of(relative: str, zones: dict[str, list[str]] | None = None) -> str:
    zones = zones or load_zones()
    relative = relative.replace("\\", "/").lstrip("./")
    frozen = [glob_to_regex(item) for item in zones.get("frozen", [])]
    excluded = [glob_to_regex(item) for item in zones.get("frozen_exclude", [])]
    if relative == "guard/frozen.lock" or (
        any(rule.match(relative) for rule in frozen) and not any(rule.match(relative) for rule in excluded)
    ):
        return "frozen"
    if any(glob_to_regex(item).match(relative) for item in zones.get("review", [])):
        return "review"
    return "free"


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, encoding="utf-8", check=False)
    if result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} 失败：{result.stderr.strip()}")
    return result.stdout


def to_relative(path_text: str) -> str:
    path = Path(path_text)
    if path.is_absolute():
        try:
            return path.resolve().relative_to(REPO).as_posix()
        except ValueError:
            return path.as_posix()
    return path.as_posix().lstrip("./")


# ---------------------------------------------------------------- 命令
def cmd_check() -> int:
    expected = read_lock()
    if not expected:
        print("还没有 guard/frozen.lock。架构组运行：uv run scripts/guard.py lock")
        return 1
    actual = compute_lock()
    problems = []
    for relative in sorted(set(expected) | set(actual)):
        if relative not in actual:
            problems.append(f"  少了文件：{relative}")
        elif relative not in expected:
            problems.append(f"  多了文件：{relative}")
        elif expected[relative] != actual[relative]:
            problems.append(f"  被修改：{relative}")
    if not problems:
        print(f"冻结区完好（{len(actual)} 个文件）")
        return 0
    print("主 Agent（冻结区）和登记的指纹不一致：")
    print("\n".join(problems))
    print("\n不是你有意改的：git checkout -- <文件> 恢复。")
    print("架构组确实要改：改完运行 uv run scripts/guard.py lock，并在 PR 里写清原因。")
    return 1


def cmd_staged() -> int:
    if os.environ.get(ALLOW_ENV) == "1":
        print(f"已设置 {ALLOW_ENV}=1，跳过冻结区检查（只有架构组可以这样做）")
        return 0
    zones = load_zones()
    staged = [line for line in git("diff", "--cached", "--name-only", "--no-renames").splitlines() if line]
    frozen = [path for path in staged if zone_of(path, zones) == "frozen"]
    if not frozen:
        return 0
    print("这次提交改动了主 Agent / 规则文件（冻结区），不允许提交：")
    for path in frozen:
        print(f"  {path}")
    print("\n处理办法：")
    print("  1. 撤回这些改动：git restore --staged <文件> 然后 git restore <文件>")
    print("  2. 如果确实需要改主 Agent：在 docs/change-requests/ 写一份变更申请，交给架构组")
    return 1


def cmd_diff(base: str) -> int:
    zones = load_zones()
    changed = [line for line in git("diff", "--name-only", "--no-renames", f"{base}...HEAD").splitlines() if line]
    grouped: dict[str, list[str]] = {"frozen": [], "review": [], "free": []}
    for path in changed:
        grouped[zone_of(path, zones)].append(path)
    in_ci = os.environ.get("GITHUB_ACTIONS") == "true"
    for zone in ("frozen", "review", "free"):
        if grouped[zone]:
            print(f"{LABEL[zone]}（{len(grouped[zone])} 个文件）：")
            for path in grouped[zone]:
                print(f"  {path}")
                if in_ci and zone != "free":
                    level = "error" if zone == "frozen" else "warning"
                    print(f"::{level} file={path}::{LABEL[zone]}文件，需要架构组审批")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("## 改动分区\n\n| 分区 | 文件数 |\n| --- | --- |\n")
            for zone in ("frozen", "review", "free"):
                handle.write(f"| {LABEL[zone]} | {len(grouped[zone])} |\n")
            if grouped["frozen"]:
                handle.write("\n**改动了冻结区（主 Agent），必须由架构组审批。**\n")
    return 0


def cmd_zone(paths: list[str]) -> int:
    zones = load_zones()
    worst = "free"
    for path_text in paths:
        relative = to_relative(path_text)
        zone = zone_of(relative, zones)
        print(f"{LABEL[zone]}  {relative}")
        if zone == "frozen" or (zone == "review" and worst == "free"):
            worst = zone
    return {"free": 0, "review": 0, "frozen": 2}[worst]


def cmd_lock() -> int:
    entries = compute_lock()
    lines = [
        "# 主 Agent（冻结区）的文件指纹。不要手改：架构组运行 uv run scripts/guard.py lock 生成。",
        "# 规则见 guard/zones.toml。",
    ]
    lines += [f"{digest}  {relative}" for relative, digest in entries.items()]
    LOCK_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"已更新 guard/frozen.lock（{len(entries)} 个文件）。请把它和你的改动一起提交，并在 PR 里说明原因。")
    return 0


def cmd_encoding() -> int:
    """所有文本文件必须是 UTF-8（不带 BOM），且没有乱码替换字符 U+FFFD（AI 工具在 Windows 上偶尔会把中文写坏）。"""
    suffixes = {
        ".py", ".md", ".yaml", ".yml", ".toml", ".json", ".ts", ".vue", ".js", ".css", ".html",
        ".tmpl", ".ini", ".mako", ".txt", ".sh", ".ps1", ".bat", ".cfg", ".example", ".sql",
    }
    skip = SKIP_DIRS | {"base", "coverage"}
    problems = []
    for path in walk_files(REPO, skip):
        if path.suffix not in suffixes and path.name not in ("pre-commit", "commit-msg", "CODEOWNERS"):
            continue
        raw = path.read_bytes()
        relative = path.relative_to(REPO).as_posix()
        if path.suffix == ".ps1":
            # Windows 自带的 PowerShell 5.1 读不带 BOM 的 UTF-8 会按 GBK 解析，中文脚本必须带 BOM
            if raw.startswith(b"\xef\xbb\xbf"):
                raw = raw[3:]
            elif not raw.isascii():
                problems.append(f"  {relative}：PowerShell 脚本有中文，必须存成「UTF-8 带 BOM」，否则 Windows 上会乱码")
                continue
        elif raw.startswith(b"\xef\xbb\xbf"):
            problems.append(f"  {relative}：开头有 BOM，请另存为「UTF-8（无 BOM）」")
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            problems.append(f"  {relative}：不是 UTF-8 编码（可能被存成了 GBK），请另存为 UTF-8")
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if "\ufffd" in line:
                problems.append(f"  {relative}:{number}：有乱码（显示成 \ufffd 的字符），请对照上下文改回正确的中文")
    if problems:
        print("文件编码有问题：")
        print("\n".join(problems))
        return 1
    print("文件编码正常")
    return 0


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    command, rest = argv[0], argv[1:]
    if command == "check":
        return cmd_check()
    if command == "encoding":
        return cmd_encoding()
    if command == "staged":
        return cmd_staged()
    if command == "diff":
        return cmd_diff(rest[0] if rest else "origin/main")
    if command == "zone":
        return cmd_zone(rest)
    if command == "lock":
        return cmd_lock()
    print(f"不认识的命令：{command}\n{__doc__}")
    return 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
