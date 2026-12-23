"""子 Agent 正常结束时返回的结果。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel


@dataclass(frozen=True)
class Spawn:
    """让主 Agent 另外启动一个流程。business_key 相同的流程只会启动一次，可以放心重复返回。

    例：脚本入库后，每个「脚本 × 发布账号」启动一条成片发布流程：
        Spawn(flow="video_pipeline", business_key="AB-1210-01-TK26", input={"video_code": "AB-1210-01-TK26"})
    """

    flow: str
    business_key: str
    input: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Signal:
    """给另一个正在等待（wait 步骤）的流程发信号，让它继续往下走。

    例：群里说「发布 AB-1210」，解析指令的子 Agent 让对应的每条成片发布流程通过审核：
        Signal(flow="video_pipeline", business_key="AB-1210-01-TK26", step="await_approval", outcome="approved")
    对方不在等这一步时（已经发过了、被取消了），只记一笔，不报错。
    """

    flow: str
    business_key: str
    step: str
    outcome: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Result:
    """outcome 决定流程下一步走哪条路（在 workflows/flows/*.yaml 的 next 里配置）。

    - Result.ok(数据)                 正常完成，走 next 里的 ok
    - Result.branch("not_found", 数据) 走 next 里的 not_found
    数据必须是这个子 Agent 的 output_model。只放编号、链接和统计数字，大块数据写数据库。
    spawn：启动别的流程；signals：让别的正在等待的流程继续。
    """

    outcome: str
    data: BaseModel | None = None
    note: str = ""
    spawn: tuple[Spawn, ...] = ()
    signals: tuple[Signal, ...] = ()

    @classmethod
    def ok(
        cls,
        data: BaseModel | None = None,
        *,
        note: str = "",
        spawn: list[Spawn] | None = None,
        signals: list[Signal] | None = None,
    ) -> Result:
        return cls(outcome="ok", data=data, note=note, spawn=tuple(spawn or ()), signals=tuple(signals or ()))

    @classmethod
    def branch(
        cls,
        outcome: str,
        data: BaseModel | None = None,
        *,
        note: str = "",
        spawn: list[Spawn] | None = None,
        signals: list[Signal] | None = None,
    ) -> Result:
        return cls(
            outcome=outcome, data=data, note=note, spawn=tuple(spawn or ()), signals=tuple(signals or ())
        )
