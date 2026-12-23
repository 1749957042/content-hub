"""演示：打招呼（demo_greeter）。最简单的子 Agent，用来熟悉写法。

负责人：架构组
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from qima_hub.sdk import Agent, AgentContext, Result, register


class GreeterInput(BaseModel):
    name: str = Field(min_length=1, description="要打招呼的人")


class GreeterOutput(BaseModel):
    message: str = Field(description="问候语")


@register
class DemoGreeter(Agent):
    name = "demo_greeter"
    title = "演示：打招呼"
    owner = "架构组"
    description = "演示流程的第一步：根据输入的名字生成一句问候语。"
    runs_on = "server"
    side_effects = "none"
    input_model = GreeterInput
    output_model = GreeterOutput
    timeout_seconds = 30

    def run(self, data: GreeterInput, ctx: AgentContext) -> Result:
        hour = ctx.now_riyadh().hour
        greeting = "早上好" if hour < 12 else ("下午好" if hour < 18 else "晚上好")
        message = f"{greeting}，{data.name}（沙特时间 {ctx.now_riyadh():%H:%M}）"
        ctx.log.info("生成问候语", message=message)
        return Result.ok(GreeterOutput(message=message))
