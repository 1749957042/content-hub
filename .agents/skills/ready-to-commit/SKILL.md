---
name: ready-to-commit
description: 改完代码准备提交、推送、开 PR 时使用。按清单自查（检查全部通过、说明文档同步、预览模式、没有密钥），按规范写提交说明和 PR 描述。
---

# 提交前自查

## 1. 自查清单

- [ ] 在仓库根目录运行 `uv run scripts/check.py`，**全部通过**（格式问题先 `uv run scripts/check.py --fix`）
- [ ] 只改了这次任务相关的文件（`git status` 看一遍，没有顺手改别的）
- [ ] 没改冻结区；改了评审区的，PR 里写了原因
- [ ] 子 Agent 的 `AGENT.md` 和代码一致（输入输出、结果分支、出错处理）
- [ ] 有外部动作的代码，`ctx.dry_run` 下不会真的执行
- [ ] 没有密钥、账号密码、Webhook 地址写在代码、测试、文档里；新配置项写进了 `backend/.env.example`
- [ ] 后端接口变了：已经运行 `npm run gen:api` 并提交生成的文件
- [ ] 改表结构了：已经生成迁移文件（`uv run qima-hub db revision -m "说明"`）并检查过内容

## 2. 提交说明

格式：`类型(范围): 一句话说明`

| 类型 | 什么时候用 |
| --- | --- |
| `feat` | 新功能 |
| `fix` | 修问题 |
| `test` | 只加测试 |
| `docs` | 只改文档 |
| `refactor` | 重构，不改行为 |
| `flow` | 改流程 YAML、定时任务 |
| `chore` | 依赖、配置等杂项 |

范围写子 Agent 名、页面名或模块名。例：`feat(tiktok_publisher): 上传前核对封面`、`fix(daily_collector): 云手机账号失败当天补采`。

## 3. 分支和 PR

```bash
git switch -c feat/子Agent名-简短说明     # 从最新的 main 拉分支
git add <文件>                            # 不要 git add -A，看清楚加了什么
git commit -m "feat(范围): 说明"
git push -u origin 分支名
```

PR 按模板填写：改了什么、对应哪个需求、怎么验证的（附预览模式的输出）、用了哪个 AI 工具。一个 PR 只做一件事。
