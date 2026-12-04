# 作战面板启动脚本(DEC-283 D6-1 · S3 · 0-LLM · 只读)
#
# 用法(在仓库根或任意目录):
#   powershell -NoProfile -ExecutionPolicy Bypass -File C:\trading-desk\scripts\desk\start_panel.ps1          # 前台跑 · Ctrl+C 停
#   powershell -NoProfile -ExecutionPolicy Bypass -File C:\trading-desk\scripts\desk\start_panel.ps1 -Check   # 只探活(exit 0 活 / 1 死)
#
# 常驻请用 pm2 条目:pm2 start scripts/desk/panel.ecosystem.config.js ; pm2 save(app 名 china-invest-desk-panel)
# 浏览器开 http://127.0.0.1:8765 · 端口与参数的单一真相 = src/desk_panel/health.py + scripts/desk/panel.py::STREAMLIT_FLAGS
# 只读:panel.py 建连接前写 PGOPTIONS=-c default_transaction_read_only=on;这里再设一次是双保险(子进程继承)。
param([switch]$Check)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$py = Join-Path $root '.venv\Scripts\python.exe'
Set-Location $root
if ($Check) {
    & $py (Join-Path $root 'scripts\desk\panel_health.py')
    exit $LASTEXITCODE
}
$env:PGOPTIONS = '-c default_transaction_read_only=on'
$env:PYTHONIOENCODING = 'utf-8'
& $py (Join-Path $root 'scripts\desk\panel.py')
exit $LASTEXITCODE
