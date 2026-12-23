# 开发规范

> 读者：所有写代码的人（包括让 AI 写代码的人）。这里是规范的入口和总则，细则分在几个文件里。
> AI 工具读的是仓库根目录的 `AGENTS.md`（摘要）。两边冲突时以这里为准，并通知架构组修正。

| 文件 | 内容 |
| --- | --- |
| `README.md`（本文） | 总则、分区、谁能改什么 |
| `backend.md` | Python 后端、子 Agent、业务接口、数据库 |
| `frontend.md` | Vue 前端、业务页面 |
| `git-workflow.md` | 分支、提交、PR、评审、发布 |
| `ai-collaboration.md` | 用 Claude Code / Codex 开发时怎么做、不能做什么 |

## 1. 总则

1. **一次只做一件事**：一个 PR 只改一个子 Agent 或一个页面。
2. **先写说明再写代码**：子 Agent 先写 `AGENT.md`，页面先说清楚给谁用、看什么数据。
3. **检查全部通过才算完成**：`uv run scripts/check.py`。没通过就改代码，**不改检查规则**。
4. **不确定就问**：业务规则以 `docs/business/rules.md` 为准，规则没写的问业务负责人，不要猜。
5. **外部动作要小心**：发布、写飞书、发群消息、删数据，开发测试一律预览模式；真实执行要人确认。
6. **中文**：注释、文档、提交说明、界面文字用简体中文；文件名、目录名、代码标识符用英文。

## 2. 三个区

整个仓库分成三个区（规则文件 `guard/zones.toml`，查某个文件：`uv run scripts/guard.py zone 路径`）：

| 区 | 是什么 | 谁能改 | 怎么保证 |
| --- | --- | --- | --- |
| 🔴 冻结区 | 主 Agent、SDK、平台接口和页面、检查规则、守护脚本、CI | 只有架构组 | AI 钩子拦截 → git 提交钩子拦截 → CI 指纹校验 → CODEOWNERS 审批 → 线上启动校验 |
| 🟡 评审区 | 业务表结构、编号规则、外部服务封装、流程定义、部署脚本、规范文档 | 任何人提 PR，**架构组批准** | CODEOWNERS |
| 🟢 自由区 | 子 Agent、业务接口、业务页面 | 负责人，同事评审 | 架构测试（边界、结构）、代码检查 |

为什么这样分：主 Agent 是所有流程的地基，出错影响全部业务，必须稳定；评审区的东西被多个子 Agent 共用（表结构、编号），改了会连锁影响；自由区的东西互相隔离，改坏了只影响自己。

## 3. 代码放在哪

| 要做的事 | 放在哪 | 区 |
| --- | --- | --- |
| 流程里新的一步 | `backend/src/qima_hub/agents/<名字>/`（`uv run qima-hub agent new`） | 🟢 |
| 页面要的数据接口 | `backend/src/qima_hub/api/business/<名字>.py` | 🟢 |
| 新页面 | `frontend/src/features/<名字>/` | 🟢 |
| 新的业务表、加字段 | `backend/src/qima_hub/domain/models.py` + 迁移文件 | 🟡 |
| 新的外部服务（如付费数据接口） | `backend/src/qima_hub/integrations/<名字>.py` | 🟡 |
| 把子 Agent 接进流程、改定时 | `backend/workflows/` | 🟡 |
| 新配置项 | 子 Agent 自己的 `Settings` + `backend/.env.example` | 🟢 |
| 改主 Agent | 写变更申请 `docs/change-requests/` | 🔴 |

## 4. 命名

| 东西 | 规则 | 例子 |
| --- | --- | --- |
| 文件、目录 | 英文小写，下划线或短横线 | `tiktok_publisher/`、`agents-backlog.md` |
| 子 Agent 名 | 英文小写加下划线，名词或「动作+er」，和文件夹同名 | `platform_publisher`、`post_matcher` |
| 流程名、步骤名、结果名 | 英文小写加下划线；**不用 yes / no / on / off** | `video_pipeline`、`await_video`、`not_found` |
| Python 类 | 大驼峰 | `PlatformPublisher` |
| 函数、变量 | 小写加下划线，看名字就知道干什么 | `parse_tab_name`，不要 `func1`、`data2` |
| Vue 组件文件 | 大驼峰，页面以 `Page` 结尾 | `TopicPoolPage.vue` |
| 测试函数 | `test_` 加中文说明 | `test_没登录时要人处理` |

## 5. 质量底线（检查会拦）

- 后端：ruff 格式和规则、mypy 类型、pytest 全部通过；子 Agent 有 `AGENT.md` 和测试；不越界 import。
- 前端：ESLint、vue-tsc 类型、vitest 全部通过。
- 仓库：冻结区没被改；文件都是 UTF-8、没有乱码；`.agents` 和 `.claude` 的技能一致。
- 提交说明格式正确（git 钩子检查）。
