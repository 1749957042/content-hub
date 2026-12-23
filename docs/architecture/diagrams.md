# 架构图

> 所有图都在这一页，点图片可以打开 SVG 放大看。想在浏览器里一页看完：打开 `diagrams/index.html`。
> **ER 图和两张流程图是从代码自动生成的**（表定义、流程 YAML），和代码一致；其余是手写的。更新方法见第 6 节。

## 0. 从哪看起

| 想了解 | 先看 | 再深入 |
| --- | --- | --- |
| 系统由哪几部分组成、部署在哪 | 第 1 节 系统架构图 | `overview.md`、`deployment.md` |
| 代码怎么分、哪些能改 | 第 2 节 代码分层和三个区 | `../standards/README.md`、`../../guard/zones.toml` |
| 业务从热点到数据怎么串起来 | 第 3 节 业务流程全景 | `../business/requirements.md` |
| 流程、任务会经历哪些状态，出错怎么处理 | 第 4.1、4.2 节 | `main-agent.md` |
| 一条成片怎么发出去 | 第 4.3 节流程图、第 4.6 节时序图 | `../../backend/workflows/flows/video_pipeline.yaml` |
| 数据库有哪些表 | 第 5 节 ER 图 | `../../backend/src/qima_hub/domain/models.py`、`core/models.py` |
| 主 Agent 的代码 | — | `../../backend/src/qima_hub/core/engine.py`：流转和失败处理都在这一个文件 |
| 系统跑起来是什么样 | 本机 `uv run qima-hub dev` 后打开「流程」「流程运行」页面 | `../guides/getting-started.md` |

## 1. 系统架构图

[![系统架构图](diagrams/01-system.png)](diagrams/01-system.svg)

- **服务器**跑三个进程：接口（页面和执行器的入口）、主 Agent（流转、定时、巡检、告警，只开一个）、服务器执行器（跑不需要浏览器的子 Agent）。数据库在服务器上。
- **办公室 Windows** 只跑执行器：主动通过 HTTPS 领任务，用比特浏览器操作平台，结果交回服务器。可以加第二台。
- **飞书**是人填配置、看结果、发指令、收告警的地方。

## 2. 代码分层和三个区

[![代码分层和三个区](diagrams/02-layers.png)](diagrams/02-layers.svg)

- 主 Agent 不 import 任何子 Agent，运行时按文件夹自动发现；子 Agent 只能用 `sdk/`、`domain/`、`integrations/`。这些规则有测试把关（`backend/tests/architecture/`）。
- 新增子 Agent、业务接口、业务页面都不用改公共文件，多人同时开发不会互相冲突。

## 3. 业务流程全景

[![业务流程全景](diagrams/03-flows.png)](diagrams/03-flows.svg)

10 个流程都在 `backend/workflows/flows/`，现在都还没启用，等对应的子 Agent 写好、测试通过后再逐个启用（任务清单见 `../business/agents-backlog.md`）。

## 4. 状态流转

### 4.1 流程实例

[![流程实例状态](diagrams/04-run-states.png)](diagrams/04-run-states.svg)

「失败」的常见原因：走到 `fail`；某一步重试用完且没写 `on_failure`；输入不符合子 Agent 的要求；回环超过 `max_visits`；等待超时。失败后人可以在停住的那一步点「重试」，流程从那里继续。

### 4.2 任务

[![任务状态](diagrams/05-job-states.png)](diagrams/05-job-states.svg)

子 Agent 的结果决定任务怎么变，这套规则对所有子 Agent 都一样：

| 子 Agent 抛出 / 发生了什么 | 任务变成 | 接下来 |
| --- | --- | --- |
| 正常返回 | 成功 | 流程按结果分支往下走 |
| `Retryable`、`PageChanged` | 排队中（次数加一） | 退避后重试；次数用完就失败。`PageChanged` 连续 2 次卡在同一步，这个子 Agent 被自动暂停 |
| `NotReady` | 排队中（次数不变） | 稍后再查；超过最长等待就失败 |
| `NeedsHuman` | 等人处理 | 告警；人处理好后点「重试」 |
| `Uncertain`；有外部动作的子 Agent 崩溃、超时 | 结果不确定 | 有核实步骤就转去核实，没有就等人处理。**绝不直接重发** |
| 执行器失联（心跳超时） | 没有外部动作：排队中；有外部动作：结果不确定 | 有外部动作的先等 15 分钟宽限期，期间执行器回来就照常继续，到期才转去核实 |
| `Fatal` | 失败 | 有 `on_failure` 就转过去，没有就流程失败 |

### 4.3 成片发布流程（video_pipeline）

[![成片发布流程](diagrams/06-flow-video-pipeline.png)](diagrams/06-flow-video-pipeline.svg)

- 「上传」和「核实」都占用同一账号、同一窗口的锁，跨电脑也不会同时操作同一个账号。
- 上传结果不确定时转去核实；核实没找到才重新上传，最多进入「上传」3 次（对应业务规则 R-33）。
- 页面「流程」里能看到所有流程的这种图，和 YAML 实时一致。

### 4.4 每日数据流程（daily_data）

[![每日数据流程](diagrams/07-flow-daily-data.png)](diagrams/07-flow-daily-data.svg)

「逐项采集」每个账号一个任务，失败的单独重试（当天补采）；部分失败流程也继续往下走，最后由对账步骤报出漏采的账号（A2）。

