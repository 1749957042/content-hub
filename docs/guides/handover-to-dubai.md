# QIMA 内容工厂开发交接文档

**仓库地址**：https://github.com/1749957042/content-hub  
**文档更新日期**：2026-12-23  
**读者**：迪拜开发团队

这份文档帮你在 30 分钟内跑起来新系统，开始开发第一个子 Agent。

---

## 一、这是什么系统

把「热点 → 脚本 → 成片 → 发布 → 数据」做成一套稳定的系统：

```
热点选题 → 写稿定稿 → 脚本入库 → 成片 → 发布 → 每日数据 → 复盘
```

- **主 Agent**（深圳维护）：按流程推动各步骤流转，统一处理重试、等人、核实、告警
- **子 Agent**（你们开发）：负责每一步具体的活，如「发布一条视频」「采集一个账号数据」
- **前端页面**：流程运行、告警、子 Agent 状态、业务数据看板

**技术栈**：Python 3.12 · FastAPI · SQLAlchemy · PostgreSQL（本机 SQLite）· Vue 3 · TypeScript · Element Plus

---

## 二、30 分钟跑起来（本机开发环境）

### 前置要求

- **Python 3.12 以上**：`python --version`
- **uv**（Python 包管理器）：https://docs.astral.sh/uv/ ，Windows 上一键安装
- **Node.js 22 以上**（做页面才需要）：https://nodejs.org/
- **Git**
- **Claude Code** 或 **Codex**（AI 工具，必须用这两个，已配好守护钩子）

### 第 1 步：克隆代码

```bash
git clone https://github.com/1749957042/content-hub.git qima-content-hub
cd qima-content-hub
```

### 第 2 步：第一次装环境（自动装依赖、建数据库、启用 git 钩子）

```bash
uv run scripts/setup.py
```

这个命令会：
- 启用仓库自带的 git 钩子（提交前自动检查，防止误改主 Agent）
- 安装后端依赖
- 建本机数据库（SQLite，在 `backend/var/dev.db`）
- 安装前端依赖（如果有 Node.js）
- 创建 `backend/.env`（从 `.env.example` 复制，本机开发不用填任何密钥）

**如果装环境失败**：把报错截图发到群里，或看 `docs/guides/getting-started.md` 的详细说明。

### 第 3 步：启动后端

```bash
cd backend
uv run qima-hub dev
```

会同时启动：
- 接口：http://localhost:8000
- 主 Agent：推动流程、定时任务、重试
- 执行器：领任务、跑子 Agent

看到 `INFO: Uvicorn running on http://0.0.0.0:8000` 就是启动成功。

### 第 4 步：启动前端（新开一个终端）

```bash
cd frontend
npm run dev
```

打开 http://localhost:5173 ，能看到「流程运行」「子 Agent」「告警」等页面。

**如果端口被占用**：后端改 `backend/.env` 的 `QIMA_API_PORT`，前端改 `frontend/vite.config.ts` 的 `proxy.target`。

### 第 5 步：试运行一个演示流程

在浏览器 http://localhost:5173 ：
1. 点「流程」页面，找到 `demo`
2. 点「启动」，输入 `{"name": "测试"}`，点「确定」
3. 点「流程运行」，能看到刚启动的流程，几秒后变成「成功」

**如果看不到流程或报错**：检查后端终端有没有报错，或看 `docs/guides/getting-started.md` 的「常见问题」。

---

## 三、开发第一个子 Agent（从任务清单认领）

### 第 1 步：看任务清单，认领一个

打开 `docs/business/agents-backlog.md`（任务清单），里面列了 20 多个子 Agent。每个都写了：
- 做什么（如「每日采集一个账号的视频和数据」）
- 输入输出（如输入账号编号，输出采到多少条）
- 要守的业务规则（如「R-10：采集失败当天补采」）
- 能复用哪些旧代码（如 `base/.../qimaflow/collect.py`）

