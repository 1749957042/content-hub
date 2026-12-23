# /// script
# requires-python = ">=3.11"
# ///
"""技能只维护一份：.agents/skills/（Codex 读这里），同步到 .claude/skills/（Claude Code 读这里）。

  uv run scripts/sync_ai_config.py          同步
  uv run scripts/sync_ai_config.py --check  只检查两边是否一致（check.py 和 CI 用）
"""

from __future__ import annotations

import filecmp
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / ".agents" / "skills"
TARGET = REPO / ".claude" / "skills"


def files_under(root: Path) -> set[str]:
    return {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()} if root.exists() else set()


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    source_files = files_under(SOURCE)
    target_files = files_under(TARGET)
    different = sorted(
        name
        for name in source_files | target_files
        if name not in source_files
        or name not in target_files
        or not filecmp.cmp(SOURCE / name, TARGET / name, shallow=False)
    )
    if "--check" in argv:
        if different:
            print("技能两边不一致（改了 .agents/skills/ 后要运行 uv run scripts/sync_ai_config.py）：")
            print("\n".join(f"  {name}" for name in different))
            return 1
        print(f"技能两边一致（{len(source_files)} 个文件）")
        return 0
    if TARGET.exists():
        shutil.rmtree(TARGET)
    shutil.copytree(SOURCE, TARGET)
    print(f"已同步 {len(source_files)} 个文件：.agents/skills/ → .claude/skills/")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
