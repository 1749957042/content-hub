# QIMA 内容工厂：AI 开发规则

这份文件是 Codex、Claude Code 等所有 AI 工具的共同规则（Claude Code 通过 `CLAUDE.md` 引用它）。
人类成员也请读一遍：这里写的就是团队的开发规范摘要，完整版在 `docs/`。

## 0. 语言

所有回复、注释、文档、提交说明一律用**简体中文**。代码标识符、命令、路径、报错原文保持原样。
**文件名、目录名一律用英文**（小写 + 下划线/短横线），中文文件名在 Windows 上会乱码。

## 1. 这是什么

QIMA 的短视频内容工厂：**热点 → 脚本 → 成片 → 发布 → 数据**。

- **主 Agent**（`backend/src/qima_hub/core/`）：按流程定义推动各步骤流转，统一处理重试、等人、核实、锁、告警。**它是冻结的，你不能改。**
- **子 Agent**（`backend/src/qima_hub/agents/<名字>/`）：每个负责流程里的一步（如「TikTok 发布」「每日采集」）。**团队的开发工作主要在这里。**
- **流程**（`backend/workflows/flows/*.yaml`）：哪一步调哪个子 Agent、结果走向哪里。由架构组维护。
- 后端 Python 3.12（uv 管理），前端 Vue 3 + TypeScript + Element Plus，数据库 PostgreSQL（本机开发用 SQLite）。

## 2. 三个区：先确认你要改的文件在哪个区

| 区 | 哪些地方 | 规则 |
| --- | --- | --- |
| 🔴 冻结区 | `core/`、`sdk/`、`api/platform/`、`cli.py`、`settings.py`、`frontend/src/platform/`、`guard/`、`scripts/`、`.github/`、`.githooks/`、测试里的 `core/ api/ architecture/` | **不能改**。会被 AI 钩子、git 钩子、CI 三道拦下 |
| 🟡 评审区 | `domain/`、`integrations/`、`workflows/`、`migrations/versions/`、`frontend/src/router/`、`frontend/src/api/`、`deploy/`、`docs/` 里的规范、本文件 | 可以改，但 PR 必须架构组批准，PR 里写清原因 |
| 🟢 自由区 | 你负责的 `agents/<名字>/`、`api/business/`、`frontend/src/features/<名字>/` | 正常开发，同事评审 |

查某个文件属于哪个区：`uv run scripts/guard.py zone 文件路径`（完整规则在 `guard/zones.toml`）。

**需求必须改冻结区时：停下来，不要想办法绕过。** 用 `change-request` 技能写变更申请（`docs/change-requests/`），交给架构组。

## 3. 红线（任何情况下都不能做）

1. 不改冻结区；不跑 `scripts/guard.py lock`；不设 `QIMA_ALLOW_FROZEN`；不用 `--no-verify` 跳过检查；不改检查规则让检查通过。
2. 不读、不改、不打印 `.env` 和任何密钥；不把密钥写进代码、日志、文档、提交。新配置项写进 `backend/.env.example`。
3. 本机开发和测试**不真的发布、不写正式飞书表、不发正式群消息**。真实执行需要人明确同意（`agent run --real` 会要求人确认）。
4. 不做伪装真人、绕过平台检测、隐藏账号关联的事；不替人输入密码、验证码，不替人接受条款。遇到就抛 `NeedsHuman`。
5. 不推翻人工确认过的数据（帖子匹配 `confirmed=True` 的记录程序永远不改）。
6. 子 Agent 之间不互相 import；子 Agent 不 import `qima_hub.core`，只用 `qima_hub.sdk`、`qima_hub.domain`、`qima_hub.integrations`。
7. 不擅自加依赖（Python 包、npm 包）。需要就在 PR 里说明，架构组批准。
8. 不改 `base/`（移交资料，只读参考）。要用旧代码，复制到你的子 Agent 里改。
9. 不确定的事不要猜：业务规则以 `docs/business/rules.md` 为准，规则没写的问人。

## 4. 干活的标准流程

1. **读**：要改哪个目录，先读那个目录的 `AGENTS.md`（`backend/src/qima_hub/agents/AGENTS.md`、`backend/workflows/AGENTS.md`、`frontend/AGENTS.md`）。涉及业务的，读 `docs/business/rules.md` 里相关的条目。
2. **定范围**：一次只做一件事（一个子 Agent 或一个页面）。动手前说清楚要改哪些文件、属于哪个区。
3. **先写说明再写代码**：子 Agent 先改 `AGENT.md`（职责、输入输出、出错怎么办、业务规则），再改代码。
4. **写测试**：每个子 Agent 的 `tests/` 里覆盖正常、预览模式、每种出错。测试里不连真实的飞书、平台、大模型。
5. **检查**：在仓库根目录运行 `uv run scripts/check.py`，**全部通过**才算完成。没通过就改代码，不要改检查。
6. **提交**：提交说明格式 `类型(范围): 说明`，如 `feat(tiktok_publisher): 上传前核对封面`。

## 5. 常用命令

**AI 工具一律在仓库根目录启动。**

| 要做什么 | 命令（在哪个目录） |
| --- | --- |
| 第一次装环境 | `uv run scripts/setup.py`（根目录） |
| 本机启动后端（接口 + 主 Agent + 执行器） | `uv run qima-hub dev`（backend） |
| 本机启动前端 | `npm run dev`（frontend；Windows 上 npm 报错就用 `npm.cmd`） |
| 新建子 Agent | `uv run qima-hub agent new 英文名 --title 中文名 --owner 负责人`（backend） |
| 单独调试一个子 Agent（默认预览模式） | `uv run qima-hub agent run 名字 --input '{...}'`（backend） |
| 查看流程 | `uv run qima-hub flow show 流程名`（backend） |
| 后端测试 | `uv run pytest`（backend） |
| 全部检查（提交前必须通过） | `uv run scripts/check.py`（根目录） |
| 后端接口变了，更新前端类型 | `npm run gen:api`（frontend） |

## 6. 写代码的硬规则（检查会拦）

- 时间：不用 `datetime.now()`，用 `ctx.now()` / `now_utc()`；给人看的、按业务算的一律用沙特时间（`RIYADH`）。
- 日志：不用 `print`，用 `ctx.log.info("中文说明", 字段=值)`。
- 出错：不自己写重试循环，按情况抛 `Retryable` / `NotReady` / `NeedsHuman` / `Uncertain` / `PageChanged` / `Fatal`，主 Agent 统一处理。
- 有外部动作（发布、写飞书、发消息）的代码：`ctx.dry_run` 为真时只读不写；`side_effects = "external"`。
- 写数据库一律按编号 upsert，可以重复执行。
- Windows 专用的库（playwright、yt_dlp、cv2、rapidocr）只能在 `run()` 里面 import。
- 前端页面只用 `@/platform` 提供的 `api`、组件；不直接 `fetch`/`axios`；UI 组件只用 Element Plus。

## 7. 遇到这些情况，停下来问人

- 需要改冻结区、加依赖、改表结构、改流程 YAML。
- 业务规则没写、或者和 `docs/business/rules.md` 冲突。
- 要对正式账号、正式飞书、正式群做任何真实操作。
- 检查一直不过，且原因不在你改的文件里。

## 8. 文档在哪

`docs/README.md` 是导航。最常用的：架构 `docs/architecture/overview.md`，业务规则 `docs/business/rules.md`，子 Agent 任务清单 `docs/business/agents-backlog.md`，后端规范 `docs/standards/backend.md`。
