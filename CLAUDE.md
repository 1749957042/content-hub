# Claude Code 说明

本项目的规则只维护一份，在 `AGENTS.md`（Codex 和 Claude Code 共用）。下面这行会把它完整引入：

@AGENTS.md

## Claude Code 专用

- 项目技能在 `.claude/skills/`（和 `.agents/skills/` 内容相同，由 `scripts/sync_ai_config.py` 同步，不要只改其中一边）。
- `.claude/settings.json` 里配置了守护钩子：改冻结区、读 `.env`、跳过检查的命令会被直接拦下。被拦下时按提示处理，不要尝试其他方式绕过。
- 个人偏好写在 `CLAUDE.local.md`（不提交），不要改本文件。
