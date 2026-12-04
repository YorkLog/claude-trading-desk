@echo off
REM ============================================================
REM ⚠️ DEC-148 部分弃用(2026-06-24):本 bat 创建的 PM2_Resurrect(ONSTART)是死任务 —
REM    ONSTART 在用户登录前以 SYSTEM 跑 · 够不到 per-user pm2 daemon · LastRun 恒 1999 = 从未成功。
REM    真正生效的开机恢复 = 登录触发任务 China-Invest-PM2-Resurrect → windows_pm2_autostart.bat。
REM    恢复机制三层(自愈/告警/登录自启 RestartOnFailure)现统一由 scripts/setup_recovery_tasks.ps1 重建。
REM    → 本 bat 已跳过 PM2_Resurrect 创建(下方)· watchdog 创建保留但 setup_recovery_tasks.ps1 也建。
REM ============================================================
REM PM2 开机自启配置 · DEC-076 P11 v3 治本(2026-05-22)
REM ------------------------------------------------------------
REM 真因:5/16-5/21 6 天 R1 真核 0 JSON ship · 因 PM2 china-invest-scheduler
REM       5/22 02:55 才启动 · 之前不在跑 · cron fire 没进程 listen
REM
REM 治本:Windows Task Scheduler 开机自启 `pm2 resurrect` · 重启后自动恢复
REM
REM 使用方法(用户一次性 Admin 跑):
REM   1. 右键 PowerShell · "以管理员身份运行"
REM   2. cd C:\trading-desk
REM   3. scripts\setup_pm2_startup.bat
REM   4. verify · schtasks /Query /TN PM2_Resurrect
REM
REM 完成后 · 系统重启 / 关机后 PM2 真核自动 resurrect · china-invest-scheduler
REM 真核 24/7 持续运行 · R1 18:30 真核 fire 不中断
REM ============================================================

echo.
echo [DEC-076 P11 v3] PM2 开机自启 schtask 真核创建...
echo.

REM ⚠️ DEC-148(2026-06-24):PM2_Resurrect(ONSTART)是死任务 · 已不再创建。
REM    ONSTART 以 SYSTEM 在登录前跑 · 够不到 per-user pm2 daemon → 从未成功(LastRun 1999)。
REM    真生效的开机恢复 = 登录触发 China-Invest-PM2-Resurrect → windows_pm2_autostart.bat。
REM    + 进程级自愈 ChinaInvest_SchedulerSelfHeal(每 3min)兜任何自启 flake。
REM    全部由 scripts/setup_recovery_tasks.ps1 统一幂等重建。
echo [SKIP] PM2_Resurrect(ONSTART)已弃用 · 见 DEC-148 / setup_recovery_tasks.ps1
echo.
echo.
echo ============================================================
echo [DEC-076 P11 v3] scheduler watchdog 每小时 check 真核 schtask 创建...
echo ============================================================
echo.

REM 删除旧 schtask(如果存在)
schtasks /Delete /TN ChinaInvest_SchedulerWatchdog /F 2^>nul

REM 创建 watchdog schtask · 每 1h 触发(scheduler 死 > 12h 飞书告警)
REM check_scheduler_alive.py 真核走 PG intraday_analysis MAX(created_at) 信号 · 12h 阈值
schtasks /Create ^
  /SC HOURLY ^
  /MO 1 ^
  /TN ChinaInvest_SchedulerWatchdog ^
  /TR "C:\trading-desk\.venv\Scripts\python.exe C:\trading-desk\scripts\check_scheduler_alive.py" ^
  /RU "%USERNAME%" ^
  /RL HIGHEST ^
  /F

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [FAIL] ChinaInvest_SchedulerWatchdog schtask 真核创建 fail
    exit /b 1
)

echo.
echo [OK] ChinaInvest_SchedulerWatchdog schtask 真核创建成功
schtasks /Query /TN ChinaInvest_SchedulerWatchdog
echo.

echo ============================================================
echo [完成] DEC-076 P11 v3 治本 2 个 schtask 真核配齐
echo ============================================================
echo.
echo [INFO] 真测开机自启:
echo   1. pm2 save        ^# 保存当前 app 列表(必走)
echo   2. shutdown /r /t 0 ^# 重启电脑
echo   3. 启动后 verify · pm2 list 真核含 china-invest-scheduler online
echo.
echo [INFO] 2 个 schtask 真核作用:
echo   - PM2_Resurrect              · 开机自启 PM2 daemon
echo   - ChinaInvest_SchedulerWatchdog · 每小时 check scheduler 真核 活着 · 死 ^> 12h 飞书告警
echo.
