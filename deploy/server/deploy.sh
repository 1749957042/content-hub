#!/usr/bin/env bash
# 部署到服务器：只从仓库拉代码，不在服务器上改代码。
#   deploy.sh            部署 main 最新代码
#   deploy.sh v2027.01.05  部署指定版本（回滚也用它）
# 任何一步失败就停下，不会重启服务。
set -euo pipefail

APP=/opt/qima-hub/app
REF="${1:-origin/main}"
export PYTHONUTF8=1
export PATH="$HOME/.local/bin:$PATH"

step() { echo; echo "▶ $*"; }

cd "$APP"
step "拉代码：$REF"
git fetch --tags --prune origin
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo "✗ 服务器上的代码被直接改过（git status 不干净），先找架构组处理，不要覆盖："
  git status --short
  exit 1
fi
git checkout --detach "$REF"
echo "  版本：$(git describe --tags --always)"

step "检查主 Agent（冻结区）指纹"
uv run --no-project python scripts/guard.py check

step "安装后端依赖（按 uv.lock）"
cd "$APP/backend"
uv sync --locked --no-dev

step "升级数据库"
uv run --no-dev qima-hub db upgrade

step "检查流程定义"
uv run --no-dev qima-hub flow check

step "构建前端"
cd "$APP/frontend"
npm ci --no-audit --no-fund
npm run build

step "重启服务"
sudo systemctl restart qima-hub-api
sleep 3
sudo systemctl restart qima-hub-engine
sudo systemctl restart qima-hub-worker

step "健康检查"
for i in $(seq 1 10); do
  if curl -fsS http://127.0.0.1:18150/api/health >/dev/null; then
    echo "  ✓ 接口正常"
    break
  fi
  [ "$i" = 10 ] && { echo "✗ 接口 30 秒内没起来：journalctl -u qima-hub-api -n 50"; exit 1; }
  sleep 3
done
systemctl is-active --quiet qima-hub-engine && echo "  ✓ 主 Agent 正常" || { echo "✗ 主 Agent 没起来"; exit 1; }
systemctl is-active --quiet qima-hub-worker && echo "  ✓ 服务器执行器正常" || { echo "✗ 服务器执行器没起来"; exit 1; }

echo
echo "部署完成：$(git -C "$APP" describe --tags --always)。别忘了更新 Windows 执行器（deploy/windows/update-worker.ps1）。"
