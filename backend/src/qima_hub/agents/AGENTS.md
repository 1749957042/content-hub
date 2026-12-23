# 写子 Agent（团队的主要工作区）

每个子 Agent 是流程里的一步，一个文件夹一个，主 Agent 自动发现。你只改**自己负责的那个文件夹**。

## 新建

```bash
cd backend
uv run qima-hub agent new tiktok_publisher --title "TikTok 发布" --owner 张三 --runs-on windows --side-effects external
```

会生成：

```
agents/tiktok_publisher/
├─ AGENT.md          说明书：职责、输入输出、出错怎么办、业务规则（先写它）
├─ agent.py          代码
├─ __init__.py
└─ tests/test_agent.py
```

名字和任务清单见 `docs/business/agents-backlog.md`，不要自己发明新的子 Agent，先确认清单里有。

## 骨架

```python
from pydantic import BaseModel, Field
from qima_hub.sdk import Agent, AgentContext, NeedsHuman, Result, Retryable, Uncertain, register


class PublishInput(BaseModel):
    video_code: str = Field(description="成片编号")


class PublishOutput(BaseModel):
    post_id: str = ""


@register
class TiktokPublisher(Agent):
    name = "tiktok_publisher"  # 必须和文件夹名一样
    title = "TikTok 发布"
    owner = "张三"
    runs_on = "windows"  # server：服务器；windows：发布电脑（能用比特浏览器）
    side_effects = "external"  # none / internal（写库）/ external（发布、写飞书、发消息）
    input_model = PublishInput
    output_model = PublishOutput
    outcomes = ("ok",)  # 会返回哪些结果分支；流程 YAML 里每个都要有去向
    timeout_seconds = 900
    max_attempts = 3

    def run(self, data: PublishInput, ctx: AgentContext) -> Result:
        if ctx.dry_run:
            return Result.ok(PublishOutput(), note="预览：不真的发布")
        ...
        return Result.ok(PublishOutput(post_id=post_id))
```

## 出错时抛什么（最重要）

**不要自己写重试循环、不要吞掉错误。** 抛对类型，主 Agent 统一处理：

| 情况 | 抛 | 主 Agent 会 |
| --- | --- | --- |
| 网络、下载、接口超时，**确定**没产生外部动作 | `Retryable("下载视频超时")` | 按退避时间自动重试 |
| 条件还没满足（成片还没放进文件夹） | `NotReady("还没有成片", retry_after_seconds=600)` | 过一会儿再查，不算失败 |
| 没登录、要验证码、账号被封 | `NeedsHuman("TK26 没登录")` | 告警，等人处理后在页面点重试 |
| **已经点了发布但没确认结果** | `Uncertain("已点击发布，没等到确认")` | **绝不重发**，转到核实步骤 |
| 页面上找不到按钮 | `PageChanged("找不到上传按钮", page_step="上传")` | 重试；连续卡在同一步就暂停这个子 Agent |
| 配置缺失、数据不对 | `Fatal("账号没有配置固定标签")` | 不重试，告警 |

`side_effects = "external"` 的子 Agent 如果抛了没预料到的异常，主 Agent 按「结果不确定」处理（宁可核实，不重发）。

## 必须遵守

1. **只 import** `qima_hub.sdk`、`qima_hub.domain`、`qima_hub.integrations` 和自己文件夹里的代码。不 import `qima_hub.core`、不 import 别的子 Agent。需要别的步骤的结果，让流程把它传给你。
2. **预览模式**：`ctx.dry_run` 为真时可以读、可以算，不能发布、不能写飞书、不能发消息。
3. **Windows 上跑的子 Agent 不碰数据库**（`ctx.db` 会报错）：需要的数据放进输入，结果放进输出，由服务器上的步骤写库。
4. **写数据库按编号 upsert**，同一个任务跑两遍结果一样。
5. **输出只放编号、链接、统计数字**（上限 256 KB），大块数据写数据库。
6. 长任务每做完一小段调一次 `ctx.check_cancelled()`，群里说「停」才停得下来。
7. 下载的文件放 `ctx.work_dir`，任务结束自动清理。
8. 时间用 `ctx.now()` / `ctx.now_riyadh()`；日志用 `ctx.log.info("中文", 字段=值)`。
9. playwright、yt_dlp、cv2、rapidocr 只能在 `run()` 里面 import（服务器上没装）。
10. 大模型用 `ctx.llm.structured(提示, 格式)`，拿到结果后**对照真实数据核对**，对不上就 `NeedsHuman`，不要硬做。
11. 自己的配置：在文件夹里定义 `class Settings(AgentSettings)`（见 `qima_hub/sdk/settings.py`），同时写进 `backend/.env.example`。
12. 业务规则以 `docs/business/rules.md` 为准，在 `AGENT.md` 里写清楚你遵守了哪几条（写编号）。

## 测试

```python
from qima_hub.sdk.testing import FakeContext, FakeLLM, make_test_session, run_agent


def test_正常发布() -> None:
    result = run_agent(TiktokPublisher, {"video_code": "AB-1210-01-TK26"}, FakeContext())
    assert result.outcome == "ok"
```

至少覆盖：正常、预览模式不产生外部动作、每一种会抛的错误。测试里**不连真实的飞书、平台、大模型**，用假数据和 `FakeLLM`。

## 调试

```bash
uv run qima-hub agent run tiktok_publisher --input '{"video_code": "AB-1210-01-TK26"}'          # 预览模式
uv run qima-hub agent run tiktok_publisher --input-file sample.json --real                       # 真的执行（会要求人确认）
```

## 接进流程

子 Agent 写好、测试通过后，在 PR 里说明要接在哪个流程的哪一步，由架构组改 `workflows/flows/*.yaml` 并启用。
