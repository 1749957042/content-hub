# 架构总览

> 读者：架构组、运营团队全体成员。读完应该知道：系统由哪几部分组成、一条内容怎么流转、数据放在哪、你的代码该写在哪。
>
> **所有图集中在 `diagrams.md`**：系统架构图、代码分层、业务流程全景、状态流转图、发布时序图、数据库 ER 图。

## 1. 一句话

**主 Agent（确定性的流程编排器）+ 子 Agent（每一步的执行者）+ 执行器（服务器 / 办公室 Windows）**。数据库在服务器上；飞书是人填配置、看结果的界面；告警发到飞书群。

## 2. 全景

```mermaid
flowchart LR
  subgraph People[人]
    OP[运营同学]
    GROUP[飞书群：内容审核群 / 告警群]
    BITABLE[飞书多维表格<br/>主播、账号、发布规则]
  end

  subgraph Server[服务器 45.78.79.8]
    NGINX[nginx + 工作台统一登录<br/>hub.qima.win]
    API[qima-hub-api<br/>接口和页面]
    ENGINE[qima-hub-engine<br/>主 Agent：定时、巡检、超时、告警]
    SWORKER[qima-hub-worker<br/>服务器执行器]
    DB[(PostgreSQL)]
    BOT[飞书机器人]
  end

  subgraph Office[办公室 Windows]
    WWORKER[Windows 执行器]
    BIT[比特浏览器<br/>一个账号一个窗口]
  end

  PLATFORM[TikTok / Instagram]

  OP --> NGINX --> API --> DB
  ENGINE --> DB
  SWORKER --> DB
  SWORKER <-->|同步| BITABLE
  BOT -->|群里说「发布」| API
  WWORKER -->|HTTPS 领任务、交结果| NGINX
  WWORKER --> BIT --> PLATFORM
  ENGINE -->|告警| GROUP
  WWORKER -.->|服务器连不上时直接告警| GROUP
```

| 部分 | 在哪跑 | 做什么 | 谁改 |
| --- | --- | --- | --- |
| 主 Agent（engine） | 服务器，只开一个 | 按流程推动各步骤、定时启动流程、处理超时失联、巡检、发告警 | 架构组（冻结区） |
| 接口（api） | 服务器 | 页面和执行器的入口；平台接口 + 业务接口 | 平台部分架构组；业务接口团队 |
| 执行器（worker） | 服务器一个、Windows 一台或多台 | 领任务，在独立子进程里跑子 Agent，回报结果 | 架构组（冻结区） |
| 子 Agent | 由执行器加载 | 流程里具体的一步：发布、采集、匹配…… | **团队**（自由区） |
| 流程定义 | `backend/workflows/` | 哪一步调哪个子 Agent、结果走向哪 | 架构组（评审区） |
| 前端 | 浏览器 | 平台页面（状态、流程运行、子 Agent、告警）+ 业务页面 | 平台部分架构组；业务页面团队 |

## 3. 业务流程：热点 → 脚本 → 成片 → 发布 → 数据

```mermaid
flowchart LR
  T[热点监控<br/>topic_pipeline] --> S[写稿、定稿<br/>topic_pipeline]
  S --> I[脚本入库<br/>script_intake]
  I -->|每个脚本 × 账号<br/>启动一条| V
  subgraph V[成片发布 video_pipeline（一条成片一个实例）]
    direction LR
    W[等成片<br/>人工剪辑 / 数字人] --> A[等审核群说「发布」] --> P[排期、拼发布文字] --> U[上传并定时<br/>Windows] --> C[后台核实<br/>Windows] --> L[到点后回填链接]
  end
  V --> D[每日数据 daily_data<br/>采集 → 匹配 → 快照 → 对账]
  D --> R[复盘 → 改进写稿规则]
  R -.-> S
```

| 流程 | 业务编号（business_key） | 怎么启动 | 对应需求 |
| --- | --- | --- | --- |
| `topic_pipeline` 热点到脚本 | 选题编号 | 每小时（8–18 点）；属于脚本工作流团队 | 流程图第 0 段 |
| `script_intake` 脚本入库 | `script_intake-日期-时间` | 每 30 分钟 | A1、A9 |
| `video_pipeline` 成片发布 | 成片编号 `AB-1210-01-TK26` | 脚本入库后自动启动 | A4、A6、A7、A8 |
| `daily_data` 每日数据 | `daily_data-日期-0100` | 每天沙特 01:00 | A2、A3、A5 |
| `config_sync` 配置同步 | 时间点 | 每 10 分钟 | A9 |
| `login_inspection` 登录巡检 | 日期 | 每天 11:00 | A7 |
| `link_backfill` 链接回填 | 日期 | 每天 09:00、15:00 | A4 |