**建议从标了 ① 到 ⑨ 的开始**（第 1 阶段，只读操作，和旧系统并行对比结果，不会重复发布）。

### 第 2 步：认领后加到 CODEOWNERS

假设你认领了 ⑦ `post_matcher`（帖子匹配），在 `.github/CODEOWNERS` 文件最下面加一行：

```
/backend/src/qima_hub/agents/post_matcher/  @你的GitHub账号
```

提交推送，请架构组（@1749957042）批准 PR。以后你改这个子 Agent 的 PR 会自动请你自己审批，架构组不用管。

###第 3 步：启动 AI 工具（Claude Code 或 Codex）

**重要：一律在仓库根目录启动**（不要在 `backend/`、`frontend/` 里启动），钩子和技能都按根目录找。

**Codex 用户注意**：第一次打开项目时要「信任」这个项目，并在 `/hooks` 里信任项目钩子，否则钩子不生效。

### 第 4 步：让 AI 实现

对 AI 说（以 `post_matcher` 为例）：

> 用 new-agent 技能，实现任务清单里的 ⑦ post_matcher。规则看 `docs/business/rules.md` 的 R-52、R-53。旧代码在 `base/.../qimaflow/data/match_posts.py`，用 port-legacy 技能迁移。完成后运行 `uv run scripts/check.py`。

AI 会：
1. 读任务清单和业务规则
2. 用脚手架生成子 Agent 文件夹（`backend/src/qima_hub/agents/post_matcher/`）
3. 先写 `AGENT.md`（职责、输入输出、出错怎么办、业务规则）
4. 实现 `agent.py` 的 `run()` 方法
5. 写测试（`tests/test_agent.py`）
6. 运行 `uv run scripts/check.py` 自检

### 第 5 步：人工检查 AI 的产出

AI 说「完成了」之后，**你要检查这几样**（不需要看懂每一行代码）：

1. **`git status`**：改动的文件是不是都在 `agents/post_matcher/` 里？有没有动别的地方？
2. **`AGENT.md`**：职责、输入输出、出错处理读起来对不对？业务规则编号写了没有？
3. **测试名**：测试函数名是中文，读一遍，像不像验收标准？有没有漏掉的情况？
4. **预览运行**：
   ```bash
   cd backend
   uv run qima-hub agent run post_matcher --input '{"start_date": "2026-12-01", "end_date": "2026-12-07"}'
   ```
   看输出是不是你预期的（默认预览模式，不会写飞书）
5. **检查**：`uv run scripts/check.py` 全部通过（自己跑一遍，不要只信 AI 说通过了）

### 第 6 步：提交、推送、开 PR

```bash
git add backend/src/qima_hub/agents/post_matcher
git commit -m "feat(post_matcher): 实现每日帖子匹配"
git push origin HEAD:feat/post-matcher
```

GitHub 上开 PR，请同事（最好是同一流程上下游的负责人）评审，架构组不用管（因为在自由区）。

---

## 四、三个区：能改什么、不能改什么

| 区 | 哪些地方 | 谁能改 | 被什么拦 |
| --- | --- | --- | --- |
| 🔴 **冻结区** | `core/`、`sdk/`、`api/platform/`、`cli.py`、`settings.py`、`guard/`、`scripts/`、`.githooks/`、`.github/` | 只有架构组 | AI 钩子 → git 提交钩子 → CI → GitHub 审批 |
| 🟡 **评审区** | `domain/`、`integrations/`、`workflows/`、`migrations/`、`deploy/`、`docs/` 里的规范 | 任何人提 PR，架构组批准 | CODEOWNERS 自动请架构组审批 |
| 🟢 **自由区** | 你的 `agents/<名字>/`、`api/business/`、`frontend/src/features/<名字>/` | 各人负责，同事评审 | 正常 PR 流程 |

**你们的正常工作（写子 Agent、改自己的页面）全在自由区，完全不会碰冻结区。**

