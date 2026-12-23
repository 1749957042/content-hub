# 文档导航

## 第一次来

1. `guides/getting-started.md`：在自己电脑上跑起来（30 分钟）
2. `../AGENTS.md`：开发规则摘要（AI 工具也读这个）
3. `architecture/diagrams.md`：**先看图**——系统架构图、状态流转图、数据库 ER 图（浏览器打开 `architecture/diagrams/index.html` 一页看完）
4. `architecture/overview.md`：系统长什么样
5. `business/rules.md`：业务规则（必须遵守）

## 按角色

| 我是 | 先读 |
| --- | --- |
| 刚接手的迪拜同事 | `guides/handover-to-dubai.md`（交接上手文档：30 分钟跑起来、开发第一个子 Agent） |
| 写子 Agent 的同学 | `business/agents-backlog.md`（认领任务）、`../backend/src/qima_hub/agents/AGENTS.md`、`standards/backend.md` |
| 做页面的同学 | `../frontend/AGENTS.md`、`standards/frontend.md` |
| 用 AI 工具写代码 | `standards/ai-collaboration.md` |
| 值班看告警 | `guides/runbook.md` |
| 架构组 | 全部，尤其 `architecture/`、`decisions/`、`architecture/deployment.md` |
| 业务负责人 | `business/requirements.md`（需求进度和待决定事项）、`business/rules.md` |

## 目录

| 目录 | 内容 | 谁维护 |
| --- | --- | --- |
| `architecture/` | 总览、主 Agent、稳定性和告警、部署 | 架构组 |
| `business/` | 需求对应、业务规则、子 Agent 任务清单、和其他团队的接口 | 架构组 + 业务负责人 |
| `standards/` | 开发规范：总则、后端、前端、协作、AI 工具 | 架构组 |
| `guides/` | 上手指南、告警处理手册、交接文档 | 架构组 |
| `decisions/` | 架构决策记录：为什么这样选 | 架构组 |
| `change-requests/` | 改冻结区 / 评审区的申请 | 任何人提交，架构组处理 |

文档用中文；文件名用英文。改 `architecture/`、`business/`、`standards/`、`decisions/` 需要架构组批准。
