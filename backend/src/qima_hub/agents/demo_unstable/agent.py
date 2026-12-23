"""演示：不稳定的步骤（demo_unstable）。前几次故意失败，演示主 Agent 的自动重试。

负责人：架构组
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from qima_hub.sdk import Agent, AgentContext, Result, Retryable, register


class UnstableInput(BaseModel):
    fail_times: int = Field(default=1, ge=0, le=5, description="前几次故意失败")


class UnstableOutput(BaseModel):
    succeeded_on_attempt: int


@register
class DemoUnstable(Agent):
    name = "demo_unstable"
    title = "演示：不稳定的步骤"
    owner = "架构组"
    description = "前 fail_times 次抛 Retryable，之后成功。子 Agent 不写重试循环，交给主 Agent。"
    runs_on = "server"
    side_effects = "none"
    input_model = UnstableInput
    output_model = UnstableOutput
    timeout_seconds = 30
    max_attempts = 3

    def run(self, data: UnstableInput, ctx: AgentContext) -> Result:
        if ctx.attempt <= data.fail_times:
            raise Retryable(f"模拟网络超时（第 {ctx.attempt} 次）")
        return Result.ok(UnstableOutput(succeeded_on_attempt=ctx.attempt))
