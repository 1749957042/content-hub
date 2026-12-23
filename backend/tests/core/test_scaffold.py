"""uv run qima-hub agent new 生成的子 Agent 要能直接通过检查和测试。"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest

from qima_hub.core.scaffold import ScaffoldError, create_agent
from qima_hub.sdk.agent import validate_agent_class
from qima_hub.sdk.testing import FakeContext, run_agent


def test_生成的子Agent合规且能跑(tmp_path: Path) -> None:
    package = tmp_path / "scaffold_pkg"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    target = create_agent(
        "sample_publisher",
        title="示例发布",
        owner="小王",
        runs_on="windows",
        side_effects="external",
        agents_dir=package,
    )
    assert {path.name for path in target.iterdir()} == {"__init__.py", "agent.py", "AGENT.md", "tests"}
    assert "小王" in (target / "AGENT.md").read_text(encoding="utf-8")
    compile((target / "tests" / "test_agent.py").read_text(encoding="utf-8"), "test_agent.py", "exec")

    sys.path.insert(0, str(tmp_path))
    try:
        module = importlib.import_module("scaffold_pkg.sample_publisher.agent")
    finally:
        sys.path.remove(str(tmp_path))
    agent_cls = module.SamplePublisher
    assert validate_agent_class(agent_cls) == []
    assert (agent_cls.runs_on, agent_cls.side_effects) == ("windows", "external")
    result = run_agent(
        agent_cls, {"video_code": "AB-1210-01-TK26"}, FakeContext(dry_run=True, runs_on="windows")
    )
    assert result.outcome == "ok"


@pytest.mark.parametrize("name", ["Bad-Name", "demo_x", "ab", "_hidden"])
def test_名字不合规拒绝生成(tmp_path: Path, name: str) -> None:
    with pytest.raises(ScaffoldError):
        create_agent(name, title="t", owner="o", agents_dir=tmp_path)


def test_已存在不覆盖(tmp_path: Path) -> None:
    create_agent("sample_one", title="t", owner="o", agents_dir=tmp_path)
    with pytest.raises(ScaffoldError, match="已经存在"):
        create_agent("sample_one", title="t", owner="o", agents_dir=tmp_path)
