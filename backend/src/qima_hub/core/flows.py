"""流程定义：backend/workflows/flows/*.yaml。主 Agent 按这里写的路线推动子 Agent 流转。

一个步骤有三种：
- agent：调一次子 Agent（默认）
- map：把输入里的一个列表拆开，每一项调一次子 Agent（并发执行，各自重试），全部结束后汇总
- wait：停下来等人或外部信号（审核通过、群里说「发布」），可以设超时

next 写法：
- next: publish                         正常完成（ok）就去 publish
- next: {ok: publish, not_found: end}   按子 Agent 返回的结果分支走
- 特殊目标：end（流程成功结束）、fail（流程失败并告警）
"""

from __future__ import annotations

import re
import string
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from qima_hub.core.registry import Registry

END = "end"
FAIL = "fail"
SPECIAL_TARGETS = frozenset({END, FAIL})
RUN_INPUT = "$input"
NAME = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
MAP_OUTCOMES = frozenset({"ok", "partial", "failed"})


class RetryPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_attempts: int | None = Field(default=None, ge=1, le=10)
    backoff_seconds: list[int] = Field(default_factory=lambda: [30, 120, 600], min_length=1)


class StepDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["agent", "map", "wait"] = "agent"
    title: str = ""
    agent: str | None = None
    next: str | dict[str, str] = END
    input_from: str | None = None
    map_over: str | None = None
    item_key: str | None = None
    exclusive: list[str] = Field(default_factory=list)
    retry: RetryPolicy = Field(default_factory=RetryPolicy)
    timeout_seconds: int | None = Field(default=None, ge=1, le=21600)
    max_wait_minutes: int = Field(default=1440, ge=1)
    timeout_minutes: int | None = Field(default=None, ge=1)
    on_uncertain: str | None = None
    on_failure: str | None = None
    priority: int = 100
    # 同一个流程实例里，这一步最多进入几次（「核实没找到 → 重新上传」这类回环的上限，防止无限循环）
    max_visits: int = Field(default=10, ge=1, le=100)

    def routes(self) -> dict[str, str]:
        if isinstance(self.next, str):
            if self.type == "map":
                return {"ok": self.next, "partial": self.next}
            return {"ok": self.next}
        return dict(self.next)

    def backoff_seconds(self, retry_number: int) -> int:
        """第 retry_number 次重试前等几秒（从 1 开始数）。"""
        sequence = self.retry.backoff_seconds
        return sequence[min(max(retry_number, 1) - 1, len(sequence) - 1)]


class FlowDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    description: str = ""
    owner: str = ""
    enabled: bool = True
    environments: list[Literal["dev", "test", "prod"]] | None = None
    start: str
    stuck_after_minutes: int | None = Field(default=None, ge=1)
    steps: dict[str, StepDef]

    def available_in(self, env: str) -> bool:
        return self.environments is None or env in self.environments

    def step_title(self, name: str) -> str:
        step = self.steps.get(name)
        return (step.title if step and step.title else name) if name not in SPECIAL_TARGETS else name

    def mermaid(self) -> str:
        """流程图（Mermaid 格式），可以贴进飞书文档或 GitHub 查看。"""
        lines = ["flowchart TD", "  START((开始))", f"  START --> {_node(self.start)}"]
        for name, step in self.steps.items():
            label = (step.title or name).replace('"', "'")
            detail = step.agent or ("等待" if step.type == "wait" else "")
            text = f"{label}<br/><small>{detail}</small>" if detail else label
            if step.type == "map":
                lines.append(f'  {_node(name)}[["{text}（逐项）"]]')
            elif step.type == "wait":
                lines.append(f'  {_node(name)}{{{{"{text}"}}}}')
            else:
                lines.append(f'  {_node(name)}["{text}"]')
            for outcome, target in step.routes().items():
                lines.append(f"  {_node(name)} -->|{outcome}| {_node(target)}")
            if step.on_uncertain:
                lines.append(f"  {_node(name)} -.->|结果不确定| {_node(step.on_uncertain)}")
            if step.on_failure:
                lines.append(f"  {_node(name)} -.->|失败| {_node(step.on_failure)}")
        lines += ["  END_((结束))", "  FAIL_((失败))"]
        return "\n".join(lines)


