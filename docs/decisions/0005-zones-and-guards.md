# 0005 冻结区、评审区、自由区，多层守护

- **状态**：已采纳（2026-12-22）

## 背景

开发团队没有开发经验，主要靠 AI 工具写代码，多人同时开发，可能用 Claude Code 也可能用 Codex。要求「主 Agent 不变、开发别跑偏」。只靠文档约定，AI 工具在报错时很容易「顺手改一下」主 Agent 或检查规则来让自己的代码通过。

## 决定

1. **分区**（`guard/zones.toml`）：冻结区不能改；评审区改了要架构组批准；自由区各人负责。
2. **多层守护，每层都和 AI 工具无关或两种工具都覆盖**：

| 层 | 机制 | 拦什么 |
| --- | --- | --- |
| AI 工具钩子 | `scripts/ai_guard.py`，Claude Code 和 Codex 都配置了 | 改冻结区、改 base/、读 .env、跳过检查的命令 |
| 规则文件 | `AGENTS.md`（两种工具共用）+ 各目录的 AGENTS.md + 技能 | 告诉 AI 该怎么做 |
| 架构测试 | `backend/tests/architecture/` | 越界 import、缺说明文档和测试、Windows 库写在顶部 |
| git 提交钩子 | `.githooks/pre-commit`、`commit-msg` | 提交冻结区改动、格式、提交说明 |
| CI | `.github/workflows/ci.yml` | 冻结区指纹、全部检查；标出改了哪些区 |
| 合并审批 | `.github/CODEOWNERS` + 分支保护 | 评审区、冻结区必须架构组批准 |
| 线上校验 | 主 Agent 启动时比对指纹 | 有人在服务器上直接改代码 |

3. **冻结区指纹**（`guard/frozen.lock`）：冻结区每个文件的 SHA-256。架构组改主 Agent 时运行 `uv run scripts/guard.py lock` 更新，改动会明显地出现在 PR 里。

4. **扩展不需要改公共文件**：子 Agent、业务接口、业务页面都是自动发现的。多人同时开发基本不会改到同一个文件，也就不需要碰冻结区。

## 理由

- 任何一层都可能被绕过（AI 钩子出错时会放行，本地钩子可以被跳过），但多层叠加后，越界的改动不可能悄悄进入 main。
- 规则写成测试，人和 AI 都能在本机立刻看到哪里越界，比事后评审发现省事。

## 必须在代码托管平台上做的设置

- `main` 分支保护：禁止直接推送；必须通过 CI（guard、backend、frontend）；必须 Code Owners 审批。
- 把 `CODEOWNERS` 里的 `@qima/architects` 换成实际的架构组账号。
- 如果不用 GitHub（比如 GitLab、Gitee、云效）：`scripts/check.py` 和 `scripts/guard.py` 与平台无关，把 CI 改成对应平台的写法调用它们即可；GitLab 也支持根目录或 `.gitlab/` 下的 CODEOWNERS。
