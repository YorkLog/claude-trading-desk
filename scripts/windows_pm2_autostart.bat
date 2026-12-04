@echo off
chcp 65001 >nul 2>&1
setlocal

set LOG=C:\trading-desk\.state\pm2_autostart.log
set PM2=C:\Users\you\AppData\Roaming\npm\pm2.cmd
set PATH=C:\Program Files\nodejs;C:\Users\you\AppData\Roaming\npm;%PATH%

echo [%date% %time%] PM2 autostart triggered >> %LOG% 2>&1

call "%PM2%" ping >> %LOG% 2>&1

ping 127.0.0.1 -n 2 >nul

call "%PM2%" resurrect >> %LOG% 2>&1

echo [%date% %time%] PM2 autostart done >> %LOG% 2>&1

endlocal
