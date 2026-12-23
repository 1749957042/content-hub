# 上手指南：从零到在本机跑起来

> 读者：运营团队新成员。不需要开发经验，照着做大约 30 分钟。卡住了把报错截图发给架构组。

## 1. 装工具（每台电脑一次）

| 工具 | 用来 | 怎么装 |
| --- | --- | --- |
| Git | 拉代码、提交 | https://git-scm.com/ ，一路默认 |
| uv | 管 Python（会自动装好 Python 3.12） | PowerShell 运行：`powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 \| iex"` |
| Node.js 22 以上 | 前端（只改后端可以不装） | https://nodejs.org/ ，选 LTS |
| AI 工具 | 写代码 | Claude Code 或 Codex，按公司账号安装 |
| 编辑器（可选） | 看代码 | VS Code 或 Cursor |

**Windows 用户再做两件事**（避免中文乱码和 npm 报错），在 PowerShell 里运行：

```powershell
setx PYTHONUTF8 1
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

然后**关掉所有终端窗口重新打开**。

## 2. 拉代码、初始化

```bash
git clone <仓库地址> qima-content-hub
cd qima-content-hub
uv run scripts/setup.py
```

`setup.py` 会：启用提交检查、装后端和前端依赖、建 `backend/.env`、建本机数据库。最后显示「全部完成 ✓」就好了。

## 3. 跑起来

开两个终端窗口：

```bash
# 窗口 1：后端（接口 + 主 Agent + 执行器）
cd backend
uv run qima-hub dev
```

```bash
# 窗口 2：前端
cd frontend
npm run dev        # Windows 报错就用 npm.cmd run dev
```

浏览器打开 http://localhost:5173 。

## 4. 跑一遍演示流程（熟悉系统）

1. 左侧「流程」→ 展开「演示流程」→「手动启动」。
2. 业务编号随便填（如 `test-001`），输入填：

   ```json
   {"name": "小王", "fail_times": 1, "items": [{"id": "a", "value": 1}, {"id": "b", "value": -1}]}
   ```

3. 启动后会跳到运行详情，看：
   - 「不稳定的步骤」第一次失败，几秒后**自动重试**成功；
   - 停在「等人确认」，点「通过」；
   - 「逐项处理」里 `b` 失败、`a` 成功，结果是 `partial`（部分成功），流程照样走完；
   - 右边「流水账」记录了每一步。
4. 再看「子 Agent」「告警」「系统状态」页面。

这就是整个系统的运作方式：**主 Agent 按流程推动，子 Agent 干活，出错按规则自动处理，需要人的时候等人**。

## 5. 开始干活

1. 读 `AGENTS.md`（10 分钟）：规则摘要。
2. 读 `docs/business/rules.md`：业务规则。
3. 在 `docs/business/agents-backlog.md` 里认领一个子 Agent。
4. 打开 AI 工具，在仓库根目录说：「用 new-agent 技能实现任务清单里的 ⑦ post_matcher」。
5. 完成后按 `docs/standards/ai-collaboration.md` 第 4 节检查 AI 的产出，再「用 ready-to-commit 技能提交」。

## 6. 常见问题

| 现象 | 原因和办法 |
| --- | --- |
| `npm : 无法加载文件 ...npm.ps1，因为在此系统上禁止运行脚本` | 用 `npm.cmd`，或运行 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| 中文变成乱码、`UnicodeDecodeError: 'gbk' codec` | 没设 `PYTHONUTF8=1`，见第 1 节，设完重开终端 |
| 提交时提示「改动了主 Agent（冻结区）」 | 你（或 AI）改了不能改的文件。`git restore` 撤回；确实需要就写变更申请 |
| 提交时提示「提交说明格式不对」 | 按 `类型(范围): 说明` 写，如 `feat(post_matcher): 按帖子 ID 优先匹配` |
| `uv run scripts/check.py` 有一项没过 | 格式问题先 `uv run scripts/check.py --fix`；其他按提示改，或让 AI 修 |
| 端口 8000 / 5173 被占用 | 之前开的窗口没关，关掉；或 `uv run qima-hub dev --port 8001`（前端代理也要改，问架构组） |
| 页面上全是「连不上服务器」 | 后端窗口没开或报错了，看窗口 1 |
| 想清空本机数据重来 | 关掉后端，删 `backend/var/` 文件夹，重新 `uv run qima-hub dev` |
