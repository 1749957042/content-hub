# 更新 Windows 执行器的代码（和服务器部署同一个版本）。不要在这台电脑上直接改代码。
#   powershell -ExecutionPolicy Bypass -File C:\qima-hub\deploy\windows\update-worker.ps1 [版本标签]
param([string]$Ref = "origin/main")
$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$env:PYTHONUTF8 = "1"

$Dirty = git -C $Repo status --porcelain --untracked-files=no
if ($Dirty) {
    Write-Host "✗ 这台电脑上的代码被直接改过，先找架构组处理："
    git -C $Repo status --short
    exit 1
}

Write-Host "▶ 停止执行器（正在跑的任务会被中断，主 Agent 会按失联处理，不会重复发布）"
Stop-ScheduledTask -TaskName "qima-hub-worker" -ErrorAction SilentlyContinue
Get-Process -Name "uv", "python" -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$Repo*" } | Stop-Process -Force

Write-Host "▶ 拉代码：$Ref"
git -C $Repo fetch --tags --prune origin
git -C $Repo checkout --detach $Ref

Write-Host "▶ 安装依赖"
Push-Location (Join-Path $Repo "backend")
uv sync --locked --no-dev --extra windows
Pop-Location

Write-Host "▶ 启动执行器"
Start-ScheduledTask -TaskName "qima-hub-worker"
Write-Host "完成：$(git -C $Repo describe --tags --always)。到「系统状态」页面确认这台执行器在线、版本和服务器一致。"
