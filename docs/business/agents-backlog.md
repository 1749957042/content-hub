# 子 Agent 任务清单

> 这是团队的开发清单：每个子 Agent 做什么、输入输出、要守的业务规则、能复用哪些旧代码、做到什么算完成。
> 不在清单里的子 Agent 不要自己发明；要加，找架构组。认领后在 `.github/CODEOWNERS` 里加一行自己的名字。
> `uv run qima-hub flow check` 会实时列出哪些还没实现。
>
> 旧代码位置：`base/QIMA移交-内容工厂-1210/代码/`，下文简写为 `qimaflow/`、`qima-tk/`。
> **注意**：包里的发布和采集代码不是最新的，Windows 上 12-04 到 12-08 还改过（见移交文档 `06-Windows端改动摘录.md`），动这部分前先拿到 Windows 上的代码。

## 阶段

| 阶段 | 做什么 | 子 Agent | 能不能和旧系统并行 |
| --- | --- | --- | --- |
| **0（12-31 前）** | **在旧系统上修跨年（A1）**。新系统赶不上元旦，旧系统 1 月会读不到新脚本表 | —（改旧系统 `backfill.YEAR`，Windows 上可能已部分修改，有 `tests/test_year.py`） | — |
| 1 只读 | 飞书配置同步、脚本入库、每日数据（采集、入库、匹配、对账） | ① ~ ⑧ | 可以：都不产生外部动作，和旧系统结果对比 |
| 2 发布 | 成片发布、群里发布指令、登录巡检、链接回填、结果推回飞书 | ⑨ ~ ㉑ | 不行：按 `docs/architecture/deployment.md` 第 4 节切换 |
| 3 脚本工作流 | 热点选题、写稿、复盘 | ㉒ ~ ㉖ | 由脚本工作流团队负责 |

图例：**在哪** server = 服务器，windows = 发布电脑（比特浏览器）；**外部动作** none / internal（写自己的库）/ external（发布、写飞书、发消息）。

---

## 第 1 阶段：只读

### ① `feishu_config_puller` 飞书配置拉取

- **流程**：`config_sync.pull`　**在哪**：server　**外部动作**：internal
- **职责**：把飞书多维表格的主播表、账号表、发布规则表、平台配置表同步进数据库（`anchors`、`accounts`、`publish_rules`）。只读飞书，不改飞书。
- **输入**：`scheduled_at`　**输出**：`{anchors: 数量, accounts: 数量, rules: 数量, changed: [...]}`
- **规则**：R-07（主播代号从飞书读）、R-37（换号时编号不变、「第几代」加一，新号上没发的任务继续）
- **旧代码**：`qimaflow/data/schema.py`（表名、列名）、`feishu.py`（读表）、`accounts.py`（换号逻辑）、`import_accounts.py`（代号表）
- **完成标准**：飞书里新加一位主播或账号，10 分钟内数据库里有；改账号状态（如「封禁」）后，下一次排期不再用它。

### ② `script_discoverer` 找脚本表

- **流程**：`script_intake.discover`　**在哪**：server　**外部动作**：none
- **职责**：列出本月和上月要读的脚本表：「内容运营工作流」下各主播的「xx-脚本」文件夹、合作 KOC 登记表（Google 表格）、复刻 K 线「N月-AI视频-标题」表。主播列表从数据库读（来自①）。
- **输入**：`scheduled_at`　**输出**：`{books: [{book_id, anchor_code, kind: feishu_sheet|google_sheet|fk_title, url, month}]}`
- **规则**：R-02（**跨年**，A1）、R-07、业务规则「每个月的新脚本表自己找，不要问人要链接」
- **旧代码**：`qimaflow/data/backfill.py` 的 `all_books`、`discover_books`、`discover_koc`、`koc_books`、`year_month`
- **完成标准**：用 2027 年 1 月的模拟文件夹结构测试，能找到 1 月的表，12 月的表也还在；茱莉亚、拉希德和三位 KOC 的表能找到（A9）。

### ③ `script_importer` 脚本入库

