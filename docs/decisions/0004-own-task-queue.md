# 0004 自研轻量任务队列，不用 Celery、Temporal、Prefect

- **状态**：已采纳（2026-12-22）

## 背景

主 Agent 需要：把任务分给服务器和办公室 Windows 上的执行器；失败重试、退避；跨电脑的账号和窗口锁；执行器失联时区分「可以重跑」和「要先核实」；等人确认；逐项并发再汇总。

## 考虑过的方案

| 方案 | 为什么不用 |
| --- | --- |
| Celery | 官方不支持 Windows（4.0 起）；要额外装 Redis 或 RabbitMQ；没有「结果不确定要核实」「跨电脑锁」这些语义 |
| Temporal | 功能最全，但要单独部署一套服务（内存要求高，服务器只有 3.9 GB），学习成本高，Windows 执行器要直连 |
| Prefect / Airflow | 偏数据管道，重；同样要额外服务 |
| RQ、Huey | RQ 不支持 Windows；都没有我们要的业务语义 |
| 大模型 Agent 框架（LangGraph 等） | 见 ADR 0002 |

## 决定

在 PostgreSQL 上自己实现（`backend/src/qima_hub/core/`）：

- 任务表 + `SELECT … FOR UPDATE SKIP LOCKED` 领任务，多个执行器并发领也不会重复。
- 资源锁表：`INSERT … ON CONFLICT DO NOTHING` 抢锁，跨电脑有效。
- 租约 + 心跳；租约过期按「有没有外部动作」分别处理。
- Windows 执行器通过 HTTPS 领任务（不直连数据库，办公室网络不稳也没关系），断网时结果存本机待发箱。

## 代价和应对

- 要自己保证正确：主 Agent 的规则都有测试（`backend/tests/core/`），CI 在 PostgreSQL 上也跑一遍；主 Agent 冻结，只有架构组改。
- 规模上限：每天几千到几万个任务没问题，远超需求。
