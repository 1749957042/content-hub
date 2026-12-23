# 稳定性、日志和告警

> 读者：架构组、负责值班看告警的同学。

## 1. 日志

### 写日志

```python
ctx.log.info("开始上传", video_code=data.video_code, size_mb=12.5)
ctx.log.warning("封面没找到，用视频画面", video_code=data.video_code)
```

- 用中文写「发生了什么」，变化的值放在字段里（不要拼进文字），方便检索。
- 不用 `print`（检查会拦）。
- 不打印密钥：名字里带 `secret`、`token`、`password`、`key`、`cookie`、`webhook` 的字段自动打码，但还是不要把它们传进日志。

每条日志自动带上：时间（UTC）、级别、`run_id`、`job_id`、`flow`、`step`、`agent`、`business_key`、`attempt`、`worker`。

### 日志在哪

| 进程 | 文件 | 说明 |
| --- | --- | --- |
| 接口 | `backend/var/logs/api.log` | 每个请求一行，带 `request_id`（出错时页面上的「请求编号」） |
| 主 Agent | `backend/var/logs/engine.log` | 定时、巡检、告警发送 |
| 执行器 | `backend/var/logs/worker.log` | 领任务、交结果、断网 |
| 每个任务 | `backend/var/logs/jobs/日期/任务ID.log` | 子 Agent 自己的日志；**失败时最后 60 行自动带回服务器，在流程详情页能直接看** |

文件里每行一条 JSON，每天零点切新文件，保留 30 天。服务器上同时进 `journalctl`（`journalctl -u qima-hub-engine -f`）。

### 级别

| 级别 | 用在 |
| --- | --- |
| `debug` | 调试细节，正式环境不输出 |
| `info` | 正常的关键节点：开始、完成、拿到了多少条 |
| `warning` | 有问题但能继续：用了备用方案、某一项跳过了 |
| `error` | 这一步失败了 |

## 2. 告警

### 怎么接飞书

1. 在飞书告警群：设置 → 群机器人 → 添加机器人 → **自定义机器人**，复制 Webhook 地址。
2. 安全设置建议开「签名校验」，把密钥也复制下来；或者开「自定义关键词」填 `QIMA`。
3. 服务器 `backend/.env` 填写：

   ```
   QIMA_ALERT_FEISHU_WEBHOOK=https://open.feishu.cn/open-apis/bot/v2/hook/……
   QIMA_ALERT_FEISHU_SECRET=签名校验的密钥（没开就不填）
   QIMA_ALERT_KEYWORD=QIMA
   QIMA_PUBLIC_URL=https://hub.qima.win
   ```

4. 测试：`uv run qima-hub alert test`（直接发），或页面「系统状态 → 发一条测试告警」（走完整链路）。

Windows 执行器的 `.env` 也填同一个 Webhook：服务器连不上时，它会直接发告警。

### 级别和含义

| 级别 | 颜色 | 什么时候 | 要多快处理 |
| --- | --- | --- | --- |
| 严重 | 深红 | 整条线停了：执行器离线且有任务在等、子 Agent 被熔断暂停、主 Agent 停止、线上代码被改 | 马上 |
| 错误 | 红 | 一条流程失败了、任务没人领 | 当天 |
| 警告 | 橙 | 要人处理：没登录、结果不确定要核对、采到率不够、版本不一致 | 当天 |
| 通知 | 蓝 | 恢复了、测试告警、日报 | 看一眼 |

### 不会刷屏

- 告警先写进数据库，主 Agent 每 10 秒统一发一次。
- **同一件事（同一个 key）只发一次**；30 分钟后还在持续发生，再提醒一次，并写明累计次数。
- 每轮最多发 5 条，多的合并成一条摘要。
- 问题恢复后（执行器回来了、子 Agent 恢复了）自动发一条「已恢复」。
- 发飞书失败会自动重发（最多 5 次），**不影响业务流程**。
- 所有告警都能在页面「告警」里查到，处理完点「已处理」。

每种告警怎么处理，见 `docs/guides/runbook.md`。

## 3. 健壮性设计清单

### 不重复发布

| 层 | 机制 | 在哪 |
| --- | --- | --- |
| 1 | 同一流程 + 同一业务编号只启动一次（数据库唯一约束） | `core/engine.py` `start_run` |
| 2 | 资源锁跨电脑：同一账号、窗口同一时间只有一个任务 | 流程 YAML `exclusive` |
| 3 | 结果不确定只核实不重发；有外部动作的子 Agent 崩溃 / 超时 / 失联都按不确定处理 | `_apply_failure` |
| 4 | 回环次数上限 | 流程 YAML `max_visits` |
| 5 | 预览模式：所有外部动作受 `ctx.dry_run` 控制；`agent run` 默认预览，`--real` 要人确认 | 子 Agent 规范 |

### 故障隔离

- 每个子 Agent 独立加载：一个写坏了只影响它自己，页面上标红、告警，其它照常。
- 每个业务接口独立加载：同上。
- 每个任务一个子进程：超时连同浏览器驱动一起强制停止；内存泄漏、崩溃不影响执行器。
- 主 Agent 的每个循环独立：某一轮出错只记日志。

### 自我监控

```mermaid
flowchart LR
  E[主 Agent] -->|盯心跳| W[执行器]
  A[接口进程] -->|盯心跳| E
  W -->|连不上服务器 10 分钟| F[飞书群]
  S[systemd] -->|进程退出：重启 + 发飞书| E
  E --> F
  A --> F
```

### 数据安全

- 数据库每天自动备份，保留 14 天（`deploy/server/backup.sh`），每月做一次恢复演练。
- 人工确认的数据程序不改；业务表写入一律 upsert，重复执行没有副作用。
- 改表结构必须走迁移文件，部署时自动升级，CI 检查迁移和代码一致。

### 防止「代码在线上被改、仓库里没有」（旧系统踩过的坑）

- 部署只从仓库拉代码（`deploy/server/deploy.sh`、`deploy/windows/update-worker.ps1`）。
- 主 Agent 启动时校验冻结区指纹，对不上发严重告警。
- 执行器心跳带上代码版本，和服务器不一致就告警。
