@echo off
setlocal
chcp 65001 >nul
call "%~dp0启动实验室.bat" --check %*
exit /b %ERRORLEVEL%
