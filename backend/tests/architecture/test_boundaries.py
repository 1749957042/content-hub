"""架构规则：把「不能做的事」写成测试。不管是人还是 AI 工具改代码，跑一遍测试就能发现越界。

这些测试属于冻结区，失败时要改的是你的代码，不是这里的规则。
"""

from __future__ import annotations

import ast
import importlib.util
from collections.abc import Iterator
from pathlib import Path

import pytest

from qima_hub.api.business import discover_routers
from qima_hub.core.flows import FlowCatalog
from qima_hub.core.integrity import REPO_DIR, check_frozen_zone, compute_lock
from qima_hub.core.registry import Registry
from qima_hub.core.scheduler import load_schedules

SRC = Path(__file__).resolve().parents[2] / "src" / "qima_hub"
BACKEND = SRC.parents[1]
HEAVY_LIBRARIES = ("playwright", "cv2", "rapidocr_onnxruntime", "yt_dlp", "onnxruntime")
AGENT_ALLOWED = ("qima_hub.sdk", "qima_hub.domain", "qima_hub.integrations")


def python_files(folder: Path) -> Iterator[Path]:
    yield from (path for path in folder.rglob("*.py") if "__pycache__" not in path.parts)


def imports_of(path: Path) -> Iterator[tuple[str, int, bool]]:
    """(模块名, 行号, 是否写在文件顶层)。相对导入换算成完整模块名。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    top_level = {id(node) for node in tree.body}
    package = ".".join(path.relative_to(SRC.parent).with_suffix("").parts[:-1])
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, node.lineno, id(node) in top_level
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                base = base[: len(base) - node.level + 1]
                module = ".".join([*base, node.module] if node.module else base)
            else:
                module = node.module or ""
            yield module, node.lineno, id(node) in top_level


def agent_dirs() -> list[Path]:
    root = SRC / "agents"
    return sorted(
        path
        for path in root.iterdir()
        if path.is_dir() and not path.name.startswith("_") and (path / "__init__.py").exists()
    )


def test_主Agent不依赖任何具体的子Agent和接口() -> None:
    problems = [
        f"{path.relative_to(SRC)}:{line} import 了 {module}"
        for folder in (SRC / "core", SRC / "sdk")
        for path in python_files(folder)
        for module, line, _ in imports_of(path)
        if module.startswith(("qima_hub.agents", "qima_hub.api"))
    ]
    assert not problems, "主 Agent 不能依赖子 Agent 或接口层：\n" + "\n".join(problems)


@pytest.mark.parametrize("folder", agent_dirs(), ids=lambda path: path.name)
def test_子Agent只能用sdk_domain_integrations_不能互相引用(folder: Path) -> None:
    own = f"qima_hub.agents.{folder.name}"
    problems = [
        f"{path.relative_to(SRC)}:{line} import 了 {module}"
        for path in python_files(folder)
        for module, line, _ in imports_of(path)
        if module.startswith("qima_hub.")
        and not module.startswith(AGENT_ALLOWED)
        and module != own
        and not module.startswith(own + ".")
    ]
    assert not problems, (
        "子 Agent 只能 import qima_hub.sdk / qima_hub.domain / qima_hub.integrations 和自己文件夹里的代码。"
        "需要别的子 Agent 的结果，请在流程里把它的输出交给你：\n" + "\n".join(problems)
    )


@pytest.mark.parametrize("folder", agent_dirs(), ids=lambda path: path.name)
def test_Windows专用的库只能在run里面import(folder: Path) -> None:
    problems = [
        f"{path.relative_to(SRC)}:{line} 在文件顶部 import 了 {module}"
        for path in python_files(folder)
        if "tests" not in path.parts
        for module, line, top in imports_of(path)
        if top and module.split(".")[0] in HEAVY_LIBRARIES
    ]
    assert not problems, "服务器上没有装这些库，写在顶部会导致服务器加载不了这个子 Agent：\n" + "\n".join(
        problems
    )


def test_业务层不反向依赖() -> None:
    rules = [
        (SRC / "domain", ("qima_hub.agents", "qima_hub.api", "qima_hub.integrations")),
        (SRC / "integrations", ("qima_hub.agents", "qima_hub.api", "qima_hub.domain")),
        (SRC / "api" / "business", ("qima_hub.agents",)),
    ]
    problems = [
        f"{path.relative_to(SRC)}:{line} import 了 {module}"
        for folder, forbidden in rules
        for path in python_files(folder)
        for module, line, _ in imports_of(path)
        if module.startswith(forbidden)
    ]
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("folder", agent_dirs(), ids=lambda path: path.name)
def test_每个子Agent都有说明文档和测试(folder: Path) -> None:
    assert (folder / "agent.py").exists(), "缺 agent.py"
    doc = folder / "AGENT.md"
    assert doc.exists(), "缺 AGENT.md（职责、输入、输出、出错怎么办、业务规则）"
    text = doc.read_text(encoding="utf-8")
    for section in ("## 职责", "## 输入", "## 输出"):
        assert section in text, f"AGENT.md 缺少「{section}」一节"
    assert list((folder / "tests").glob("test_*.py")), "缺测试：tests/test_agent.py"


def test_所有子Agent都能正常加载() -> None:
    assert Registry.discover().broken == {}


def test_所有业务接口都能正常加载() -> None:
    broken: dict[str, str] = {}
    list(discover_routers(broken))
    assert broken == {}


def test_仓库里的流程和定时任务没有错误() -> None:
    registry = Registry.discover()
    catalog = FlowCatalog.load(BACKEND / "workflows" / "flows", registry, "prod")
    errors = [f"{problem.flow}：{problem.message}" for problem in catalog.errors()]
    assert not errors, "\n".join(errors)
    _, problems = load_schedules(BACKEND / "workflows" / "schedules.yaml", catalog)
    assert not [problem.message for problem in problems if problem.level == "error"]


def test_完整性校验算法和guard脚本一致() -> None:
    guard_path = REPO_DIR / "scripts" / "guard.py"
    if not guard_path.exists():
        pytest.skip("只有 backend 目录（没有 scripts/guard.py）")
    spec = importlib.util.spec_from_file_location("qima_guard", guard_path)
    assert spec is not None
    assert spec.loader is not None
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    assert guard.compute_lock(REPO_DIR) == compute_lock(REPO_DIR)


def test_主Agent冻结区没有被改动() -> None:
    problems = check_frozen_zone(REPO_DIR)
    assert not problems, (
        "主 Agent（冻结区）和 guard/frozen.lock 登记的不一致：\n"
        + "\n".join(problems[:30])
        + "\n\n如果不是你改的：git checkout 恢复这些文件。"
        "\n如果你是架构组、确实要改主 Agent：改完运行 uv run scripts/guard.py lock，并在 PR 里说明。"
    )
