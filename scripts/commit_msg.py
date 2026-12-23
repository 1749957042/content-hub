# /// script
# requires-python = ">=3.11"
# ///
"""检查提交说明格式（git commit-msg 钩子调用）。规则见 docs/standards/git-workflow.md"""

from __future__ import annotations

import re
import sys
from pathlib import Path

TYPES = ("feat", "fix", "docs", "test", "refactor", "chore", "flow", "revert")
PATTERN = re.compile(rf"^({'|'.join(TYPES)})(\([a-z0-9_\-/]+\))?: .{{2,}}")


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    text = Path(argv[0]).read_text(encoding="utf-8")
    first = next((line for line in text.splitlines() if line.strip() and not line.startswith("#")), "")
    if first.startswith(("Merge ", "Revert ")) or PATTERN.match(first):
        return 0
    print("提交说明格式不对。正确写法：类型(范围): 一句话说明")
    print("  例：feat(tiktok_publisher): 上传前核对封面")
    print("  例：fix(daily_data): 云手机账号采集失败当天补采")
    print(f"  类型只能是：{' / '.join(TYPES)}")
    print(f"  你写的是：{first or '（空）'}")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
