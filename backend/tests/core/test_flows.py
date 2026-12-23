"""流程 YAML 的校验：写错了要在加载时就用中文指出来，而不是跑到一半才出事。"""

from __future__ import annotations

from pathlib import Path

from qhtest.agents import TEST_AGENTS
from qima_hub.core.flows import FlowCatalog
from qima_hub.core.registry import Registry


def load(tmp_path: Path, text: str, name: str = "f") -> FlowCatalog:
    folder = tmp_path / "flows"
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.yaml").write_text(text, encoding="utf-8")
    return FlowCatalog.load(folder, Registry(TEST_AGENTS), "prod")


def messages(catalog: FlowCatalog) -> str:
    return "\n".join(problem.message for problem in catalog.problems)


def test_合法流程没有问题(tmp_path) -> None:
    catalog = load(
        tmp_path, "id: f\ntitle: t\nstart: a\nsteps:\n  a: {agent: t_echo, next: {ok: end, skip: end}}\n"
    )
    assert catalog.problems == []
    assert catalog.is_active("f")


def test_子Agent的结果没写去向_报错(tmp_path) -> None:
    catalog = load(tmp_path, "id: f\ntitle: t\nstart: a\nsteps:\n  a: {agent: t_echo, next: end}\n")
    assert "skip" in messages(catalog)
    assert not catalog.is_active("f")


def test_指向不存在的步骤_报错(tmp_path) -> None:
    catalog = load(tmp_path, "id: f\ntitle: t\nstart: a\nsteps:\n  a: {agent: t_flaky, next: nowhere}\n")
    assert "nowhere" in messages(catalog)


def test_没实现的子Agent_启用的流程报错_没启用的只提醒(tmp_path) -> None:
    text = "id: f\ntitle: t\nenabled: {enabled}\nstart: a\nsteps:\n  a: {{agent: todo_agent, next: end}}\n"
    enabled = load(tmp_path, text.format(enabled="true"))
    assert [p.level for p in enabled.problems] == ["error"]
    disabled = load(tmp_path, text.format(enabled="false"), name="f")
    assert [p.level for p in disabled.problems] == ["warning"]


def test_独占资源用到输入里没有的字段_报错(tmp_path) -> None:
    text = (
        "id: f\ntitle: t\nstart: a\nsteps:\n"
        "  a: {agent: t_publish, exclusive: ['window:{window}'], next: end}\n"
    )
    assert "window" in messages(load(tmp_path, text))


def test_文件名和id不一致_报错(tmp_path) -> None:
    catalog = load(tmp_path, "id: other\ntitle: t\nstart: a\nsteps:\n  a: {agent: t_flaky}\n")
    assert "文件名" in messages(catalog)


def test_YAML写错_报错而不是崩溃(tmp_path) -> None:
    catalog = load(tmp_path, "id: f\n  title: [unclosed\n")
    assert "YAML" in messages(catalog)


def test_未知字段_报错(tmp_path) -> None:
    catalog = load(tmp_path, "id: f\ntitle: t\nstart: a\nsteps:\n  a: {agent: t_flaky, retries: 3}\n")
    assert "retries" in messages(catalog)


def test_流程图可以导出(tmp_path) -> None:
    catalog = load(tmp_path, "id: f\ntitle: t\nstart: a\nsteps:\n  a: {agent: t_flaky, title: 第一步}\n")
    mermaid = catalog.get("f").mermaid()
    assert mermaid.startswith("flowchart TD")
    assert "第一步" in mermaid