def _node(name: str) -> str:
    return {END: "END_", FAIL: "FAIL_"}.get(name, f"s_{name}")


@dataclass(frozen=True)
class FlowProblem:
    level: Literal["error", "warning"]
    flow: str
    message: str


class FlowNotFound(KeyError):
    def __init__(self, flow_id: str, reason: str) -> None:
        super().__init__(flow_id)
        self.flow_id = flow_id
        self.reason = reason

    def __str__(self) -> str:
        return f"流程「{self.flow_id}」不可用：{self.reason}"


def template_fields(template: str) -> list[str]:
    """exclusive 模板里用到的字段名，如 "account:{account_code}" → ["account_code"]。"""
    return [field for _, field, _, _ in string.Formatter().parse(template) if field]


def validate_flow(flow: FlowDef, registry: Registry | None) -> list[FlowProblem]:
    problems: list[FlowProblem] = []
    strict = flow.enabled

    def error(message: str) -> None:
        problems.append(FlowProblem("error", flow.id, message))

    def warning(message: str) -> None:
        problems.append(FlowProblem("warning", flow.id, message))

    def needs_agent(message: str) -> None:
        (error if strict else warning)(message)

    targets = set(flow.steps) | SPECIAL_TARGETS
    if not NAME.match(flow.id):
        error(f"流程 id「{flow.id}」只能用小写英文、数字、下划线")
    if flow.start not in flow.steps:
        error(f"start 指向的步骤「{flow.start}」不存在")

    for name, step in flow.steps.items():
        where = f"步骤「{name}」"
        if not NAME.match(name):
            error(f"{where}：步骤名只能用小写英文、数字、下划线")
        if name in SPECIAL_TARGETS:
            error(f"{where}：end、fail 是保留名字，不能当步骤名")
        if step.type in ("agent", "map") and not step.agent:
            error(f"{where}：type 是 {step.type}，必须写 agent")
        if step.type == "wait":
            if step.agent:
                error(f"{where}：wait 步骤不调用子 Agent，不要写 agent")
            if step.exclusive or step.on_uncertain:
                error(f"{where}：wait 步骤不能写 exclusive、on_uncertain")
        elif step.timeout_minutes is not None:
            error(f"{where}：timeout_minutes 只用于 wait 步骤；子 Agent 的超时用 timeout_seconds")
        if step.type == "map":
            if not step.map_over or not step.item_key:
                error(f"{where}：map 步骤必须写 map_over（拆哪个列表）和 item_key（每项用哪个字段当编号）")
            if step.on_uncertain:
                error(f"{where}：map 步骤不支持 on_uncertain，不确定的项会等人处理")
        elif step.map_over or step.item_key:
            error(f"{where}：只有 map 步骤才写 map_over、item_key")
        for outcome, target in step.routes().items():
            if not NAME.match(outcome):
                error(f"{where}：结果名「{outcome}」只能用小写英文、数字、下划线")
            if target not in targets:
                error(f"{where}：结果「{outcome}」指向的步骤「{target}」不存在")
        if step.input_from and step.input_from != RUN_INPUT and step.input_from not in flow.steps:
            error(f"{where}：input_from 指向的步骤「{step.input_from}」不存在（流程输入请写 $input）")
        if step.on_uncertain and step.on_uncertain not in flow.steps:
            error(f"{where}：on_uncertain 指向的步骤「{step.on_uncertain}」不存在")
        if step.on_failure and step.on_failure not in targets:
            error(f"{where}：on_failure 指向的步骤「{step.on_failure}」不存在")
        for template in step.exclusive:
            try:
                template_fields(template)
            except ValueError as problem:
                error(f"{where}：exclusive「{template}」写法不对：{problem}")

        if registry is None or step.agent is None:
            continue
        if not registry.has(step.agent):
            reason = registry.broken.get(step.agent)
            needs_agent(
                f"{where}：子 Agent「{step.agent}」" + (f"加载失败：{reason}" if reason else "还没有实现")
            )
            continue
        info = registry.info(step.agent)
        route_keys = set(step.routes())
        if step.type == "agent":
            missing = [outcome for outcome in info.outcomes if outcome not in route_keys]
            if missing:
                error(f"{where}：子 Agent「{info.name}」可能返回 {missing}，但 next 里没写这些结果去哪")
            extra = sorted(route_keys - set(info.outcomes))
            if extra:
                warning(f"{where}：next 里写了 {extra}，但子 Agent「{info.name}」不会返回这些结果")
            if step.on_uncertain and info.side_effects != "external":
                warning(f"{where}：子 Agent「{info.name}」没有外部动作，on_uncertain 用不上")
        else:
            extra = sorted(route_keys - MAP_OUTCOMES)
            if extra:
                error(f"{where}：map 步骤的结果只有 ok、partial、failed，不认识 {extra}")
        for template in step.exclusive:
            for field_name in template_fields(template):
                if field_name not in info.input_fields:
                    error(f"{where}：exclusive 用到的字段「{field_name}」不在子 Agent「{info.name}」的输入里")

    if flow.start in flow.steps:
        reachable = _reachable(flow)
        for name in flow.steps:
            if name not in reachable:
                warning(f"步骤「{name}」从 start 走不到，是不是漏写了 next？")
    return problems


