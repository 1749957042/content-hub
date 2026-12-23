"""主 Agent 完整性校验：冻结区的文件和 guard/frozen.lock 里记的指纹对不上，就说明有人改过主 Agent。

规则在 guard/zones.toml。算法必须和 scripts/guard.py 一致（tests/architecture 里有测试保证）。
"""

from __future__ import annotations

import hashlib
import os
import re
import tomllib
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[4]
ZONES_FILE = REPO_DIR / "guard" / "zones.toml"
LOCK_FILE = REPO_DIR / "guard" / "frozen.lock"


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    """** 跨目录，* 和 ? 不跨目录。"""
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
    return {
        name: list(section.get("paths", [])) for name, section in data.items() if isinstance(section, dict)
    }


def file_digest(path: Path) -> str:
    """统一换行符后再算，Windows（CRLF）和 Mac/Linux（LF）结果一样。"""
    content = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(content).hexdigest()


def frozen_files(repo_dir: Path = REPO_DIR, zones_file: Path = ZONES_FILE) -> list[str]:
    zones = load_zones(zones_file)
    include = [glob_to_regex(item) for item in zones.get("frozen", [])]
    exclude = [glob_to_regex(item) for item in zones.get("frozen_exclude", [])]
    skip_dirs = {".git", "node_modules", ".venv", "__pycache__", "var", "dist", ".mypy_cache", ".ruff_cache"}
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(repo_dir):
        dirnames[:] = [name for name in dirnames if name not in skip_dirs]  # 不进 node_modules、.venv
        for filename in filenames:
            relative = (Path(dirpath) / filename).relative_to(repo_dir).as_posix()
            if any(rule.match(relative) for rule in include) and not any(
                rule.match(relative) for rule in exclude
            ):
                found.append(relative)
    return sorted(found)


def compute_lock(repo_dir: Path = REPO_DIR, zones_file: Path = ZONES_FILE) -> dict[str, str]:
    return {relative: file_digest(repo_dir / relative) for relative in frozen_files(repo_dir, zones_file)}


def read_lock(lock_file: Path = LOCK_FILE) -> dict[str, str]:
    entries: dict[str, str] = {}
    if not lock_file.exists():
        return entries
    for line in lock_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        digest, _, relative = line.partition("  ")
        entries[relative] = digest
    return entries


def check_frozen_zone(repo_dir: Path = REPO_DIR) -> list[str]:
    """返回问题列表（空 = 主 Agent 没被改过）。仓库不完整（比如只拷了 backend）时返回空，不误报。"""
    zones_file = repo_dir / "guard" / "zones.toml"
    lock_file = repo_dir / "guard" / "frozen.lock"
    if not zones_file.exists() or not lock_file.exists():
        return []
    expected = read_lock(lock_file)
    actual = compute_lock(repo_dir, zones_file)
    problems = []
    for relative in sorted(set(expected) | set(actual)):
        if relative not in actual:
            problems.append(f"少了文件：{relative}")
        elif relative not in expected:
            problems.append(f"多了文件：{relative}")
        elif expected[relative] != actual[relative]:
            problems.append(f"被修改：{relative}")
    return problems
