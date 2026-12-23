---
name: new-agent
description: 新建或修改一个子 Agent（流程里的一步，比如 TikTok 发布、每日采集、脚本入库）时使用。覆盖：确认任务清单、用脚手架生成、先写 AGENT.md、实现 run()、选对错误类型、写测试、自检提交。
---

# 新建 / 修改子 Agent

## 1. 先确认要做的是什么

1. 打开 `docs/business/agents-backlog.md`，找到这个子 Agent 的条目：职责、输入输出、要复用的旧代码、验收标准。**清单里没有的子 Agent 不要自己发明**，先问负责人。
2. 打开 `docs/business/rules.md`，把和它相关的业务规则（R-xx 编号）列出来。
3. 读 `backend/src/qima_hub/agents/AGENTS.md`（写法和必须遵守的规则）。

## 2. 生成骨架（新建时）

```bash
cd backend
uv run qima-hub agent new 英文名 --title "中文名" --owner 负责人 --runs-on server|windows --side-effects none|internal|external
```

- 要用比特浏览器的 → `--runs-on windows`；其余 → `server`
- 会发布、写飞书、发消息的 → `--side-effects external`；只写自己数据库的 → `internal`；只读只算的 → `none`

## 3. 先写 AGENT.md，再写代码

在 `AGENT.md` 写清：职责（做什么、不做什么）、输入、输出和结果分支、每种出错抛什么、遵守的业务规则编号、复用的旧代码位置。写完给负责人看一眼再写代码。

## 4. 实现 run()

- 输入输出用 Pydantic 模型，字段有中文 `description`。
- 出错按表抛（不要写重试循环、不要 `except Exception: pass`）：
  - 确定没产生外部动作的临时问题 → `Retryable`
  - 条件没满足、过会儿再查 → `NotReady(retry_after_seconds=...)`
  - 没登录 / 验证码 / 封号 → `NeedsHuman`
  - 已经点了发布但没确认 → `Uncertain`（主 Agent 会转核实，绝不重发）
  - 找不到页面元素 → `PageChanged(page_step="哪一步")`
  - 配置、数据错误 → `Fatal`
- `ctx.dry_run` 为真时：只读、只算，**不产生任何外部动作**，返回「预览：会做什么」。
- 旧代码要复用：用 `port-legacy` 技能。

## 5. 写测试（`tests/test_agent.py`）

至少：正常一条、预览模式一条、每种会抛的错误各一条。用 `FakeContext`、`FakeLLM`、`make_test_session()`，不连真实服务。测试函数名用中文写清在测什么：`def test_没登录时要人处理()`。

## 6. 自检

```bash
cd backend && uv run qima-hub agent run 英文名 --input '{...}'   # 预览模式跑一次，看输出
cd .. && uv run scripts/check.py                                   # 全部通过
```

然后用 `ready-to-commit` 技能提交。要接进流程的，在 PR 里说明接在哪个流程的哪一步，由架构组改流程 YAML。
