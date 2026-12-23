# 启动 Windows 执行器（计划任务 qima-hub-worker 调用它；也可以双击运行）。
# 执行器意外退出会在 10 秒后自动重启；窗口关掉就停了。
$Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Backend = Join-Path $Repo "backend"
$env:PYTHONUTF8 = "1"
$Host.UI.RawUI.WindowTitle = "QIMA 执行器（不要关闭）"
Set-Location $Backend

while ($true) {
    Write-Host "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') 启动执行器"
    uv run --no-dev qima-hub worker
    Write-Host "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') 执行器退出（代码 $LASTEXITCODE），10 秒后重启。要停止请关闭这个窗口。"
    Start-Sleep -Seconds 10
}
