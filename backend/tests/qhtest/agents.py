"""测试专用的子 Agent。行为由 WORLD 控制，模拟「平台上发生了什么」。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from qima_hub.sdk import (
    Agent,
    AgentContext,
    Fatal,
    NeedsHuman,
    NotReady,
    PageChanged,
    Result,
    Retryable,
    Signal,
    Spawn,
    Uncertain,
    register,
)

WORLD: dict[str, Any] = {}


class EchoIn(BaseModel):
    value: str = "x"


class EchoOut(BaseModel):
    value: str


@register
class TEcho(Agent):
    name = "t_echo"
    title = "测试：回声"
    owner = "测试"
    input_model = EchoIn
    output_model = EchoOut
    outcomes = ("ok", "skip")

    def run(self, data: EchoIn, ctx: AgentContext) -> Result:
        WORLD.setdefault("echo_dry_run", []).append(ctx.dry_run)
        if data.value == "skip":
            return Result.branch("skip", EchoOut(value="skipped"))
        spawn = []
        if data.value.startswith("spawn"):
            spawn = [Spawn(flow="child", business_key=f"child-{data.value}", input={"value": "from-parent"})]
        return Result.ok(EchoOut(value=data.value), spawn=spawn)


class FlakyIn(BaseModel):
    fail_times: int = 0


class FlakyOut(BaseModel):
    attempt: int


@register
class TFlaky(Agent):
    name = "t_flaky"
    title = "测试：不稳定"
    owner = "测试"
    input_model = FlakyIn
    output_model = FlakyOut

    def run(self, data: FlakyIn, ctx: AgentContext) -> Result:
        if ctx.attempt <= data.fail_times:
            raise Retryable(f"第 {ctx.attempt} 次网络超时")
        return Result.ok(FlakyOut(attempt=ctx.attempt))


class FileIn(BaseModel):
    video_code: str


class FileOut(BaseModel):
    video_url: str


@register
class TWaitFile(Agent):
    name = "t_wait_file"
    title = "测试：等成片"
    owner = "测试"
    input_model = FileIn
    output_model = FileOut

    def run(self, data: FileIn, ctx: AgentContext) -> Result:
        if not WORLD.get(f"file:{data.video_code}"):
            raise NotReady("成片还没放进文件夹", retry_after_seconds=60)
        return Result.ok(FileOut(video_url=f"https://files/{data.video_code}.mp4"))


class PublishIn(BaseModel):
    video_code: str
    account: str


class PublishOut(BaseModel):
    post_id: str = ""


@register
class TPublish(Agent):
    name = "t_publish"
    title = "测试：发布"
    owner = "测试"
    runs_on = "windows"
    side_effects = "external"
    input_model = PublishIn
    output_model = PublishOut

    def run(self, data: PublishIn, ctx: AgentContext) -> Result:
        WORLD.setdefault("publish_calls", []).append(data.video_code)
        behavior = WORLD.get(f"publish:{data.video_code}", "ok")
        if behavior == "uncertain":
            WORLD[f"posted:{data.video_code}"] = True
            raise Uncertain("已点击发布，但没等到确认")
        if behavior == "crash":
            raise RuntimeError("程序 bug")
        if behavior == "login":
            raise NeedsHuman(f"{data.account} 没登录")
        if behavior == "page":
            raise PageChanged("找不到上传按钮", page_step="上传")
        WORLD[f"posted:{data.video_code}"] = True
        return Result.ok(PublishOut(post_id=f"p-{data.video_code}"))


@register
class TVerify(Agent):
    name = "t_verify"
    title = "测试：后台核实"
    owner = "测试"
    runs_on = "windows"
    input_model = PublishIn
    output_model = PublishOut
    outcomes = ("found", "not_found")

    def run(self, data: PublishIn, ctx: AgentContext) -> Result:
        WORLD.setdefault("verify_calls", []).append(data.video_code)
        if WORLD.get(f"posted:{data.video_code}"):
            return Result.branch("found", PublishOut(post_id=f"p-{data.video_code}"))
        return Result.branch("not_found", PublishOut())


class ItemIn(BaseModel):
    id: str
    value: int = 1


class ItemOut(BaseModel):
    doubled: int


@register
class TItem(Agent):
    name = "t_item"
    title = "测试：逐项"
    owner = "测试"
    input_model = ItemIn
    output_model = ItemOut
    max_concurrency = 1

    def run(self, data: ItemIn, ctx: AgentContext) -> Result:
        if data.value < 0:
            raise Fatal("负数")
        return Result.ok(ItemOut(doubled=data.value * 2))


class ApproveIn(BaseModel):
    target_key: str


@register
class TApprover(Agent):
    name = "t_approver"
    title = "测试：发信号"
    owner = "测试"
    input_model = ApproveIn
    output_model = EchoOut

    def run(self, data: ApproveIn, ctx: AgentContext) -> Result:
        signal = Signal(
            flow="approval",
            business_key=data.target_key,
            step="approve",
            outcome="approved",
            data={"by": "bot"},
        )
        return Result.ok(EchoOut(value=data.target_key), signals=[signal])


TEST_AGENTS: dict[str, type[Agent]] = {
    cls.name: cls for cls in (TEcho, TFlaky, TWaitFile, TPublish, TVerify, TItem, TApprover)
}
