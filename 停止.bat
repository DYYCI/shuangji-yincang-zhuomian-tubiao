@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem 先放停止标记，守护脚本看到后就不再重启
echo stop> "%~dp0stop.flag"

if exist pid.txt (
  set /p PID=<pid.txt
)
if defined PID taskkill /F /PID %PID% >nul 2>&1

powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"name='pythonw.exe'\" | Where-Object { $_.CommandLine -like '*DesktopIconToggle*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>&1

echo 已停止（守护者会在几秒内自行退出）。
timeout /t 3 >nul
