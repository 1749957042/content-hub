#!/usr/bin/env bash
# systemd 服务异常退出时调用（qima-hub-alert@.service）：直接发飞书，不依赖主 Agent 和数据库。
set -euo pipefail

SERVICE="${1:-未知服务}"
ENV_FILE=/opt/qima-hub/app/backend/.env
WEBHOOK=$(grep -E '^QIMA_ALERT_FEISHU_WEBHOOK=' "$ENV_FILE" | cut -d= -f2- || true)
KEYWORD=$(grep -E '^QIMA_ALERT_KEYWORD=' "$ENV_FILE" | cut -d= -f2- || true)
[ -z "$WEBHOOK" ] && exit 0

TAIL=$(journalctl -u "$SERVICE" -n 15 --no-pager 2>/dev/null | tail -n 15 | sed 's/"/\\"/g' | tr '\n' ' ' | cut -c1-1500)
TEXT="${KEYWORD} 【严重】服务 ${SERVICE} 异常退出，systemd 正在自动重启。最后的日志：${TAIL}"

curl -sS -m 10 -H 'Content-Type: application/json' \
  -d "{\"msg_type\":\"text\",\"content\":{\"text\":\"${TEXT}\"}}" \
  "$WEBHOOK" >/dev/null || true