每个流程的步骤和子 Agent 见 `backend/workflows/flows/`，子 Agent 的任务清单见 `docs/business/agents-backlog.md`，需求对应关系见 `docs/business/requirements.md`。

## 4. 核心概念

| 概念 | 说明 | 例子 |
| --- | --- | --- |
| 流程（flow） | 一串步骤和走向，写在 YAML 里 | `video_pipeline` |
| 流程实例（run） | 某条业务走一遍流程 | 成片 `AB-1210-01-TK26` 的发布过程 |
| 业务编号（business_key） | 流程实例的唯一标识。**同一个流程 + 同一个编号只会启动一次** | 成片编号、日期 |
| 步骤（step） | 流程里的一环：调子 Agent（agent）、逐项调（map）、等人（wait） | 上传、核实、等审核 |
| 任务（job） | 一次子 Agent 调用；map 步骤每一项一个任务 | 「在 TK26 上上传这条成片」 |
| 子 Agent | 干具体活的代码，一个文件夹一个 | `tiktok_publisher` |
| 执行器（worker） | 领任务、跑子 Agent 的进程 | `win-office-1` |
| 结果分支（outcome） | 子 Agent 返回的结果，决定下一步走哪 | `found` / `not_found` |

一个任务的一生：

```mermaid
stateDiagram-v2
  [*] --> 排队中
  排队中 --> 执行中: 执行器领走
  执行中 --> 成功: 子 Agent 正常返回
  执行中 --> 排队中: Retryable（退避后重试）/ NotReady（稍后再查）
  执行中 --> 等人处理: NeedsHuman
  执行中 --> 结果不确定: Uncertain / 有外部动作时崩溃或失联
  结果不确定 --> [*]: 转到核实步骤（绝不直接重发）
  执行中 --> 失败: Fatal / 重试次数用完
  等人处理 --> 排队中: 人在页面上点「重试」
  成功 --> [*]
  失败 --> [*]
```

## 5. 为什么主 Agent 不用大模型

主 Agent 是**确定性的代码**：同样的输入永远走同样的路，每一步都有记录。原因：

1. **发布不能出错**：发重、发错账号、用错标题都是真实损失。大模型做调度不可预测、不可复现。
2. **可查**：任何一条成片走了哪些步骤、谁点了什么、为什么失败，都在流水账里。
3. **成本和稳定**：一天几百条任务，不值得每一步都调模型；模型服务出问题不能拖垮发布。

大模型用在**子 Agent 内部**有边界的地方：补阿语标题、理解群里的发布指令、写稿、数据问答。规则是「模型只给建议，程序对照真实数据核对后才执行」（沿用旧系统的做法）。详见 `docs/decisions/0002-deterministic-main-agent.md`。

## 6. 数据放在哪

| 数据 | 以谁为准 | 同步方向 | 为什么 |
| --- | --- | --- | --- |
| 主播、账号、发布规则、平台配置 | **飞书** | 飞书 → 数据库，每 10 分钟 | 运营同学习惯在飞书改，新主播不用改代码（A9） |
| 脚本、成片、帖子、每日数据 | **数据库** | 数据库 → 飞书 | 程序产生的数据要可靠、要留历史（A5），飞书只给人看 |
| 流程实例、任务、告警、执行器 | 数据库 | 不同步 | 只在内容工厂页面看 |

- 每张业务表都以编号为主键（`backend/src/qima_hub/domain/models.py`），写入一律 upsert，重复执行没有副作用。
- **飞书表名、列名是和脚本工作流团队的约定**，改之前先通知对方（`docs/business/interfaces.md`）。
- 人工确认过的帖子匹配（`posts.confirmed = true`）程序永远不改。

## 7. 部署

| 进程 | 机器 | 内存估计 | 说明 |
| --- | --- | --- | --- |
| PostgreSQL | 服务器 | 150–300 MB | 每天自动备份 |
| `qima-hub-api` | 服务器 | ~120 MB | 只监听 127.0.0.1，nginx 转发 |
| `qima-hub-engine` | 服务器 | ~100 MB | 只能开一个（有锁保证） |
| `qima-hub-worker` | 服务器 | ~100 MB + 任务子进程 | 跑 `runs_on: server` 的子 Agent |
| Windows 执行器 | 办公室电脑 | 视浏览器而定 | 跑 `runs_on: windows` 的子 Agent |

