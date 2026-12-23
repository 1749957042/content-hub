# QIMA 内容工厂（qima-content-hub）

把「热点 → 脚本 → 成片 → 发布 → 数据」做成一套稳定的系统：**主 Agent** 按流程推动各步骤流转，**子 Agent** 负责每一步具体的活，出错按统一规则重试、等人、核实、告警。

```mermaid
flowchart LR
  A[热点选题] --> B[写稿定稿] --> C[脚本入库] --> D[成片] --> E[发布] --> F[每日数据] --> G[复盘]
  G -.改进写稿规则.-> B
```

## 快速开始

```bash
uv run scripts/setup.py                 # 第一次：装依赖、建数据库、启用提交检查
cd backend && uv run qima-hub dev       # 后端：接口 + 主 Agent + 执行器
cd frontend && npm run dev              # 前端：http://localhost:5173
```

详细步骤见 [docs/guides/getting-started.md](docs/guides/getting-started.md)。

## 目录

| 目录 | 是什么 |
| --- | --- |
| `backend/` | Python 后端：主 Agent（`core/`）、子 Agent（`agents/`）、接口、流程定义（`workflows/`） |
| `frontend/` | Vue 前端：平台页面（`src/platform/`）、业务页面（`src/features/`） |
| `docs/` | 架构、业务规则、开发规范、上手指南（入口 [docs/README.md](docs/README.md)） |
| `deploy/` | 服务器和 Windows 执行器的部署脚本 |
| `guard/`、`scripts/` | 分区规则、冻结区指纹、检查和守护脚本 |
| `AGENTS.md`、`CLAUDE.md`、`.agents/`、`.claude/`、`.codex/` | AI 工具（Codex、Claude Code）的规则、技能、钩子 |

## 开发规则（摘要）

- 🔴 **冻结区**（主 Agent、平台、规则）不能改；🟡 **评审区**（表结构、流程、外部服务）要架构组批准；🟢 **自由区**（自己的子 Agent、页面）正常开发。
- 提交前 `uv run scripts/check.py` 必须全部通过。
- 完整规则见 [AGENTS.md](AGENTS.md) 和 [docs/standards/](docs/standards/README.md)。

## 技术栈

Python 3.12 · FastAPI · SQLAlchemy · PostgreSQL（本机 SQLite）· Vue 3 · TypeScript · Element Plus · uv · 飞书告警
