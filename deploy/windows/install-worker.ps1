# 办公室 Windows 发布电脑：安装执行器。用管理员 PowerShell 运行：
#   powershell -ExecutionPolicy Bypass -File C:\qima-hub\deploy\windows\install-worker.ps1
# 做的事：装依赖（含浏览器自动化）、建 .env、登记「登录后自动启动」的计划任务。
$ErrorActionPreference = "Stop"
$Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Backend = Join-Path $Repo "backend"

Write-Host "▶ 检查 uv 和 git"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw "没有安装 uv：https://docs.astral.sh/uv/" }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw "没有安装 git：https://git-scm.com/" }

Write-Host "▶ 中文和阿语输出不乱码"
[Environment]::SetEnvironmentVariable("PYTHONUTF8", "1", "User")
$env:PYTHONUTF8 = "1"

Write-Host "▶ 启用提交检查（防止有人在这台电脑上直接改代码后提交）"
git -C $Repo config core.hooksPath .githooks

Write-Host "▶ 安装依赖（含 Windows 专用：playwright、yt-dlp、截图识别）"
Push-Location $Backend
uv sync --locked --no-dev --extra windows
Pop-Location

$EnvFile = Join-Path $Backend ".env"
if (-not (Test-Path $EnvFile)) {
    Copy-Item (Join-Path $Backend ".env.example") $EnvFile
    Write-Host "✓ 已创建 $EnvFile，请填写：QIMA_ENV=prod、QIMA_WORKER_ID、QIMA_WORKER_CAPABILITIES=windows、QIMA_SERVER_URL、QIMA_WORKER_TOKEN、QIMA_ALERT_FEISHU_WEBHOOK"
}

Write-Host "▶ 登记计划任务：用户登录后自动启动执行器（比特浏览器需要桌面会话）"
$Run = Join-Path $PSScriptRoot "run-worker.ps1"
$Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-ExecutionPolicy Bypass -WindowStyle Minimized -File `"$Run`""
$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Days 0) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "qima-hub-worker" -Action $Action -Trigger $Trigger -Settings $Settings -Force | Out-Null

Write-Host ""
Write-Host "安装完成。填好 .env 后运行：Start-ScheduledTask -TaskName qima-hub-worker"
Write-Host "电源设置请改为：睡眠「从不」、休眠关闭；比特浏览器保持打开。"
