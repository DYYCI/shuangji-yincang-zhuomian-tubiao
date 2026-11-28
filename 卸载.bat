@echo off
chcp 65001 >nul
call "%~dp0停止.bat"
del /F "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\DesktopIconToggle.bat" >nul 2>&1
del /F "%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\DesktopIconToggle.vbs" >nul 2>&1
echo 已停止后台服务并移除开机启动项。
echo 程序文件仍保留在本目录，需要时重新运行「开机自启-安装.bat」。
timeout /t 3 >nul
