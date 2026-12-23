# 部署和上线

> 读者：架构组。运营团队不需要部署，只需要在本机开发（见 `docs/guides/getting-started.md`）。

## 1. 环境

| 环境 | 数据库 | 飞书 | 发布 | 谁用 |
| --- | --- | --- | --- | --- |
| 本机开发（dev） | SQLite `backend/var/dev.db` | 测试应用 + 多维表格副本 | 只用测试账号，默认预览模式 | 每个开发者 |
| 正式（prod） | 服务器 PostgreSQL | 正式应用 | 正式账号 | 服务器 + 办公室 Windows |

开发测试**不要连正式飞书、不要登录正式账号**（移交文档的要求）。

## 2. 服务器（45.78.79.8，AlmaLinux 9）

服务器上还有别的项目在跑，改动前先和陈志凡确认。

### 第一次安装

```bash
# 1. 装 PostgreSQL 16 和 uv
sudo dnf install -y postgresql16-server && sudo postgresql-16-setup initdb && sudo systemctl enable --now postgresql-16
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. 建库和用户
sudo -u postgres psql -c "CREATE USER qima WITH PASSWORD '强密码';"
sudo -u postgres psql -c "CREATE DATABASE qima_hub OWNER qima;"

# 3. 拉代码到 /opt/qima-hub（用部署专用的只读 key）
sudo useradd --system --create-home --home-dir /opt/qima-hub qima
sudo -u qima git clone <仓库地址> /opt/qima-hub/app

# 4. 配置
sudo -u qima cp /opt/qima-hub/app/backend/.env.example /opt/qima-hub/app/backend/.env
sudo -u qima chmod 600 /opt/qima-hub/app/backend/.env
#    填：QIMA_ENV=prod、QIMA_DATABASE_URL、QIMA_LOG_JSON=true、QIMA_PUBLIC_URL、告警 Webhook、
#        QIMA_WORKER_TOKENS（每台执行器一个口令）、QIMA_INTERNAL_TOKEN、大模型和飞书密钥

# 5. 安装服务和 nginx 配置
sudo cp /opt/qima-hub/app/deploy/server/systemd/*.service /etc/systemd/system/
sudo cp /opt/qima-hub/app/deploy/server/nginx/hub.qima.win.conf /etc/nginx/conf.d/
sudo nginx -t && sudo systemctl reload nginx

# 6. 部署
sudo -u qima /opt/qima-hub/app/deploy/server/deploy.sh
```

再把「内容工厂」卡片加进工作台的 `tools.json`（`hub.qima.win`），在工作台权限设置里给运营同学开权限。

### 每次部署

```bash
sudo -u qima /opt/qima-hub/app/deploy/server/deploy.sh          # 部署 main 最新代码
sudo -u qima /opt/qima-hub/app/deploy/server/deploy.sh v2027.01.05  # 部署指定版本（回滚也用它）
```

脚本会：拉代码 → 检查冻结区指纹 → 安装依赖（按 `uv.lock`）→ 升级数据库 → 构建前端 → 依次重启服务 → 检查健康。任何一步失败就停下，不会重启服务。

### 服务

| 服务 | 命令 | 说明 |
| --- | --- | --- |
| `qima-hub-api` | `qima-hub api` | 127.0.0.1:18150，nginx 转发 |
| `qima-hub-engine` | `qima-hub engine` | 只能一个 |
| `qima-hub-worker` | `qima-hub worker --local` | 跑服务器上的子 Agent |

都配了 `Restart=always` 和内存上限，进程异常退出会自动重启并发飞书告警（`qima-hub-alert@.service`）。

看日志：`journalctl -u qima-hub-engine -f`，或 `/opt/qima-hub/app/backend/var/logs/`。

## 3. 办公室 Windows 执行器

### 第一次安装（在 Windows 上用管理员 PowerShell）

```powershell
# 1. 装 git、uv（https://docs.astral.sh/uv/）
# 2. 拉代码到 C:\qima-hub
git clone <仓库地址> C:\qima-hub
# 3. 安装（装依赖、建 .env、登记开机自启的计划任务）
powershell -ExecutionPolicy Bypass -File C:\qima-hub\deploy\windows\install-worker.ps1
# 4. 编辑 C:\qima-hub\backend\.env：
#    QIMA_ENV=prod
#    QIMA_WORKER_ID=win-office-1
#    QIMA_WORKER_CAPABILITIES=windows
#    QIMA_SERVER_URL=https://hub.qima.win
#    QIMA_WORKER_TOKEN=（和服务器 QIMA_WORKER_TOKENS 里登记的一致）
#    QIMA_ALERT_FEISHU_WEBHOOK=（同服务器）
```

电源设置：睡眠、休眠「从不」；Windows 更新只下载不自动重启；比特浏览器保持打开（沿用旧电脑的设置，见移交的 `交接文档.md`「24 小时在线的设置」）。

### 更新代码

```powershell
powershell -ExecutionPolicy Bypass -File C:\qima-hub\deploy\windows\update-worker.ps1
```

**不要在 Windows 上直接改代码**（版本对不上会告警）。改代码走仓库和 PR。

### 加第二台发布电脑

装好后用不同的 `QIMA_WORKER_ID` 和口令即可。同一账号、窗口跨电脑有锁，不会发重；但两台电脑上比特浏览器窗口和账号的对应要一致（账号表「浏览器窗口编号」）。

## 4. 从旧系统切换（重要）

旧系统（Windows 上的 qimaflow）**在新系统上线前继续跑**。两套同时发布会发重，所以按下面的顺序：

1. **新系统先只跑不产生外部动作的流程**：`config_sync`、`script_intake`（写自己的库）、`daily_data` 的采集和匹配（只读平台）。和旧系统的结果对比几天。
2. **发布流程先用预览模式**：`video_pipeline` 用 `dry_run` 跑，对比排期、发布文字是否和旧系统一致。
3. **选一个测试账号切过去**：旧系统那边停掉这个账号，新系统正式发，连续一周没问题。
4. **整批切换**：约定时间，停掉旧系统的机器人和 `qimaflow-daily` 定时任务（确认停了再启新系统的发布流程），新系统启用 `video_pipeline`。
5. 旧系统保留一个月不删，出问题可以切回。

切换当天检查单：

- [ ] 旧系统 `qimaflow-daily` 任务已停用、机器人窗口已关
- [ ] 旧系统 `state/alerts.json`、`state/unmatched_reported.json`、`files/manual_matches.csv` 已导入新系统（避免重复报警、保留人工确认）
- [ ] 新系统所有账号的窗口登录巡检通过
- [ ] 飞书机器人的「发布」指令已改为调用新系统 `/api/internal/*`
- [ ] 告警群能收到新系统的测试告警

## 5. 备份和恢复

- `deploy/server/backup.sh` 每天 04:00（沙特）`pg_dump`，保留 14 天，建议再同步一份到别的机器。
- 恢复：`pg_restore -d qima_hub 备份文件`，然后 `deploy.sh` 部署对应版本的代码。
- 每月做一次恢复演练（恢复到临时库，跑 `qima-hub flow check` 和抽查几条数据）。
