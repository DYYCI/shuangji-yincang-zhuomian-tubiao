@echo off
chcp 65001 >nul
cd /d "%~dp0"

del /F "%~dp0stop.flag" >nul 2>&1
start "" wscript.exe "%~dp0启动-桌面双击切换图标.vbs" "%~dp0"

echo 已启动守护者（无窗口）。
echo 现在双击桌面空白处即可切换桌面图标显隐。
echo 若没反应，看 toggle.log 最后几行。
timeout /t 4 >nul