- **流程**：`script_intake.import_books`（map，一本表一项）　**在哪**：server　**外部动作**：internal
- **职责**：读一本表的所有工作表，解析日期、序号、发布账号、阿语标题、中文标题、对标链接，upsert 进 `scripts`、`videos`；每个**新**成片返回 `Spawn(flow="video_pipeline", business_key=成片编号)`。
- **输入**：`books` 里的一项　**输出**：`{scripts: 新增数, videos: 新增数, skipped_tabs: [认不出的工作表名]}`
- **规则**：R-02、R-03 ~ R-06（编号一律用 `qima_hub.domain.codes`）、R-12（阿语标题读不到不报错，留给 ⑪ 处理）
- **旧代码**：`backfill.py` 的 `collect`、`parse_tab_name`、`extract_from_cells`、`google_sheets`、`xlsx_sheets`；`import_history.py`；`import_fk_coded.py`；`planner.py`（脚本 → 成片）
- **完成标准**：重复跑结果不变；认不出的工作表名用 `ctx.alert` 报一次；`qimaflow/tests/test_koc_scripts.py` 等旧测试的用例全部搬过来并通过。

### ④ `account_lister` 列账号

- **流程**：`daily_data.plan`、`login_inspection.plan`　**在哪**：server　**外部动作**：none
- **职责**：从数据库列出状态「正常」的账号，带上平台、窗口编号、主页链接。
- **输出**：`{accounts: [{account_code, platform, browser_window, home_url}]}`（没有窗口编号的账号 `browser_window` 用 `none-账号编号`，保证 `exclusive` 能渲染）
- **完成标准**：停用、封禁的账号不在列表里；窗口 73 永远不出现（R-38）。

### ⑤ `account_collector` 账号采集

- **流程**：`daily_data.collect`（map，一个账号一项）　**在哪**：windows　**外部动作**：none（只读平台）
- **职责**：采一个账号最近 14 天的帖子（ID、链接、标题、发布时间、播放、点赞、评论、分享、收藏）和粉丝数。TikTok、Instagram 两条路在子 Agent 内部按平台分开写（`tiktok.py`、`instagram.py`）。
- **输出**：`{account_code, followers, posts: [...]}`，每条帖子只带必要字段、标题截 200 字（输出上限 256 KB）
- **出错**：请求失败 → `Retryable`（主 Agent 当天重试 3 次，A2）；没登录 → `NeedsHuman`；页面改版 → `PageChanged`
- **规则**：R-50（**不伪装、不绕检测**）、R-51（一个一个读，`max_concurrency = 1`，`min_interval_seconds = 2`）
- **旧代码**：`collect_tiktok.py`（yt-dlp）、`collect_instagram.py`、`collect_followers.py`；更准的数据源：`qima-tk/src/qima/scraper/flow.py`（TikTok Studio 后台下载）
- **A3 云手机账号**（TK102、105、108、111–120 采不到）：先查清原因并在 AGENT.md 里写结论；可选方案：走创作者后台（qima-tk 的做法）、付费接口、官方授权接口（需要业务负责人决定）。
- **完成标准**：正常账号每天采到率 ≥ 98%（A2）。

### ⑥ `metrics_store` 数据入库

- **流程**：`daily_data.store`　**在哪**：server　**外部动作**：internal
- **职责**：把采集结果 upsert 进 `posts`，并为每条帖子、每个账号写**当天**一份快照（`post_metrics_daily`、`account_metrics_daily`）。
- **规则**：R-01（快照日期按沙特日期）
- **完成标准**：能画出任意一条视频的增长曲线（A5）；同一天跑两次快照不重复。

### ⑦ `post_matcher` 帖子匹配

- **流程**：`daily_data.match`　**在哪**：server　**外部动作**：internal
- **职责**：先用发布时记下的帖子 ID 对上成片；剩下的按标题相似度对脚本；写 `posts.video_code`、`match_status`，回填 `videos.post_id`、`post_url`、`published_at`。
- **规则**：R-52（阈值 0.82 / 0.08 / 0.60、日期窗口）、**R-53（`confirmed = true` 的永远不改）**、R-55
- **旧代码**：`match_posts.py`、`link_by_code.py`、`link_fk.py`；人工确认数据 `运行所需文件/files/manual_matches.csv` 要一次性导入成 `confirmed = true`
- **完成标准**：旧系统 `tests/test_match.py` 的用例全部通过；拿近两周真实数据和旧系统结果对比，差异逐条有解释。

### ⑧ `daily_reconciler` 对账和日报

