## 这次改了什么

<!-- 一两句话。例：TikTok 发布上传前先核对封面，对不上就不提交 -->

## 对应哪个需求

<!-- 例：A7 发布稳定 / docs/business/requirements.md 的 A4 -->

## 改动范围（勾选）

- [ ] 只改了我负责的子 Agent（`backend/src/qima_hub/agents/<名字>/`）
- [ ] 改了业务接口或页面（`api/business/`、`frontend/src/features/`）
- [ ] 改了**评审区**（流程 YAML、业务表、外部服务、规范文档）→ 需要架构组批准
- [ ] 改了**冻结区**（主 Agent）→ 必须先有架构组批准的变更申请：<!-- docs/change-requests/xxx.md -->

## 自查（全部打勾才能提交评审）

- [ ] 本机运行 `uv run scripts/check.py` 全部通过
- [ ] 子 Agent 的 `AGENT.md` 已经同步更新（职责、输入输出、出错处理）
- [ ] 新增的配置项已写进 `backend/.env.example`，没有把密钥写进代码
- [ ] 有外部动作（发布、写飞书、发消息）的地方：预览模式（`ctx.dry_run`）下不会真的执行
- [ ] 没有违反 `docs/business/rules.md` 里的业务规则（发布文字、时间、不伪装、不推翻人工确认……）

## 怎么验证的

<!-- 例：uv run qima-hub agent run tiktok_publisher --input '{...}'（预览模式）输出截图 -->

## 用了哪个 AI 工具（Claude Code / Codex / 其他 / 没用）

<!-- 方便出了问题回溯 -->
