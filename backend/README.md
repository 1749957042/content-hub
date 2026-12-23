# 后端（qima-hub）

Python 3.12，用 [uv](https://docs.astral.sh/uv/) 管理。所有命令都在 `backend/` 目录下运行。

```bash
uv sync                      # 安装依赖（第一次、或 pyproject.toml 变了之后）
uv run qima-hub dev          # 本机启动：接口 + 主 Agent + 执行器
uv run pytest                # 跑测试
uv run qima-hub --help       # 全部命令
```

| 目录 | 是什么 | 能不能改 |
| --- | --- | --- |
| `src/qima_hub/core/` | 主 Agent：流转、队列、重试、锁、告警、日志 | 🔴 冻结区，不能改 |
| `src/qima_hub/sdk/` | 写子 Agent 唯一能 import 的入口 | 🔴 冻结区 |
| `src/qima_hub/api/platform/` | 平台接口 | 🔴 冻结区 |
| `src/qima_hub/agents/<名字>/` | 子 Agent，一个文件夹一个 | 🟢 自己负责的那个 |
| `src/qima_hub/api/business/` | 业务接口 | 🟢 |
| `src/qima_hub/domain/` | 编号规则、业务数据表 | 🟡 评审区，要架构组批准 |
| `src/qima_hub/integrations/` | 飞书、大模型等外部服务封装 | 🟡 评审区 |
| `workflows/` | 流程定义、定时任务 | 🟡 评审区 |
| `migrations/` | 数据库迁移 | 🟡 评审区 |

详细说明见仓库根目录的 `docs/`：架构看 `docs/architecture/overview.md`，写子 Agent 看 `src/qima_hub/agents/AGENTS.md`。
