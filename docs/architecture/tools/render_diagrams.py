"""生成架构图。在仓库根目录运行（需要后端环境；渲染图片还需要 Node.js 和本机的 Edge 或 Chrome）：

  uv run --project backend python docs/architecture/tools/render_diagrams.py            更新 Mermaid 源文件，并渲染成 PNG、SVG
  uv run --project backend python docs/architecture/tools/render_diagrams.py --source   只更新 Mermaid 源文件

- ER 图从表定义生成（backend/src/qima_hub/domain/models.py、core/models.py）。
  业务表的字段说明来自 doc=；主 Agent 的表在冻结区，不加 doc=，图里只显示 CORE_TITLES 里的中文表名
- 流程图从流程定义生成（backend/workflows/flows/*.yaml）
- 其余图是手写的：docs/architecture/diagrams/src/*.mmd
改了表结构或流程 YAML 之后运行一次，把生成的文件一起提交。
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]  # docs/architecture/tools/ 往上三级是仓库根目录
OUT = REPO / "docs" / "architecture" / "diagrams"
SRC = OUT / "src"
MERMAID_CLI = "@mermaid-js/mermaid-cli@12.2.0"
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
]
GENERATED_NOTE = "%% 自动生成，不要手改：改了代码后运行 uv run --project backend python docs/architecture/tools/render_diagrams.py"

# (文件名, 标题, 一句话说明)。网页 index.html 按这个顺序排列。
DIAGRAMS = [
    ("01-system", "系统架构图", "部署视角：服务器、办公室 Windows、飞书、平台之间怎么连。"),
    ("02-layers", "代码分层和三个区", "代码视角：主 Agent、子 Agent、业务代码各在哪，谁能改、谁依赖谁。"),
    ("03-flows", "业务流程全景", "10 个流程怎么从热点一路串到数据和复盘。"),
    ("04-run-states", "状态流转：流程实例", "一条业务走一遍流程，会经历哪些状态。"),
    ("05-job-states", "状态流转：任务", "每一次子 Agent 调用的状态，以及出错时主 Agent 怎么处理。"),
    ("06-flow-video-pipeline", "成片发布流程 video_pipeline", "从流程 YAML 自动生成。"),
    ("07-flow-daily-data", "每日数据流程 daily_data", "从流程 YAML 自动生成。"),
    ("08-video-status", "成片状态（飞书成片发布表）", "运营同学在飞书里看到的成片状态怎么变。"),
    ("09-publish-sequence", "发布时序图", "一条成片从脚本入库到发出去，各方怎么配合。"),
    ("10-er-business", "数据库 ER 图：业务表", "从 domain/models.py 自动生成。虚线是按编号关联，数据库里没有外键约束。"),
    ("11-er-core", "数据库 ER 图：主 Agent 的表", "从 core/models.py 自动生成。实线是外键，虚线是按 ID 关联。主 Agent 的表在冻结区，没有字段说明。"),
]
GENERATED_FLOWS = {"06-flow-video-pipeline": "video_pipeline", "07-flow-daily-data": "daily_data"}

# 按编号关联、数据库里没有外键约束的关系：(一方, 关系, 多方, 说明)
LOGICAL_LINKS = [
    ("anchors", "||..o{", "accounts", "anchor_code"),
    ("publish_rules", "||..o{", "accounts", "publish_group"),
    ("anchors", "||..o{", "scripts", "anchor_code"),
    ("scripts", "||..o{", "videos", "script_code"),
    ("accounts", "||..o{", "videos", "account_code"),
    ("videos", "|o..o{", "posts", "video_code"),
    ("accounts", "||..o{", "posts", "account_code"),
    ("posts", "||..o{", "post_metrics_daily", "platform + post_id"),
    ("accounts", "||..o{", "account_metrics_daily", "account_code"),
    ("core_flow_runs", "||..o{", "core_run_events", "run_id"),
    ("core_jobs", "|o..o{", "core_run_events", "job_id"),
    ("core_jobs", "||..o{", "core_resource_locks", "job_id"),
    ("core_workers", "|o..o{", "core_jobs", "lease_owner"),
    ("core_agent_states", "|o..o{", "core_jobs", "agent"),
]

# 主 Agent 的表在冻结区，类说明不按「中文名：说明」写，也没有字段 doc=。中文表名在这里登记。
CORE_TITLES = {
    "core_flow_runs": "流程实例",
    "core_jobs": "任务",
    "core_resource_locks": "资源锁",
    "core_workers": "执行器",
    "core_run_events": "流水账",
    "core_alerts": "告警",
    "core_agent_states": "子 Agent 状态",
}

MERMAID_CONFIG: dict[str, Any] = {
    "theme": "neutral",
    "themeVariables": {
        "fontFamily": '"Microsoft YaHei", "PingFang SC", "Noto Sans SC", sans-serif',
        "fontSize": "15px",
    },
    # wrappingWidth 调大：默认 200 像素，中文节点会在词语中间折行（如「巡/检」）。换行一律在源文件里用 <br/> 控制。
    "flowchart": {"curve": "basis", "nodeSpacing": 40, "rankSpacing": 55, "wrappingWidth": 400},
    # wrap 关掉：mermaid 的自动换行按字符数估算宽度，中文经常在词语中间断开（如「流-程」）。
    # 时序图的长文字改成手动加 <br/>，断点由我们自己控制。
    "sequence": {"mirrorActors": False, "wrap": False},
}


# ==================================================================== 从代码生成 Mermaid 源文件
def type_name(column: Any) -> str:
    from sqlalchemy import JSON, Boolean, Date, Float, Integer, String, Text

    from qima_hub.core.db import UTCDateTime

    kind = column.type
    if isinstance(kind, UTCDateTime):
        return "timestamp"
    if isinstance(kind, Boolean):
        return "bool"
    if isinstance(kind, Date):
        return "date"
    if isinstance(kind, Float):
        return "float"
    if isinstance(kind, Integer):
        return "int"
    if isinstance(kind, Text):
        return "text"
    if isinstance(kind, String):
        return f"varchar({kind.length})" if kind.length else "varchar"
    if isinstance(kind, JSON):
        return "json"
    return "other"


def er_source(core: bool) -> str:
    import qima_hub.core.models
    import qima_hub.domain.models  # noqa: F401 - 注册表
    from sqlalchemy import UniqueConstraint

    from qima_hub.core.db import Base

    titles: dict[str, str] = {}
    for mapper in Base.registry.mappers:
        doc = (mapper.class_.__doc__ or "").strip()
        if "：" in doc:
            titles[mapper.local_table.name] = doc.split("：", 1)[0]
    titles.update(CORE_TITLES)
    tables = [table for name, table in sorted(Base.metadata.tables.items()) if name.startswith("core_") == core]
    names = {table.name for table in tables}
    lines = [GENERATED_NOTE, "erDiagram"]
    for table in tables:
        unique = {
            column.name
            for constraint in table.constraints
            if isinstance(constraint, UniqueConstraint)
            for column in constraint.columns
        }
        title = titles.get(table.name)
        lines.append(f'  {table.name}["{title} {table.name}"] {{' if title else f"  {table.name} {{")
        for column in table.columns:
            marks = [
                mark
                for mark, on in (
                    ("PK", column.primary_key),
                    ("FK", bool(column.foreign_keys)),
                    ("UK", column.name in unique),
                )
                if on
            ]
            keys = f" {', '.join(marks)}" if marks else ""
            comment = (column.doc or "").replace('"', "'")
            note = f' "{comment}"' if comment else ""
            lines.append(f"    {type_name(column)} {column.name}{keys}{note}")
        lines.append("  }")
    for table in tables:
        for foreign_key in table.foreign_keys:
            parent = foreign_key.column.table.name
            if parent in names:
                lines.append(f'  {parent} ||--o{{ {table.name} : "{foreign_key.parent.name}"')
    for one, relation, many, label in LOGICAL_LINKS:
        if one in names and many in names:
            lines.append(f'  {one} {relation} {many} : "{label}"')
    return "\n".join(lines) + "\n"


def _drop_unused_terminal_nodes(text: str) -> str:
    """最小后处理：FlowDef.mermaid() 固定声明 END_/FAIL_ 两个节点，但有的流程没有一步
    路由到「失败」（如 daily_data），画出来就是一个没有箭头连着的孤立圆圈。这里只删掉
    没有被任何箭头引用的声明行，不改 flows.py（冻结区）也不改节点本身的箭头逻辑。
    """
    declarations = {"END_((结束))": "END_", "FAIL_((失败))": "FAIL_"}
    lines = text.splitlines()
    kept = []
    for line in lines:
        stripped = line.strip()
        node = declarations.get(stripped)
        if node:
            rest = "\n".join(other for other in lines if other is not line)
            if not re.search(rf"\b{node}\b", rest):
                continue
        kept.append(line)
    return "\n".join(kept)


def flow_source(flow_id: str) -> str:
    from qima_hub.core.flows import FlowCatalog
    from qima_hub.core.registry import Registry

    catalog = FlowCatalog.load(REPO / "backend" / "workflows" / "flows", Registry.discover(), "prod")
    mermaid = _drop_unused_terminal_nodes(catalog.get(flow_id).mermaid())
    return f"{GENERATED_NOTE}\n{mermaid}\n"


def write_sources() -> None:
    try:
        import qima_hub  # noqa: F401
    except ImportError:
        print("找不到后端代码。请在仓库根目录这样运行：uv run --project backend python docs/architecture/tools/render_diagrams.py")
        sys.exit(1)
    SRC.mkdir(parents=True, exist_ok=True)
    generated = {"10-er-business": er_source(core=False), "11-er-core": er_source(core=True)}
    for stem, flow_id in GENERATED_FLOWS.items():
        generated[stem] = flow_source(flow_id)
    for stem, text in generated.items():
        (SRC / f"{stem}.mmd").write_text(text, encoding="utf-8", newline="\n")
        print(f"已生成 src/{stem}.mmd")


# ==================================================================== 渲染成图片
def find_browser() -> str | None:
    configured = os.environ.get("PUPPETEER_EXECUTABLE_PATH")
    if configured and Path(configured).exists():
        return configured
    return next((path for path in BROWSERS if Path(path).exists()), None)


def render() -> int:
    npx = shutil.which("npx.cmd" if os.name == "nt" else "npx")
    browser = find_browser()
    if not npx or not browser:
        print("渲染图片需要 Node.js（npx）和本机的 Edge 或 Chrome。", "没找到 npx。" if not npx else "", "没找到浏览器。" if not browser else "")
        return 1
    env = {**os.environ, "PUPPETEER_SKIP_DOWNLOAD": "true"}
    failed: list[str] = []
    with tempfile.TemporaryDirectory() as temp:
        puppeteer = Path(temp) / "puppeteer.json"
        puppeteer.write_text(json.dumps({"executablePath": browser, "args": ["--no-sandbox"]}), encoding="utf-8")
        config = Path(temp) / "mermaid.json"
        config.write_text(json.dumps(MERMAID_CONFIG, ensure_ascii=False), encoding="utf-8")
        for stem, _title, _caption in DIAGRAMS:
            source = SRC / f"{stem}.mmd"
            if not source.exists():
                print(f"跳过：没有 src/{stem}.mmd")
                continue
            for suffix, extra in ((".svg", []), (".png", ["-s", "2"])):
                target = OUT / f"{stem}{suffix}"
                command = [
                    npx, "-y", MERMAID_CLI, "-q",
                    "-i", str(source), "-o", str(target),
                    "-c", str(config), "-p", str(puppeteer), "-b", "white", *extra,
                ]
                result = subprocess.run(
                    command, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
                )
                if result.returncode != 0:
                    failed.append(stem)
                    print(f"✗ {stem}{suffix} 渲染失败：\n{(result.stderr or result.stdout)[-2000:]}")
                    break
            else:
                print(f"✓ {stem}")
    write_index()
    if failed:
        print("渲染失败：" + "、".join(failed))
        return 1
    print(f"全部完成。浏览器打开 {OUT / 'index.html'} 查看。")
    return 0


def write_index() -> None:
    items = [(stem, title, caption) for stem, title, caption in DIAGRAMS if (OUT / f"{stem}.png").exists()]
    nav = "\n".join(f'    <a href="#{stem}">{html.escape(title)}</a>' for stem, title, _ in items)
    sections = "\n".join(
        f'  <section id="{stem}">\n'
        f"    <h2>{html.escape(title)}</h2>\n"
        f'    <p>{html.escape(caption)} <a href="{stem}.svg" target="_blank">放大看（SVG）</a></p>\n'
        f'    <img src="{stem}.png" alt="{html.escape(title)}">\n'
        f"  </section>"
        for stem, title, caption in items
    )
    page = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>QIMA 内容工厂 · 架构图</title>
<style>
  body {{ margin: 0; font-family: "Microsoft YaHei", "PingFang SC", sans-serif; color: #1f2329; background: #f5f6f7; }}
  header {{ position: sticky; top: 0; z-index: 1; background: #fff; border-bottom: 1px solid #e5e6eb; padding: 14px 28px; }}
  h1 {{ margin: 0 0 8px; font-size: 20px; }}
  nav a {{ display: inline-block; margin: 2px 16px 2px 0; color: #3370ff; text-decoration: none; font-size: 14px; }}
  main {{ max-width: 1280px; margin: 0 auto; padding: 8px 28px 48px; }}
  section {{ scroll-margin-top: 120px; background: #fff; border: 1px solid #e5e6eb; border-radius: 10px; margin: 20px 0; padding: 18px 22px; }}
  h2 {{ margin: 0 0 6px; font-size: 17px; }}
  p {{ margin: 0 0 14px; color: #646a73; font-size: 14px; }}
  img {{ display: block; max-width: 100%; margin: 0 auto; }}
</style>
</head>
<body>
<header>
  <h1>QIMA 内容工厂 · 架构图</h1>
  <nav>
{nav}
  </nav>
</header>
<main>
  <p>文字说明见 docs/architecture/diagrams.md。本页由 docs/architecture/tools/render_diagrams.py 生成，不要手改。</p>
{sections}
</main>
</body>
</html>
"""
    (OUT / "index.html").write_text(page, encoding="utf-8", newline="\n")
    print("已生成 index.html")


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    write_sources()
    if "--source" in argv:
        return 0
    return render()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
