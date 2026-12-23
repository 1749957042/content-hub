#!/usr/bin/env bash
# 每天备份数据库（crontab：0 1 * * * 即 UTC 01:00 = 沙特 04:00）。保留 14 天。
# 建议再把 /opt/qima-hub/backups 同步一份到别的机器。
set -euo pipefail

DIR=/opt/qima-hub/backups
mkdir -p "$DIR"
FILE="$DIR/qima_hub-$(date -u +%Y%m%d-%H%M).dump"
pg_dump --format=custom --no-owner --dbname=qima_hub --file="$FILE"
find "$DIR" -name 'qima_hub-*.dump' -mtime +14 -delete
echo "备份完成：$FILE（$(du -h "$FILE" | cut -f1)）"