- **流程**：`daily_data.reconcile`（输入是采集步骤的汇总：成功、失败列表）　**在哪**：server　**外部动作**：external（发群）
- **职责**：算采到率，不到 98% 列出漏采账号；最近 14 天对不上脚本的帖子发到群里（每条只报一次）；发一条日报。
- **规则**：R-54（每条只报一次，「已报过」记在数据库里，不用旧系统的 json 文件）
- **旧代码**：`report_unmatched.py`、`daily.py`
- **完成标准**：漏采的账号当天报到群里（A2）；同一条对不上的帖子不会第二天再报。

---

## 第 2 阶段：发布

### ⑨ `video_intake` 成片对号入座

- **流程**：`video_pipeline.await_video`　**在哪**：server　**外部动作**：internal
- **职责**：在成片根文件夹里找当天日期文件夹，按文件夹名或文件名里的编号找到这条成片的视频和封面，写进 `videos`。还没放进来 → `NotReady(retry_after_seconds=600)`。
- **规则**：R-04、R-05（文件夹名优先）、R-39（不给文件夹加「已发」）
- **旧代码**：`intake.py` 的 `file_code`、对号入座部分；`link_videos.py`；配置 `DAILY_ROOT_FOLDERS`（成片文件夹 1–5）
- **数字人对接**：王超的数字人工具只要按 `ABS-1210-01-TK19.mp4` 命名、放进当天文件夹，这里就能认（`docs/business/interfaces.md`）。

### ⑩ `command_parser` 听懂发布指令

- **流程**：`publish_command.parse`　**在哪**：server　**外部动作**：none
- **职责**：把群里的话变成一张发布单（要发的成片编号列表）。写了编号、主播、日期的走规则快速通道；「除了某条都发」「红框里的」走大模型灵活通道（`ctx.llm.structured`），**再对照真实成片和文件逐条核对**；有疑点返回 `needs_confirm`。
- **结果分支**：`ok` / `needs_confirm` / `nothing`
- **规则**：R-40（模型不直接决定发哪个文件）
- **旧代码**：`selection.py`、`flex.py`、`screen.py`（截图认字、找红框）、`docs/机器人灵活识别发布需求-方案.md`
- **待定**：截图识别（RapidOCR + OpenCV）放服务器还是 Windows，取决于服务器内存是否升级。

### ⑪ `publish_planner` 排期和发布文字

- **流程**：`video_pipeline.prepare`　**在哪**：server　**外部动作**：internal（缺阿语标题时写回飞书脚本文档属于 external，见下）
- **职责**：算计划发布时间，拼发布文字，组好上传需要的全部信息（视频链接、封面、窗口编号、平台、时长）。账号不能发了 → `skipped`。
- **输出**：`{video_code, account_code, platform, browser_window, caption, scheduled_at, video_url, cover_url}`（这就是上传、核实的输入）
- **规则**：R-10 ~ R-14（发布文字）、**R-12（缺阿语标题：重读 → 翻译或生成 → 写回 → 发布）**、R-20 ~ R-24（排期）、R-22（ABS 当天发、隔 20 分钟）
- **旧代码**：`scheduler.py`、`intake.py`（排期）、`titles.py`、`publisher.py` 的 `upload_jobs`
- **注意**：写回飞书脚本文档是外部动作，`ctx.dry_run` 下不写；这一步同时写库和飞书，建议把 `side_effects` 设为 `external`。

### ⑫ `platform_publisher` 上传并定时

- **流程**：`video_pipeline.upload`　**在哪**：windows　**外部动作**：**external**
- **职责**：用比特浏览器打开账号窗口，上传视频、填文字、设封面、设定时；提交前把文字、封面、时间读回来核对；提交后不负责核实（交给 ⑬）。
- **出错**（照旧系统 `publisher.failure_kind` 对应）：
  - 下载、网络失败，确定没发 → `Retryable`
  - 页面操作失败、确定没发 → `PageChanged(page_step=卡在哪一步)`（连续 2 次同一步自动熔断，R-35）
  - 没登录、要验证 → `NeedsHuman`（R-36）
  - **已点了发布但没确认** → `Uncertain`（R-34）
- **规则**：R-21、R-31 ~ R-38
- **旧代码**：`tiktok.py`、`instagram.py`、`bitbrowser.py`、`publisher.py`；按钮定位写在两个文件开头
- **完成标准**：用测试账号连续发 20 条无误；`dry_run` 下打开窗口、读页面但不点提交。

### ⑬ `publish_verifier` 后台核实