### 4.5 成片状态（飞书「成片发布表」里的状态）

[![成片状态](diagrams/08-video-status.png)](diagrams/08-video-status.svg)

| 状态 | 怎么来的 |
| --- | --- |
| 等待成片 | ③ 脚本入库时，为每个发布账号建一条 |
| 已排期 | ⑪ 排好计划发布时间 |
| 发布中 | 流程正在「上传」「核实」这两步 |
| 已定时、已发布 | ⑭ 记录发布结果；定时时间过了，由 ⑦ 帖子匹配或 ⑳ 链接回填改成已发布 |
| 发布失败 | 流程失败 |
| 作废 | 脚本作废，或流程被取消 |
| 历史待匹配 | 系统上线前的旧成片，一次性导入 |

**「发布中」「发布失败」不存进 `videos` 表**：主 Agent 只管流转、不写业务表，所以过程状态以流程运行记录为准，业务表只存业务事实。推送飞书时（㉑）把两边合起来显示，不会出现两份状态对不上。

### 4.6 发布时序图

[![发布时序图](diagrams/09-publish-sequence.png)](diagrams/09-publish-sequence.svg)

图里简化成「主 Agent 派任务给服务器执行器」；实际上服务器执行器和 Windows 执行器一样，都是自己来领任务。

## 5. 数据库 ER 图

业务表的字段说明来自代码里每个字段的 `doc=`，改表结构时一起写好，图就会跟着更新。主 Agent 的表在冻结区，代码里不加 `doc=`，图里只显示字段名、类型和中文表名（登记在 `tools/render_diagrams.py` 的 `CORE_TITLES` 里）。

### 5.1 业务表

[![业务表 ER 图](diagrams/10-er-business.png)](diagrams/10-er-business.svg)

| 表 | 一行是什么 | 主键 / 唯一 | 谁写 |
| --- | --- | --- | --- |
| `anchors` 主播 | 一位主播 | 主播代号 | ① 飞书同步，以飞书为准 |
| `accounts` 账号 | 一个平台账号 | 账号编号 | ① |
| `publish_rules` 发布规则 | 一个发布分组 | 分组名 | ① |
| `scripts` 脚本 | 一篇脚本 | 脚本编号 | ③ 脚本入库 |
| `videos` 成片 | 一条成片在一个账号上的一次发布 | 成片编号 | ③ 新建；⑨ ⑪ ⑭ ⑳ 更新 |
| `posts` 帖子 | 平台上采到的一条帖子 | 自增 ID；平台 + 帖子 ID 唯一 | ⑥ 入库，⑦ 匹配 |
| `post_metrics_daily` 帖子每日数据 | 一条帖子一天的数据 | 平台 + 帖子 ID + 日期 | ⑥ |
| `account_metrics_daily` 账号每日数据 | 一个账号一天的数据 | 账号编号 + 日期 | ⑥ |

编号 ①–㉖ 对应 `../business/agents-backlog.md` 里的子 Agent。

### 5.2 主 Agent 的表

[![主 Agent 表 ER 图](diagrams/11-er-core.png)](diagrams/11-er-core.svg)

| 表 | 一行是什么 | 主键 / 唯一 |
| --- | --- | --- |
| `core_flow_runs` 流程实例 | 一条业务走一遍流程 | ID；流程 + 业务编号唯一（同一编号只启动一次） |
| `core_jobs` 任务 | 一次子 Agent 调用或一个等待点 | ID；流程实例 + 步骤 + 第几轮 + 项唯一 |
| `core_resource_locks` 资源锁 | 一个被占用的账号、窗口或并发名额 | 资源名 |
| `core_workers` 执行器 | 一台执行器 | 执行器名 |
| `core_run_events` 流水账 | 一次流转、重试、人工操作 | 自增 ID |
| `core_alerts` 告警 | 一件要告诉人的事 | 自增 ID；同一件事未处理的只有一条 |
| `core_agent_states` 子 Agent 状态 | 一个子 Agent 的暂停和熔断计数 | 子 Agent 名 |

### 5.3 设计要点

1. **编号做主键，写入一律 upsert**：同一个任务跑两遍，数据不会多出来。
2. **业务表之间按编号关联，不加外键约束**（图里的虚线）：数据来自飞书和平台，先后不一定一致（比如账号先填了、主播后补），加外键会让整次同步失败；对不上的由对账步骤报出来。唯一的真外键是「任务 → 流程实例」（实线）。
3. **时间一律存 UTC**（带时区），显示和按天统计用沙特时间。
4. **每日数据是快照表**，一天一行、不覆盖，能画增长曲线（A5）。
5. **人工确认的匹配**（`posts.confirmed`）程序永远不改（R-53）。
6. 主 Agent 的表以 `core_` 开头，属于冻结区；业务表改结构要走迁移文件和架构组评审。

## 6. 更新这些图

```bash
uv run --project backend python docs/architecture/tools/render_diagrams.py            # 在仓库根目录运行：更新源文件并渲染图片
uv run --project backend python docs/architecture/tools/render_diagrams.py --source   # 只更新源文件（不需要 Node 和浏览器）
```

- 渲染需要 Node.js 和本机的 Edge 或 Chrome（自动查找，不另外下载浏览器）。
- 手写的图改 `diagrams/src/` 里对应的 `.mmd` 文件；ER 图和流程图不要手改，改代码后重新生成。
- 也可以把 `.mmd` 的内容贴到 https://mermaid.live 在线预览。
