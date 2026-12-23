// 冻结区。给人看的格式：时间一律按沙特时间显示，状态一律显示中文。

const RIYADH_FORMAT = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Riyadh',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hour12: false,
})

/** 后端返回的时间（UTC，可能不带 Z）→ 沙特时间文字：2026/12/22 21:30:05 */
export function formatRiyadh(value: string | null | undefined): string {
  if (!value) return '-'
  const text = /[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`
  const date = new Date(text)
  if (Number.isNaN(date.getTime())) return value
  return RIYADH_FORMAT.format(date)
}

export function fromNow(value: string | null | undefined, now: Date = new Date()): string {
  if (!value) return '-'
  const text = /[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`
  const seconds = Math.round((now.getTime() - new Date(text).getTime()) / 1000)
  if (seconds < 60) return '刚刚'
  if (seconds < 3600) return `${Math.floor(seconds / 60)} 分钟前`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} 小时前`
  return `${Math.floor(seconds / 86400)} 天前`
}

type TagType = 'primary' | 'success' | 'info' | 'warning' | 'danger'

export const RUN_STATUS: Record<string, { label: string; type: TagType }> = {
  running: { label: '运行中', type: 'primary' },
  waiting_human: { label: '等人处理', type: 'warning' },
  succeeded: { label: '已完成', type: 'success' },
  failed: { label: '失败', type: 'danger' },
  cancelled: { label: '已取消', type: 'info' },
}

export const JOB_STATUS: Record<string, { label: string; type: TagType }> = {
  queued: { label: '排队中', type: 'info' },
  running: { label: '执行中', type: 'primary' },
  waiting: { label: '等待中', type: 'warning' },
  waiting_human: { label: '等人处理', type: 'warning' },
  uncertain: { label: '结果不确定', type: 'warning' },
  succeeded: { label: '成功', type: 'success' },
  failed: { label: '失败', type: 'danger' },
  cancelled: { label: '已取消', type: 'info' },
  skipped: { label: '已跳过', type: 'info' },
}

export const ALERT_LEVEL: Record<string, { label: string; type: TagType }> = {
  info: { label: '通知', type: 'info' },
  warning: { label: '警告', type: 'warning' },
  error: { label: '错误', type: 'danger' },
  critical: { label: '严重', type: 'danger' },
}

export const ERROR_KIND: Record<string, string> = {
  retryable: '临时问题（会自动重试）',
  not_ready: '条件还没满足（稍后再查）',
  needs_human: '需要人处理',
  uncertain: '结果不确定（不会重发）',
  page_changed: '页面可能改版了',
  fatal: '无法自动恢复',
  cancelled: '已停止',
  crash: '程序出错',
  timeout: '超时',
  lost: '执行器失联',
  invalid_output: '返回结果不合规',
  invalid_input: '输入不合规',
  agent_missing: '执行器上没有这个子 Agent',
}

export const RUNS_ON: Record<string, string> = {
  server: '服务器',
  windows: 'Windows 发布电脑',
  signal: '等待信号',
}

export const SIDE_EFFECTS: Record<string, string> = {
  none: '只读',
  internal: '写数据库',
  external: '有外部动作',
}

export function statusOf(map: Record<string, { label: string; type: TagType }>, key: string) {
  return map[key] ?? { label: key, type: 'info' as TagType }
}
