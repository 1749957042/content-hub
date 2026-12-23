"""新建子 Agent：把 agents/_template 复制成一个新文件夹并填好名字。命令：uv run qima-hub agent new"""

from __future__ import annotations

from pathlib import Path

from qima_hub.sdk.agent import NAME_PATTERN

AGENTS_DIR = Path(__file__).resolve().parents[1] / "agents"
TEMPLATE_DIR = AGENTS_DIR / "_template"


class ScaffoldError(Exception):
    pass


def class_name(name: str) -> str:
    return "".join(part.capitalize() for part in name.split("_") if part)


def render(text: str, *, name: str, title: str, owner: str, runs_on: str, side_effects: str) -> str:
    replacements = {
        "__AGENT_NAME_UPPER__": name.upper(),
        "__AGENT_NAME__": name,
        "__AGENT_TITLE__": title,
        "__AGENT_OWNER__": owner,
        "__AGENT_CLASS__": class_name(name),
        "__RUNS_ON__": runs_on,
        "__SIDE_EFFECTS__": side_effects,
    }
    for placeholder, value in replacements.items():
        text = text.replace(placeholder, value)
    return text


def create_agent(
    name: str,
    *,
    title: str,
    owner: str,
    runs_on: str = "server",
    side_effects: str = "none",
    agents_dir: Path = AGENTS_DIR,
    template_dir: Path = TEMPLATE_DIR,
) -> Path:
    if not NAME_PATTERN.match(name) or name.startswith(("demo_", "_")):
        raise ScaffoldError(
            "名字只能用 3~48 位小写英文、数字、下划线，以字母开头，不能以 demo_ 开头。如 tiktok_publisher"
        )
    if runs_on not in ("server", "windows"):
        raise ScaffoldError("runs_on 只能是 server 或 windows")
    if side_effects not in ("none", "internal", "external"):
        raise ScaffoldError("side_effects 只能是 none、internal、external")
    if not title.strip() or not owner.strip():
        raise ScaffoldError("中文名（--title）和负责人（--owner）都要填")
    target = agents_dir / name
    if target.exists():
        raise ScaffoldError(f"子 Agent「{name}」已经存在：{target}")
    for source in sorted(template_dir.rglob("*.tmpl")):
        relative = source.relative_to(template_dir).with_suffix("")
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        content = render(
            source.read_text(encoding="utf-8"),
            name=name,
            title=title.strip(),
            owner=owner.strip(),
            runs_on=runs_on,
            side_effects=side_effects,
        )
        destination.write_text(content, encoding="utf-8", newline="\n")
    return target
