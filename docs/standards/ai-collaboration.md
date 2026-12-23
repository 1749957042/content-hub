# 用 AI 工具开发（Claude Code / Codex）

> 团队主要靠 AI 工具写代码。这份文件说明：AI 工具会读哪些规则、怎么给它布置任务、怎么检查它的产出、哪些事它不能做。

## 1. 两种工具读的是同一套规则

| | Claude Code | Codex |
| --- | --- | --- |
| 项目规则 | `CLAUDE.md`（引用 `AGENTS.md`） | `AGENTS.md` |
| 子目录规则 | 子目录的 `CLAUDE.md`（引用同目录 `AGENTS.md`） | 子目录的 `AGENTS.md` |
| 技能 | `.claude/skills/` | `.agents/skills/` |
| 守护钩子 | `.claude/settings.json` | `.codex/hooks.json` |

- **规则只写一份**：`AGENTS.md`。`CLAUDE.md` 只是引用它。
- **技能只写一份**：`.agents/skills/`，改完运行 `uv run scripts/sync_ai_config.py` 同步到 `.claude/skills/`（检查会比对两边）。
- **钩子共用一个脚本**：`scripts/ai_guard.py`。两种工具都在改文件、执行命令前调用它，越界直接拦下。

Codex 第一次打开项目时要「信任」这个项目，并在 `/hooks` 里信任项目钩子，否则钩子不生效（钩子只是第一道防线，git 钩子和 CI 一样会拦）。

**一律在仓库根目录启动 Claude Code / Codex**（不要在 `backend/`、`frontend/` 里启动）：钩子和技能都按根目录找，在子目录启动可能找不到。

## 2. 防线

AI 工具不管怎么改，都要过这几关：

```mermaid
flowchart LR
  A[AI 改文件 / 执行命令] --> H{AI 钩子<br/>ai_guard.py}
  H -->|冻结区、.env、跳过检查| X[拦下，提示写变更申请]
  H -->|放行| C{提交<br/>git 钩子}
  C -->|改了冻结区、格式不对、说明不合规| X2[拦下]
  C -->|通过| P{PR<br/>CI}
  P -->|指纹、测试、类型、架构规则| X3[不能合并]
  P -->|通过| R{评审<br/>CODEOWNERS}
  R --> M[合并] --> D{上线}
  D -->|冻结区指纹不对| X4[严重告警]
```

## 3. 怎么布置任务

**好的任务描述**：

> 用 new-agent 技能实现 `post_matcher`（任务清单第 ⑦ 项）。只改 `backend/src/qima_hub/agents/post_matcher/`。
> 规则看 `docs/business/rules.md` 的 R-52、R-53。旧逻辑在 `base/.../qimaflow/data/match_posts.py`，用 port-legacy 技能迁移。
> 旧系统 `tests/test_match.py` 的用例要全部搬过来。完成后运行 `uv run scripts/check.py`。

要点：

1. **指明是哪个子 Agent / 页面**，范围只有一个文件夹。
2. **点名用哪个技能**（new-agent、new-page、port-legacy、debug-run）。
3. **点名业务规则编号**和旧代码位置。
4. **说清完成标准**：哪些测试、检查要通过。

**不好的任务描述**：「把发布做稳定一点」「优化一下代码」「采集有问题，修一下」——范围不清，AI 会到处改。

## 4. 怎么检查 AI 的产出

AI 说「完成了」之后，人要看这几样（不需要看懂每一行代码）：

1. **`git status`**：改动的文件是不是都在你指定的文件夹里？有没有动别的地方？
2. **`AGENT.md`**：职责、输入输出、出错处理读起来对不对？业务规则编号写了没有？
3. **测试名**：测试函数名是中文，读一遍，像不像验收标准？有没有漏掉的情况？
4. **预览运行**：`uv run qima-hub agent run 名字 --input '...'`，看输出是不是你预期的。
5. **检查**：`uv run scripts/check.py` 全部通过（自己跑一遍，不要只信 AI 说通过了）。

## 5. AI 不能做的事

完整列表在 `AGENTS.md` 第 3 节。最容易踩的：

- **改冻结区**、改检查规则、跳过检查让自己的代码通过。被拦下时，AI 应该停下来写变更申请，**不能换个方式绕过**（比如用 shell 命令改文件、复制一份改名）。看到 AI 这样做，立刻停止它。
- **读 `.env`、把密钥写进代码或对话**。不要把密钥粘贴给 AI。
- **真实执行外部动作**：真的发布、真的写正式飞书、真的发群消息。
- **自己加依赖**、**改表结构**而不说明。
- **猜业务规则**：规则没写的，AI 应该问你，你不确定就问业务负责人。

## 6. 常用说法

| 你想做的 | 对 AI 说 |
| --- | --- |
| 新建子 Agent | 「用 new-agent 技能，实现任务清单里的 ⑨ video_intake」 |
| 迁移旧代码 | 「用 port-legacy 技能，把旧系统 intake.py 的对号入座逻辑迁到 video_intake」 |
| 做页面 | 「用 new-page 技能，做热点选题池页面，需求是……」 |
| 查问题 | 「用 debug-run 技能，查一下成片 AB-1210-01-TK26 为什么没发出去」 |
| 提交 | 「用 ready-to-commit 技能检查并提交」 |
| 需要改主 Agent | 「用 change-request 技能写一份变更申请」 |

## 7. AI 会话的习惯

- 一个会话做一件事，做完开新会话（上下文干净，AI 不容易跑偏）。
- 长期有效的新规则（业务负责人新定的），写进 `docs/business/rules.md` 或 `AGENTS.md` 并提交，**不要只告诉 AI**（AI 的记忆不会同步给别人和别的电脑）。
- 个人习惯写在 `CLAUDE.local.md`（不提交）或个人的 `~/.codex/AGENTS.md`，不要改项目的规则文件。
