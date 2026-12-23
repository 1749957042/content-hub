"""演示：逐项处理（demo_item）。用在 map 步骤里，每一项单独执行、单独重试。

负责人：架构组
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from qima_hub.sdk import Agent, AgentContext, Fatal, Result, register


class ItemInput(BaseModel):
    id: str = Field(description="这一项的编号（比如账号编号）")
    value: int = Field(description="要处理的数字，负数会失败")


class ItemOutput(BaseModel):
    doubled: int


@register
class DemoItem(Agent):
    name = "demo_item"
    title = "演示：逐项处理"
    owner = "架构组"
    description = "把数字乘 2。负数抛 Fatal，演示「部分失败」时主 Agent 如何汇总。"
    runs_on = "server"
    side_effects = "none"
    input_model = ItemInput
    output_model = ItemOutput
    timeout_seconds = 30
    max_concurrency = 2  # 同时最多 2 项在跑（真实场景：降低对平台的请求量）

    def run(self, data: ItemInput, ctx: AgentContext) -> Result:
        if data.value < 0:
            raise Fatal(f"第 {data.id} 项的数字是负数，没法处理")
        ctx.log.info("处理一项", item=data.id)
        return Result.ok(ItemOutput(doubled=data.value * 2))
