"""子 Agent 注册表：自动扫描 qima_hub/agents/ 下的每个文件夹，不需要在任何地方手动登记。

一个子 Agent 写坏了（语法错误、定义不合规）只会让它自己不可用，并在「子 Agent」页面和告警里报出来，
不会拖垮整个平台。
"""

from __future__ import annotations

import importlib
import pkgutil
import traceback
from dataclasses import dataclass, field
from typing import Any

from qima_hub.core.logs import get_logger
from qima_hub.sdk.agent import Agent, AgentDefinitionError, registered_agents

AGENTS_PACKAGE = "qima_hub.agents"
log = get_logger(__name__)


class AgentNotFound(KeyError):
    def __init__(self, name: str, reason: str = "") -> None:
        super().__init__(name)
        self.name = name
        self.reason = reason

    def __str__(self) -> str:
        suffix = f"：{self.reason}" if self.reason else ""
        return f"找不到子 Agent「{self.name}」{suffix}"


@dataclass(frozen=True)
class AgentInfo:
    name: str
    title: str
    owner: str
    description: str
    runs_on: str
    side_effects: str
    outcomes: tuple[str, ...]
    timeout_seconds: int
    max_attempts: int
    max_concurrency: int | None
    min_interval_seconds: float
    input_fields: tuple[str, ...]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    module: str
    cls: type[Agent] = field(repr=False, compare=False)

    @classmethod
    def from_class(cls, agent_cls: type[Agent]) -> AgentInfo:
        return cls(
            name=agent_cls.name,
            title=agent_cls.title,
            owner=agent_cls.owner,
            description=(agent_cls.description or agent_cls.__doc__ or "").strip(),
            runs_on=agent_cls.runs_on,
            side_effects=agent_cls.side_effects,
            outcomes=tuple(agent_cls.outcomes),
            timeout_seconds=agent_cls.timeout_seconds,
            max_attempts=agent_cls.max_attempts,
            max_concurrency=agent_cls.max_concurrency,
            min_interval_seconds=float(agent_cls.min_interval_seconds),
            input_fields=tuple(agent_cls.input_model.model_fields),
            input_schema=agent_cls.input_model.model_json_schema(),
            output_schema=agent_cls.output_model.model_json_schema(),
            module=agent_cls.__module__,
            cls=agent_cls,
        )


class Registry:
    def __init__(self, agents: dict[str, type[Agent]], broken: dict[str, str] | None = None) -> None:
        self._infos = {name: AgentInfo.from_class(agent_cls) for name, agent_cls in agents.items()}
        self.broken: dict[str, str] = dict(broken or {})

    @classmethod
    def discover(cls, package: str = AGENTS_PACKAGE) -> Registry:
        """导入 agents/ 下每个文件夹的 agent.py。文件夹名以 _ 开头的（如 _template）跳过。"""
        root = importlib.import_module(package)
        broken: dict[str, str] = {}
        found: dict[str, type[Agent]] = {}
        for module in sorted(pkgutil.iter_modules(root.__path__), key=lambda item: item.name):
            folder = module.name
            if not module.ispkg or folder.startswith("_"):
                continue
            try:
                agent_cls = load_agent_class(folder, package=package)
            except AgentNotFound as error:
                broken[folder] = error.reason
                log.error("子 Agent 加载失败", agent=folder, reason=error.reason)
                continue
            found[folder] = agent_cls
        return cls(found, broken)

    def names(self) -> list[str]:
        return sorted(self._infos)

    def infos(self) -> list[AgentInfo]:
        return [self._infos[name] for name in self.names()]

    def has(self, name: str) -> bool:
        return name in self._infos

    def info(self, name: str) -> AgentInfo:
        if name in self._infos:
            return self._infos[name]
        raise AgentNotFound(name, self.broken.get(name, "agents/ 下没有这个文件夹"))

    def get(self, name: str) -> type[Agent]:
        return self.info(name).cls


def load_agent_class(name: str, *, package: str = AGENTS_PACKAGE) -> type[Agent]:
    """导入单个子 Agent。执行器的子进程只加载要跑的那一个，速度快，也不受别的子 Agent 出错影响。"""
    module_name = f"{package}.{name}.agent"
    before = registered_agents()
    try:
        module = importlib.import_module(module_name)
    except AgentDefinitionError as error:
        raise AgentNotFound(name, str(error)) from error
    except ModuleNotFoundError as error:
        if error.name in (module_name, f"{package}.{name}"):
            raise AgentNotFound(name, f"缺少 {name}/agent.py") from error
        raise AgentNotFound(name, f"导入出错：{error}") from error
    except Exception as error:
        detail = "".join(traceback.format_exception_only(error)).strip()
        raise AgentNotFound(name, f"导入出错：{detail}") from error

    candidates = [
        agent_cls
        for agent_cls in registered_agents().values()
        if agent_cls.__module__ == module.__name__ or agent_cls.name == name
    ]
    if not candidates and name in before:
        candidates = [before[name]]
    if len(candidates) != 1:
        raise AgentNotFound(
            name, f"{name}/agent.py 里必须正好有一个加了 @register 的类，现在有 {len(candidates)} 个"
        )
    agent_cls = candidates[0]
    if agent_cls.name != name:
        raise AgentNotFound(name, f"类里的 name「{agent_cls.name}」和文件夹名「{name}」不一样")
    return agent_cls
