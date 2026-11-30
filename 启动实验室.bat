@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "CARLAB_PYTHON="
set "CARLAB_PY_ARGS="
if not exist "%~dp0runtime_probe.py" (
  echo 部署文件不完整。请先完整解压学生包，再运行本文件。
  set "CARLAB_EXIT=1"
  goto :finish
)
if exist "%~dp0.venv\Scripts\python.exe" call :try_python "%~dp0.venv\Scripts\python.exe"
if defined CARLAB_PYTHON goto :launch
py -3.12 "%~dp0runtime_probe.py" --quiet >nul 2>&1
if not errorlevel 1 (
  set "CARLAB_PYTHON=py"
  set "CARLAB_PY_ARGS=-3.12"
  goto :launch
)
for /f "delims=" %%P in ('where.exe python.exe 2^>nul') do call :try_python "%%P"
if defined CARLAB_PYTHON goto :launch
call :try_python "%LocalAppData%\Programs\Python\Python312\python.exe"
call :try_python "%ProgramFiles%\Python312\python.exe"
call :try_python "%ProgramFiles%\Python 3.12\python.exe"
if defined CARLAB_PYTHON goto :launch
echo 未找到可用的 Python 3.12 64 位解释器。
echo 请先安装 Python 3.12 的 Windows installer 64-bit，并勾选 Add python.exe to PATH。
echo 安装完成后关闭本窗口，重新双击“启动实验室.bat”。
echo 也可先打开“学生部署说明.html”查看步骤。
set "CARLAB_EXIT=1"
goto :finish

:try_python
if defined CARLAB_PYTHON exit /b 0
if not exist "%~1" exit /b 1
if /i "%~dp1"=="%LocalAppData%\Microsoft\WindowsApps\" exit /b 1
"%~1" "%~dp0runtime_probe.py" --quiet >nul 2>&1
if errorlevel 1 exit /b 1
set "CARLAB_PYTHON=%~1"
set "CARLAB_PY_ARGS="
exit /b 0

:launch
"%CARLAB_PYTHON%" %CARLAB_PY_ARGS% "%~dp0launcher.py" %*
set "CARLAB_EXIT=%ERRORLEVEL%"

:finish
if not defined CARLAB_NO_PAUSE (
  if not "%CARLAB_EXIT%"=="0" pause
  if "%CARLAB_EXIT%"=="0" if /i "%~1"=="--check" pause
)
exit /b %CARLAB_EXIT%
