@echo off
chcp 65001 >nul
cd /d "%~dp0"

del /F "%~dp0stop.flag" >nul 2>&1

set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
> "%STARTUP%\DesktopIconToggle.bat" echo @echo off
>> "%STARTUP%\DesktopIconToggle.bat" echo start "" wscript.exe "%~dp0启动-桌面双击切换图标.vbs" "%~dp0"

if errorlevel 1 (
  echo 安装失败，请检查启动目录权限。
) else (
  echo 已加入开机启动项：Startup\DesktopIconToggle.bat
)

start "" wscript.exe "%~dp0启动-桌面双击切换图标.vbs" "%~dp0"
echo 本次已立即启动（守护者模式：pythonw 意外退出会自动拉起）。
timeout /t 3 >nul
