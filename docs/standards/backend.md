# 后端规范

> Python 3.12，uv 管理依赖。所有命令在 `backend/` 下运行。写子 Agent 的详细说明在 `backend/src/qima_hub/agents/AGENTS.md`，本文是完整规范。

## 1. 子 Agent

### 1.1 一个子 Agent 只做一件事

能用一句话说清楚它做什么。做两件事就拆成两个，由流程串起来。比如「上传」和「核实」是两个子 Agent，因为核实还会在上传结果不确定时单独被调用。

### 1.2 输入输出

- 用 Pydantic 模型定义，每个字段写中文 `description`。
- 输入只要真正用到的字段；输出只放编号、链接、统计数字（上限 256 KB）。
- 字段名和上下游保持一致（成片编号一律叫 `video_code`，账号编号一律叫 `account_code`，窗口编号一律叫 `browser_window`）。

### 1.3 结果分支（outcomes）

- 正常完成返回 `Result.ok(...)`。
- 需要流程走不同的路时用 `Result.branch("名字", ...)`，并在 `outcomes` 里登记。
- **「找不到」「不需要做」不是错误**，是结果分支（如核实的 `not_found`、排期的 `skipped`）；错误是「这一步没能完成」。

### 1.4 出错

| 情况 | 抛 |
| --- | --- |
| 网络、下载、接口超时，**确定**没产生外部动作 | `Retryable` |
| 条件还没满足 | `NotReady(retry_after_seconds=...)` |
| 要人处理（没登录、验证码、封号、权限） | `NeedsHuman` |
| 已经产生外部动作但没确认结果 | `Uncertain` |
| 页面找不到元素 | `PageChanged(page_step=...)` |
| 配置缺失、数据不对 | `Fatal` |

禁止：

```python
# ✗ 自己重试
for i in range(3):
    try: upload()
    except Exception: time.sleep(10)

# ✗ 吞掉错误
try: upload()
except Exception: pass

# ✗ 错误信息没用
raise Fatal("出错了")
```

```python
# ✓ 说清楚哪里出了什么问题、人该怎么处理
raise NeedsHuman(f"{data.account_code}（窗口 {data.browser_window}）没登录，请在比特浏览器里登录后点重试")
```

### 1.5 外部动作和预览模式

- `side_effects` 必须如实填写。会发布、写飞书、发群消息、删文件的都是 `external`。
- `ctx.dry_run` 为真时：可以读、可以算、可以打开页面看，**不能提交、不能写、不能发**。返回「预览：会做什么」。
- 每个有外部动作的子 Agent 都要有一条测试证明预览模式下没有外部动作。

### 1.6 数据库

- 只有 `runs_on = "server"` 的子 Agent 能用 `ctx.db`。Windows 上的子 Agent 把结果放进输出，由后面的服务器步骤入库。
- 一律按编号 upsert，任务跑两遍结果一样（主 Agent 在执行器失联时会重跑没有外部动作的任务）。
- `ctx.db` 在子 Agent 成功返回后自动提交，抛错自动回滚。不要自己 `commit()`。
- 不写原始 SQL 拼接；用 SQLAlchemy 的 `select`、`insert`。
- 改表结构：改 `domain/models.py` → `uv run qima-hub db revision -m "说明"` → **打开生成的迁移文件检查**（只包含你想改的表）→ 提 PR 给架构组。

### 1.7 时间

- 不用 `datetime.now()`、`time.time()` 算业务时间（检查会拦）。用 `ctx.now()`（UTC）、`ctx.now_riyadh()`（沙特）。
- 存库一律带时区；按天统计、排期用沙特日期。
- 编号里没有年份，推断用 `qima_hub.domain.codes.infer_year`。

### 1.8 日志和告警

- `ctx.log.info("中文说明", 字段=值)`，变化的值放字段里。不用 `print`。
- 一般不用主动发告警：抛对错误类型，主 Agent 会按规则告警。只有「这一步成功了但要提醒人」时用 `ctx.alert(...)`（如「封面没找到，用了视频画面」）。

### 1.9 配置

```python
from qima_hub.sdk import AgentSettings, agent_settings_config

class Settings(AgentSettings):
    model_config = agent_settings_config("platform_publisher")
    upload_timeout_seconds: int = 600     # .env 里写 QIMA_PLATFORM_PUBLISHER_UPLOAD_TIMEOUT_SECONDS
```

新配置写进 `backend/.env.example`，注明含义和默认值。密钥只放 `.env`。

### 1.10 浏览器自动化（Windows 子 Agent）

- `playwright` 只在 `run()` 里 import。
- 页面元素的定位（选择器）集中写在子 Agent 文件夹里的 `selectors.py`，平台改版时只改这一个文件。
- 每个关键操作前后都 `ctx.check_cancelled()`。
- 失败时截图存到 `ctx.work_dir`，路径放进错误的 `details`（会随日志带回服务器）。
- 不伪装真人、不绕过平台检测（R-50）。

### 1.11 大模型

```python
class Plan(BaseModel):
    video_codes: list[str]

plan = ctx.llm.structured(f"群消息：{text}\n可选的成片：{candidates}", Plan, system="只从可选的成片里挑")
unknown = set(plan.video_codes) - set(candidates)
if unknown:
    raise NeedsHuman(f"模型给出了不存在的成片：{unknown}")
```

- 一律 `structured()`，不要自己解析模型的自由文本。
- 拿到结果**对照真实数据核对**，对不上 `NeedsHuman`。
- 提示词写在子 Agent 文件夹里的 `prompts.py`，方便评审。

## 2. 业务接口（`api/business/`）

```python
router = APIRouter(prefix="/topics", tags=["热点选题池"])

class TopicView(BaseModel): ...

@router.get("", response_model=list[TopicView])
def list_topics(session: Session = Depends(db_session), _user: str = Depends(current_user)) -> list[TopicView]:
    ...
```

- 一个文件一组接口，文件里定义 `router`，自动挂到 `/api/biz/<prefix>`。参考 `trace.py`。
- 必须 `Depends(current_user)`（登录才能访问）；返回值必须是 Pydantic 模型（前端类型据此生成）。
- 要启动流程：`runtime.engine.start_run(...)`（`Depends(get_runtime)`）；要发信号：`runtime.engine.signal_by_key(...)`。不要在接口里直接干流程该干的活。
- 接口变了：前端运行 `npm run gen:api`。

## 3. 测试

- 子 Agent 的测试放在自己文件夹的 `tests/`；业务接口的测试放 `backend/tests/business/`。
- 覆盖：正常、预览模式、每一种会抛的错误、边界数据（空列表、缺字段、跨年日期）。
- 不连真实服务：飞书、平台、大模型一律用假数据（`FakeContext`、`FakeLLM`、`httpx.MockTransport`）；数据库用 `make_test_session()`。
- 旧系统有对应测试的，把用例搬过来（行为一致）。
- 测试名用中文说清在测什么。

## 4. 依赖

- 不擅自加依赖。确实需要：在 PR 里说明为什么、有没有替代、维护状况，架构组批准后由架构组加到 `pyproject.toml`。
- 只在 Windows 上用的库放进 `[project.optional-dependencies] windows`。
