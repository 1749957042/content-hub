---
name: port-legacy
description: 把旧系统（base/ 里的 qimaflow、qima-tk 代码）的逻辑搬进新的子 Agent 时使用。说明怎么找到旧逻辑、哪些要保留、哪些要按新规范重写、怎么用旧代码的测试保证行为一致。
---

# 迁移旧代码

旧代码在 `base/QIMA移交-内容工厂-1210/代码/`（只读，不要改它）：

- `qimaflow/data/`：发布、采集、匹配、脚本入库（主要来源）
- `qima-tk/src/qima/`：数据管理面板（创作者后台下载、解析）
- 业务规则说明：`qimaflow/交接文档.md` 第 4、5 节，已整理进 `docs/business/rules.md`

**注意**：包里的发布和采集代码不是最新的（Windows 上 12-04 到 12-08 还改过十几个文件，见移交文档 `06-Windows端改动摘录.md`）。迁移这部分前先确认有没有拿到 Windows 上的新代码。

## 1. 找到旧逻辑

在 `docs/business/agents-backlog.md` 里，每个子 Agent 都写了「复用旧代码」的位置（文件和函数名）。先通读那几个函数和它们的测试（`qimaflow/tests/`）。

## 2. 保留什么

- **业务规则一条不能少**：编号识别、发布文字组成、排期时间点、匹配阈值（0.82 / 0.08 / 0.60）、`--keep-confirmed` 等。
- **踩过坑的细节**：旧代码里的注释常写着「12-01 因为 xx 出过事」，这些分支要保留。
- **旧测试的用例**：把相关测试的输入和期望结果搬进新测试，保证行为一致。

## 3. 按新规范改写什么

| 旧写法 | 新写法 |
| --- | --- |
| 直接读写飞书表格 | 服务器上的子 Agent 读写数据库（`ctx.db`）；同步飞书交给专门的同步子 Agent |
| 自己写重试循环、`time.sleep` 等待 | 抛 `Retryable` / `NotReady`，主 Agent 处理 |
| `print` 输出 | `ctx.log.info("中文", 字段=值)` |
| `datetime.now()`、写死年份 2026 | `ctx.now()`、`ctx.now_riyadh()`；年份用 `domain/codes.py` 的 `infer_year` |
| 自己发告警到群 | 抛对错误类型，或 `ctx.alert(...)` |
| 写死账号、主播代号 | 从数据库的账号表、主播表读（来自飞书同步） |
| `--dry-run` 参数 | `ctx.dry_run` |
| 进程锁防重复发布 | 流程 YAML 的 `exclusive`（主 Agent 的跨电脑资源锁） |
| 编号识别（`intake.py`） | 统一用 `qima_hub.domain.codes`，不要再复制一份 |

## 4. 不要做

- 不要把旧文件整个复制进来再改，只搬需要的函数。
- 不要 import `base/` 里的任何东西。
- 旧代码里写死的路径、密钥、账号，一律换成配置或数据库数据。

## 5. 完成标准

新测试覆盖了旧测试里的关键用例；`uv run qima-hub agent run` 预览模式的输出和旧系统 `--dry-run` 的结果对得上（在 PR 里贴对比）。