def _reachable(flow: FlowDef) -> set[str]:
    seen: set[str] = set()
    queue = deque([flow.start])
    while queue:
        name = queue.popleft()
        if name in seen or name not in flow.steps:
            continue
        seen.add(name)
        step = flow.steps[name]
        queue.extend(step.routes().values())
        queue.extend(target for target in (step.on_uncertain, step.on_failure) if target)
    return seen


def _format_validation_error(error: ValidationError) -> str:
    parts = []
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"])
        parts.append(f"{location}：{item['msg']}")
    return "；".join(parts)


class FlowCatalog:
    def __init__(self, flows: dict[str, FlowDef], problems: list[FlowProblem], env: str) -> None:
        self._flows = flows
        self.problems = problems
        self.env = env

    @classmethod
    def load(cls, directory: Path, registry: Registry | None, env: str) -> FlowCatalog:
        flows: dict[str, FlowDef] = {}
        problems: list[FlowProblem] = []
        if not directory.is_dir():
            problems.append(FlowProblem("error", "-", f"找不到流程文件夹 {directory}"))
            return cls(flows, problems, env)
        for path in sorted(directory.glob("*.yaml")):
            flow_id = path.stem
            try:
                raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError as problem:
                problems.append(FlowProblem("error", flow_id, f"{path.name} 不是合法的 YAML：{problem}"))
                continue
            if not isinstance(raw, dict):
                problems.append(FlowProblem("error", flow_id, f"{path.name} 最外层应该是键值对"))
                continue
            try:
                flow = FlowDef.model_validate(raw)
            except ValidationError as problem:
                message = f"{path.name} 格式不对：{_format_validation_error(problem)}"
                problems.append(FlowProblem("error", flow_id, message))
                continue
            if flow.id != flow_id:
                problems.append(
                    FlowProblem("error", flow_id, f"{path.name} 里的 id 必须和文件名一样（{flow_id}）")
                )
                continue
            flows[flow.id] = flow
            problems.extend(validate_flow(flow, registry))
        return cls(flows, problems, env)

    def all(self) -> list[FlowDef]:
        return [self._flows[key] for key in sorted(self._flows)]

    def get(self, flow_id: str) -> FlowDef:
        if flow_id not in self._flows:
            raise FlowNotFound(flow_id, "workflows/flows/ 里没有这个流程")
        return self._flows[flow_id]

    def errors(self, flow_id: str | None = None) -> list[FlowProblem]:
        return [p for p in self.problems if p.level == "error" and (flow_id is None or p.flow == flow_id)]

    def inactive_reason(self, flow_id: str) -> str | None:
        if flow_id not in self._flows:
            return "workflows/flows/ 里没有这个流程"
        flow = self._flows[flow_id]
        if not flow.enabled:
            return "流程没有启用（enabled: false）"
        if not flow.available_in(self.env):
            return f"流程不在当前环境（{self.env}）运行"
        problems = self.errors(flow_id)
        if problems:
            return problems[0].message
        return None

    def is_active(self, flow_id: str) -> bool:
        return self.inactive_reason(flow_id) is None

    def active(self, flow_id: str) -> FlowDef:
        reason = self.inactive_reason(flow_id)
        if reason is not None:
            raise FlowNotFound(flow_id, reason)
        return self._flows[flow_id]