服务器现在 3.9 GB 内存已用 2.7 GB，加上这套约 0.6 GB，**建议升级到 8 GB**。部署细节见 `docs/architecture/deployment.md`。

## 8. 稳定性：几道保险（详见 `docs/architecture/reliability.md`）

| 风险 | 保险 |
| --- | --- |
| 同一条成片发两次 | ① 同一编号的流程只启动一次 ② 同一账号、同一窗口跨电脑加锁 ③ 结果不确定时只核实不重发 ④ 「核实 → 重发」回环有次数上限 |
| 办公室断网 | 结果存本机待发箱，联网补发；服务器等 15 分钟宽限期，等不到才转核实 |
| 平台改版 | 同一步连续失败自动暂停该子 Agent，发严重告警，修好后一键恢复 |
| 某个子 Agent 写坏了 | 只影响它自己：加载失败会标红，其它照常运行；每个任务在独立子进程里跑，超时强制停止 |
| 主 Agent 挂了 | systemd 自动重启 + 失败时发飞书；接口进程盯着主 Agent 心跳 |
| 服务器挂了 | Windows 执行器连不上服务器 10 分钟，直接发飞书告警 |
| 有人在线上直接改代码 | 启动时校验冻结区指纹；执行器版本和服务器不一致就告警 |
| 采集漏账号 | 每个账号一个任务，失败单独重试，最后对账，采到率不到 98% 告警（A2） |

## 9. 技术选型

| 方面 | 选择 | 理由 |
| --- | --- | --- |
| 后端语言 | **Python 3.12** | 旧代码（发布、采集、匹配）全是 Python，可以直接迁移；Playwright、yt-dlp、OCR 生态在 Python；AI 工具写 Python 最稳。Rust 对没有开发经验的团队门槛太高，且浏览器自动化生态弱（见 ADR 0001） |
| 接口 | FastAPI + Pydantic | 自动生成接口文档和前端类型，输入输出自动校验 |
| 数据库 | PostgreSQL（服务器）/ SQLite（本机） | 本机零安装；任务队列用 PostgreSQL 行锁实现，不用再装 Redis |
| 任务调度 | 自研轻量队列（在主 Agent 里） | Celery 不支持 Windows、Temporal 太重；我们需要「跨电脑锁、宽限期、核实」这些业务语义（见 ADR 0004） |
| 前端 | Vue 3 + TypeScript + Element Plus | 中文文档完善，AI 工具最熟悉；接口类型从后端自动生成，前后端对不上会直接报错 |
| 依赖管理 | uv（Python）、npm（前端） | 一条命令装好，Windows / Mac / Linux 一样 |
| 日志 | structlog（控制台人看，文件 JSON） | 每条日志自动带流程、步骤、编号 |
| 告警 | 飞书群自定义机器人 | 已在用，接入简单 |

## 10. 目录

```
qima-content-hub/
├─ AGENTS.md / CLAUDE.md      AI 工具规则（Codex、Claude Code 共用一份）
├─ backend/
│   ├─ src/qima_hub/
│   │   ├─ core/              🔴 主 Agent
│   │   ├─ sdk/               🔴 写子 Agent 唯一能 import 的入口
│   │   ├─ agents/<名字>/     🟢 子 Agent，一个文件夹一个
│   │   ├─ domain/            🟡 编号规则、业务表
│   │   ├─ integrations/      🟡 飞书、大模型等外部服务
│   │   ├─ api/platform/      🔴 平台接口
│   │   └─ api/business/      🟢 业务接口
│   ├─ workflows/             🟡 流程定义、定时任务
│   ├─ migrations/            🟡 数据库迁移
│   └─ tests/                 🔴 主 Agent 和架构规则的测试
├─ frontend/
│   └─ src/
│       ├─ platform/          🔴 布局、接口客户端、公共组件、平台页面
│       └─ features/<名字>/   🟢 业务页面
├─ deploy/                    🟡 服务器、Windows 部署脚本
├─ docs/                      文档
├─ guard/                     🔴 分区规则、冻结区指纹
├─ scripts/                   🔴 检查、守护、初始化脚本
├─ .agents/skills/            AI 技能（同步到 .claude/skills/）
└─ base/                      移交资料（只读，不进仓库）
```

🔴 冻结区：不能改 🟡 评审区：架构组批准 🟢 自由区：自己负责的部分。规则见 `guard/zones.toml` 和 `docs/standards/README.md`。
