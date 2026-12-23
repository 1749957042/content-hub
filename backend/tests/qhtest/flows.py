"""测试流程（写进临时文件夹给主 Agent 加载）。"""

from __future__ import annotations

from pathlib import Path

FLOWS = {
    "simple": """
id: simple
title: 简单流程
start: echo
steps:
  echo:
    agent: t_echo
    next: {ok: end, skip: end}
""",
    "child": """
id: child
title: 子流程
start: echo
steps:
  echo:
    agent: t_echo
    next: {ok: end, skip: end}
""",
    "retry": """
id: retry
title: 重试流程
start: flaky
steps:
  flaky:
    agent: t_flaky
    retry: {max_attempts: 3, backoff_seconds: [10, 20]}
    next: end
""",
    "publish": """
id: publish
title: 发布流程
start: upload
stuck_after_minutes: 120
steps:
  upload:
    title: 上传
    agent: t_publish
    input_from: $input
    exclusive: ["account:{account}"]
    on_uncertain: verify
    max_visits: 2
    next: verify
  verify:
    title: 后台核实
    agent: t_verify
    input_from: $input
    exclusive: ["account:{account}"]
    next: {found: end, not_found: upload}
""",
    "approval": """
id: approval
title: 审批流程
start: approve
steps:
  approve:
    type: wait
    title: 等人确认
    timeout_minutes: 60
    next: {approved: echo, rejected: end, timeout: fail}
  echo:
    agent: t_echo
    next: {ok: end, skip: end}
""",
    "batch": """
id: batch
title: 批量流程
start: items
steps:
  items:
    type: map
    agent: t_item
    map_over: items
    item_key: id
    next: {ok: end, partial: end, failed: fail}
""",
    "waitfile": """
id: waitfile
title: 等成片流程
start: wait_file
steps:
  wait_file:
    agent: t_wait_file
    max_wait_minutes: 30
    next: end
""",
    "disabled": """
id: disabled
title: 没启用的流程
enabled: false
start: todo
steps:
  todo:
    agent: not_written_yet
    next: end
""",
    "approver": """
id: approver
title: 发信号流程
start: send
steps:
  send:
    agent: t_approver
    next: end
""",
}

SCHEDULES = """
schedules:
  - id: nightly
    flow: simple
    at: ["01:00"]
    input: {value: nightly}
  - id: frequent
    flow: simple
    every_minutes: 10
    between: ["08:00", "18:00"]
  - id: not_enabled_yet
    flow: disabled
    at: ["02:00"]
"""


def write_workflows(root: Path) -> Path:
    flows_dir = root / "flows"
    flows_dir.mkdir(parents=True, exist_ok=True)
    for name, text in FLOWS.items():
        (flows_dir / f"{name}.yaml").write_text(text.strip() + "\n", encoding="utf-8")
    (root / "schedules.yaml").write_text(SCHEDULES.strip() + "\n", encoding="utf-8")
    return root