- **流程**：`video_pipeline.verify`　**在哪**：windows　**外部动作**：none
- **职责**：到账号后台定时 / 已发布列表里找这条帖子，取回帖子 ID 和链接。
- **结果分支**：`found` / `not_found`。**TikTok 没找到 → `not_found`（流程会重新上传，最多 3 次）；Instagram 没找到 → 抛 `NeedsHuman`，不重发**（R-33）
- **旧代码**：`tiktok.py`、`instagram.py` 的 `list_posts`，`publisher.py` 的 `match_listed`；Instagram 定时列表「翻到下一周」偶尔点不动的问题（交接文档第 8 节）

### ⑭ `publish_recorder` 记录发布结果

- **流程**：`video_pipeline.record`　**在哪**：server　**外部动作**：internal
- **职责**：把帖子 ID、链接、计划时间、状态（已定时 / 已发布）写进 `videos`。

### ⑮ `publish_dispatcher` 通知成片开始发布

- **流程**：`publish_command.dispatch`　**在哪**：server　**外部动作**：none
- **职责**：对发布单里的每条成片返回 `Signal(flow="video_pipeline", business_key=编号, step="await_approval", outcome="approved")`。不在等待的（已经发过、作废了）主 Agent 会记一笔，不报错。

### ⑯ `group_notifier` 群消息

- **流程**：`publish_command.reply`、`login_inspection.report`　**在哪**：server　**外部动作**：external
- **职责**：按输入拼一条消息发到指定群（发布清单：逐条列编号、状态、时间；巡检结果：掉登录的账号）。回复审核群需要飞书应用机器人的消息接口（在 `integrations/feishu.py` 里加，评审区）。

### ⑰ `login_inspector` 登录巡检

- **流程**：`login_inspection.inspect`（map）　**在哪**：windows　**外部动作**：none
- **职责**：只读打开账号后台列表，能读到就是登录有效。**不替人登录**。登录失效不要抛错，返回 `{logged_in: false, reason}`，由 ⑯ 汇总报出。
- **旧代码**：`tiktok.py`、`instagram.py` 的 `list_posts`；交接文档「附：登录检查结果」

### ⑱ `backfill_planner`、⑲ `link_fetcher`、⑳ `link_saver` 链接回填

- **流程**：`link_backfill`　**在哪**：server / windows / server
- **职责**：找出定时时间已过、还没有帖子链接的成片，按账号分组 → 每个账号打开后台列表一次，按帖子 ID 或标题找链接 → 写回 `videos`。
- **完成标准**：定时时间过了 24 小时的成片，98% 有链接（A4）。

### ㉑ `feishu_result_pusher` 结果推回飞书

- **流程**：`config_sync.push`　**在哪**：server　**外部动作**：external
- **职责**：把数据库里的脚本、成片、帖子、账号数据同步到飞书对应的表（只同步有变化的，用 `feishu_record_id` 对应）。**表名、列名不能改**（`docs/business/interfaces.md`）。
- **成片状态**：「发布中」「发布失败」和「流程取消导致的作废」不存在 `videos` 表里，推送时按流程运行状态合成（见 `docs/architecture/diagrams.md` 4.5）。
- **旧代码**：`sync_posts.py`、`schema.py`

---

## 第 3 阶段：脚本工作流（徐兴新）

代码和规则在脚本工作流的移交包里（不在本仓库的 `base/`）。

| 子 Agent | 流程 | 在哪 | 职责 |
| --- | --- | --- | --- |
| ㉒ `topic_collector` | `topic_pipeline.collect` | server | 按监控名单采集 X、Instagram、TikTok、抖音、媒体的热点（R-60 过滤加密货币，R-62 更新频率） |
| ㉓ `topic_scorer` | `topic_pipeline.score` | server | 去重、分类（7 类）、时效（3 档）、打分，写选题池 |
| ㉔ `script_writer` | `script_writing.draft` | server | 按选题类型和写作规则（skill）写稿；被打回时带上修改意见重写 |
| ㉕ `script_register` | `script_writing.register` | server | 给正式脚本编号，写进主播的飞书脚本表（格式见 `interfaces.md`），之后由 ③ 入库 |
| ㉖ `post_reviewer` | `post_review.review` | server | 发布满 72 小时，对比账号内倍数和同题对标，写复盘（依赖脚本标签 B1、每日历史 A5） |

前端页面：「热点选题池」（含「选这个题」按钮，启动 `script_writing`）、「稿件审核」（发 `approved / revise / rejected` 信号）。
