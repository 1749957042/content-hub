"""子 Agent 的写法。完整示例见 agents/_template/agent.py，新建请用 `uv run qima-hub agent new 名字`。"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, ClassVar, Literal, TypeVar

from pydantic import BaseModel, ValidationError

from qima_hub.sdk.result import Result, Signal, Spawn

if TYPE_CHECKING:
    from qima_hub.sdk.context import AgentContext

RunsOn = Literal["server", "windows"]
SideEffects = Literal["none", "internal", "external"]

NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,47}$")
OUTCOME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
# map 步骤汇总、wait 步骤超时用的结果名，子 Agent 不能自己用
RESERVED_OUTCOMES = frozenset({"partial", "failed", "timeout"})
MAX_OUTPUT_BYTES = 256 * 1024


class AgentDefinitionError(Exception):
    """子 Agent 的类定义写错了（缺字段、名字不合规等）。"""


class InvalidOutput(Exception):
    """子 Agent 返回的结果不符合约定。这是代码 bug，主 Agent 不会重试。"""


class Agent(ABC):
    """所有子 Agent 的基类。

    必填：
        name           英文名，必须和文件夹名一样，如 "tiktok_publisher"
        title          中文名，界面上显示，如 "TikTok 发布"
        owner          负责人
        input_model    输入格式（Pydantic 模型）
        output_model   输出格式（Pydantic 模型）
        run()          干活的地方

    选填（不写就用默认值）：
        runs_on              在哪跑：server（服务器，默认）或 windows（发布电脑，能用比特浏览器）
        side_effects         有没有外部动作：none（只读/只算）、internal（写自己的数据库）、
                             external（发布、写飞书、发消息这类出了门就收不回的动作）
        outcomes             可能返回的结果分支，默认只有 ("ok",)
        timeout_seconds      一次最多跑多久，超时会被强制停掉，默认 300 秒
        max_attempts         Retryable 最多试几次，默认 3
        max_concurrency      同时最多几个在跑（降低请求量用），默认不限
        min_interval_seconds 两次开始之间至少隔几秒（「一个一个账号读，中间停 2 秒」），默认 0
    """

    name: ClassVar[str]
    title: ClassVar[str]
    owner: ClassVar[str]
    description: ClassVar[str] = ""
    runs_on: ClassVar[RunsOn] = "server"
    side_effects: ClassVar[SideEffects] = "none"
    input_model: ClassVar[type[BaseModel]]
    output_model: ClassVar[type[BaseModel]]
    outcomes: ClassVar[tuple[str, ...]] = ("ok",)
    timeout_seconds: ClassVar[int] = 300
    max_attempts: ClassVar[int] = 3
    max_concurrency: ClassVar[int | None] = None
    min_interval_seconds: ClassVar[float] = 0.0

    @abstractmethod
    def run(self, data: Any, ctx: AgentContext) -> Result:
        """干活的地方。data 是已经按 input_model 校验过的对象。"""


AgentClassT = TypeVar("AgentClassT", bound=type[Agent])

_REGISTRY: dict[str, type[Agent]] = {}


def validate_agent_class(cls: type[Agent]) -> list[str]:
    """检查子 Agent 的类定义，返回问题列表（空列表 = 没问题）。"""
    problems: list[str] = []
    name = getattr(cls, "name", None)
    if not isinstance(name, str) or not NAME_PATTERN.match(name):
        problems.append("name 必须是 3~48 位小写英文、数字、下划线，且以字母开头，并和文件夹名一致")
    for attr in ("title", "owner"):
        value = getattr(cls, attr, None)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{attr} 不能为空")
    for attr in ("input_model", "output_model"):
        model = getattr(cls, attr, None)
        if not (isinstance(model, type) and issubclass(model, BaseModel)):
            problems.append(f"{attr} 必须是一个 Pydantic BaseModel 类")
    if cls.runs_on not in ("server", "windows"):
        problems.append("runs_on 只能是 server 或 windows")
    if cls.side_effects not in ("none", "internal", "external"):
        problems.append("side_effects 只能是 none、internal、external")
    if not isinstance(cls.outcomes, tuple) or not cls.outcomes:
        problems.append('outcomes 必须是非空的元组，如 ("ok",) 或 ("ok", "not_found")')
    else:
        for outcome in cls.outcomes:
            if not isinstance(outcome, str) or not OUTCOME_PATTERN.match(outcome):
                problems.append(f"结果名「{outcome}」不合规：只能用小写英文、数字、下划线")
            elif outcome in RESERVED_OUTCOMES:
                problems.append(f"结果名「{outcome}」是主 Agent 保留的，换一个名字")
    if not isinstance(cls.timeout_seconds, int) or not 1 <= cls.timeout_seconds <= 6 * 3600:
        problems.append("timeout_seconds 必须是 1 到 21600 之间的整数")
    if not isinstance(cls.max_attempts, int) or not 1 <= cls.max_attempts <= 10:
        problems.append("max_attempts 必须是 1 到 10 之间的整数")
    if cls.max_concurrency is not None and (
        not isinstance(cls.max_concurrency, int) or cls.max_concurrency < 1
    ):
        problems.append("max_concurrency 不写或者写大于 0 的整数")
    if cls.min_interval_seconds < 0:
        problems.append("min_interval_seconds 不能小于 0")
    if getattr(cls.run, "__isabstractmethod__", False):
        problems.append("没有实现 run() 方法")
    return problems


def register[AgentClassT: type[Agent]](cls: AgentClassT) -> AgentClassT:
    """把子 Agent 登记给主 Agent。写在类定义上面：@register"""
    problems = validate_agent_class(cls)
    if problems:
        raise AgentDefinitionError(
            f"子 Agent {cls.__module__}.{cls.__qualname__} 定义有问题：" + "；".join(problems)
        )
    existing = _REGISTRY.get(cls.name)
    if existing is not None and (existing.__module__, existing.__qualname__) != (
        cls.__module__,
        cls.__qualname__,
    ):
        raise AgentDefinitionError(
            f"子 Agent 名字「{cls.name}」重复了：{existing.__module__} 和 {cls.__module__}"
        )
    _REGISTRY[cls.name] = cls
    return cls


def registered_agents() -> dict[str, type[Agent]]:
    return dict(_REGISTRY)


def serialize_result(
    agent_cls: type[Agent],
    result: object,
) -> tuple[str, dict[str, Any], str, list[dict[str, Any]], list[dict[str, Any]]]:
    """把子 Agent 的返回值检查并转成 JSON 能存的格式：(结果分支, 输出, 备注, 要启动的流程, 要发的信号)。

    主 Agent 和测试工具都用这一个函数，保证测试里能过的，线上也能过。
    """
    if not isinstance(result, Result):
        raise InvalidOutput(
            f"run() 必须返回 Result.ok(...) 或 Result.branch(...)，实际返回了 {type(result).__name__}"
        )
    if result.outcome not in agent_cls.outcomes:
        raise InvalidOutput(
            f"返回了结果「{result.outcome}」，但 outcomes 里只登记了 {list(agent_cls.outcomes)}"
        )
    if result.data is None:
        try:
            data = agent_cls.output_model.model_validate({})
        except ValidationError as error:
            raise InvalidOutput(
                f"没有返回数据，但 output_model 有必填字段：{error.errors()[0]['loc']}"
            ) from error
    elif isinstance(result.data, agent_cls.output_model):
        data = result.data
    else:
        raise InvalidOutput(
            f"返回的数据类型是 {type(result.data).__name__}，应该是 {agent_cls.output_model.__name__}"
        )
    output = data.model_dump(mode="json")
    size = len(json.dumps(output, ensure_ascii=False).encode("utf-8"))
    if size > MAX_OUTPUT_BYTES:
        raise InvalidOutput(f"输出太大（{size // 1024} KB），只放编号和统计数字，大块数据写数据库")
    spawns: list[dict[str, Any]] = []
    for item in result.spawn:
        if not isinstance(item, Spawn) or not item.flow or not item.business_key:
            raise InvalidOutput("spawn 里每一项都必须是 Spawn(flow=..., business_key=...)")
        spawns.append({"flow": item.flow, "business_key": item.business_key, "input": dict(item.input)})
    signals: list[dict[str, Any]] = []
    for signal in result.signals:
        if not isinstance(signal, Signal) or not all(
            (signal.flow, signal.business_key, signal.step, signal.outcome)
        ):
            raise InvalidOutput(
                "signals 里每一项都必须是 Signal(flow=..., business_key=..., step=..., outcome=...)"
            )
        signals.append(
            {
                "flow": signal.flow,
                "business_key": signal.business_key,
                "step": signal.step,
                "outcome": signal.outcome,
                "data": dict(signal.data),
            }
        )
    return result.outcome, output, result.note, spawns, signals