**如果需求必须改冻结区或评审区**：
- 停下来，不要尝试绕过
- 用 AI 工具的 `change-request` 技能在 `docs/change-requests/` 写一份申请
- 交给架构组（@1749957042）

---

## 五、AI 工具用法（Claude Code / Codex）

### 技能（常用说法）

| 你想做的 | 对 AI 说 |
| --- | --- |
| 新建子 Agent | 「用 new-agent 技能，实现任务清单里的 ⑨ video_intake」 |
| 迁移旧代码 | 「用 port-legacy 技能，把旧系统 intake.py 的对号入座逻辑迁到 video_intake」 |
| 做页面 | 「用 new-page 技能，做热点选题池页面，需求是……」 |
| 查问题 | 「用 debug-run 技能，查一下成片 AB-1210-01-TK26 为什么没发出去」 |
| 提交 | 「用 ready-to-commit 技能检查并提交」 |
| 需要改主 Agent | 「用 change-request 技能写一份变更申请」 |

### AI 不能做的事（会被拦下）

- 改冻结区（主 Agent、`core/`、规则、守护脚本）
- 改 `base/`（移交资料，只读参考）
- 读或改 `.env`（密钥）
- 跳过检查的命令：`--no-verify`、`--force`、`QIMA_ALLOW_FROZEN`
- 自己加依赖、改表结构而不说明
- 猜业务规则（规则没写的，AI 应该问你，你不确定就问架构组）

**如果 AI 试图做这些，会被当场拦下并提示怎么办。** 看到 AI 试图绕过（如用 shell 命令改文件、复制一份改名），立刻停止它。

### 一个会话做一件事

一个会话只做一个子 Agent 或一个页面，做完开新会话（上下文干净，AI 不容易跑偏）。

---

## 六、写代码的硬规则（检查会拦）

提交前 `uv run scripts/check.py` 必须全部通过，包括：

- **时间**：不用 `datetime.now()`，用 `ctx.now()` / `now_utc()`；给人看的、按业务算的一律用沙特时间（`RIYADH`）
- **日志**：不用 `print`，用 `ctx.log.info("中文说明", 字段=值)`
- **出错**：不自己写重试循环，按情况抛 `Retryable` / `NotReady` / `NeedsHuman` / `Uncertain` / `PageChanged` / `Fatal`，主 Agent 统一处理
- **有外部动作**（发布、写飞书、发消息）的代码：`ctx.dry_run` 为真时只读不写；`side_effects = "external"`
- **写数据库**一律按编号 upsert，可以重复执行
- **Windows 专用的库**（playwright、yt_dlp、cv2、rapidocr）只能在 `run()` 里面 import
- **前端页面**只用 `@/platform` 提供的 `api`、组件；不直接 `fetch`/`axios`；UI 组件只用 Element Plus

完整规范见 `docs/standards/backend.md` 和 `docs/standards/frontend.md`。

---

## 七、常用命令

**所有命令都在仓库根目录运行**（除非特别说明）。

| 要做什么 | 命令 |
| --- | --- |
| 第一次装环境 | `uv run scripts/setup.py` |
| 启动后端 | `cd backend && uv run qima-hub dev` |
| 启动前端 | `cd frontend && npm run dev` |
| 新建子 Agent | `cd backend && uv run qima-hub agent new 英文名 --title 中文名 --owner 负责人` |
| 单独调试一个子 Agent | `cd backend && uv run qima-hub agent run 名字 --input '{...}'`（默认预览模式） |
| 查看流程 | `cd backend && uv run qima-hub flow show 流程名` |
| 后端测试 | `cd backend && uv run pytest` |
| 全部检查（提交前必须通过） | `uv run scripts/check.py` |
| 后端接口变了，更新前端类型 | `cd frontend && npm run gen:api` |

---

## 八、值班看告警

飞书告警群（你们已有的群，架构组会加个自定义机器人）。每条告警的卡片上有「去看看」按钮，直接跳到相关页面。处理完在「告警」页面点「已处理」。

每种告警怎么处理见 `docs/guides/runbook.md`（一页纸）。常见的：

| 告警 | 意思 | 怎么办 |
| --- | --- | --- |
| 执行器 xxx 离线 | Windows 电脑上的执行器停了 | 看电脑：开机了吗？登录了吗？执行器窗口还在吗？ |
| 子 Agent「xxx」已暂停 | 连续卡在页面同一步（平台改版） | 改页面定位、测试通过、部署后到「子 Agent」页面恢复 |
| xxx 失败：编号 | 一条流程失败了 | 打开详情看失败原因；修好原因后点「重试」；不要了就「取消流程」 |
| xxx：「yyy」需要人处理 | 没登录、要验证码、结果不确定 | 在比特浏览器处理好、或去平台后台核对，再点「重试」 |

**不知道怎么办**：让 AI 工具用 `debug-run` 技能排查，或问架构组。

---

## 九、文档在哪

入口：`docs/README.md`（文档导航）

| 读者 | 先读 |
| --- | --- |
| 第一次来 | `getting-started.md` → `AGENTS.md` → 架构图（浏览器打开 `diagrams/index.html`） |
| 写子 Agent | `business/agents-backlog.md`（认领任务）→ `standards/ai-collaboration.md`（怎么让 AI 干活）→ `standards/backend.md` |
| 做页面 | `frontend/AGENTS.md` → `standards/frontend.md` |
| 值班看告警 | `guides/runbook.md` |

**架构图**（11 张，一页看完）：浏览器打开 `docs/architecture/diagrams/index.html`

---

## 十、遇到问题怎么办

### 本机开发问题

1. 看 `docs/guides/getting-started.md` 的「常见问题」
2. 检查后端终端有没有报错
3. 检查 `backend/var/logs/` 里的日志
4. 问架构组（@1749957042）

### AI 工具被拦下

如果 AI 说「已拦截」、「不能修改冻结区」：
- **正常情况**：这就是守护在起作用，说明你的需求可能跑偏了，或者真的需要改主 Agent
- **解决办法**：看拦截信息说的原因，或让 AI 用 `change-request` 技能写申请

### 提交时被拦

如果 `git commit` 时报「改了冻结区」：
- **正常情况**：你改了不该改的文件
- **解决办法**：`git diff` 看改了哪些文件，撤掉不该改的，只提交你的子 Agent 文件夹

### CI 不过

GitHub PR 页面的 CI 检查红了：
- 点进去看哪一项失败了（guard / backend / frontend）
- 本机运行 `uv run scripts/check.py`，会显示详细报错
- 改代码，再推送，CI 会自动重跑

---

## 十一、第一阶段开发计划（和旧系统并行对比）

**目标**：只跑只读操作，和旧系统的结果对比，确认准确率。

**要实现的子 Agent**（任务清单 ① 到 ⑧）：

1. ① `feishu_config_puller`：从飞书表拉取账号和配置
2. ② `feishu_result_pusher`：写回飞书表
3. ③ `script_discoverer`：发现新脚本
4. ④ `script_importer`：脚本入库
5. ⑤ `account_lister`：列出要采集的账号
6. ⑥ `account_collector`：采集一个账号的视频和数据
7. ⑦ `post_matcher`：每日帖子匹配
8. ⑧ `metrics_store`：数据入库

**对应的流程**（架构组启用）：
- `config_sync`：飞书表同步
- `script_intake`：脚本入库
- `daily_data`：每日采集和匹配（不写飞书，只入库）

**验收标准**：
- 对比旧系统采到的数据，匹配成功率、漏采率一致
- 预览模式下没有任何外部动作（不写飞书、不发消息）
- 全部测试通过

**第二阶段（发布流程）** 等第一阶段稳定后再开始，会单独通知。

---

## 十二、联系人

- **架构组（深圳）**：GitHub @1749957042
- **飞书群**：（架构组会把你们拉进告警群和开发群）

有问题随时在群里问，或提 GitHub Issue。

---

**祝开发顺利！**
