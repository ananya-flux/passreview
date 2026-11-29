@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" goto setup
".venv\Scripts\python.exe" -c "import yaml, sklearn" >nul 2>&1
if not errorlevel 1 goto run

:setup
echo Pass Review needs Python 3.12 and the project's Python packages.
echo Setup downloads the pinned packages and installs them in this folder's .venv.
choice /c YN /n /m "Set up Pass Review now? [Y/N] "
if errorlevel 2 exit /b 0
if exist ".venv\Scripts\python.exe" goto install
py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 goto create_py
python -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1
if errorlevel 1 goto missing
python -m venv .venv
if errorlevel 1 goto failed
goto install

:create_py
py -3.12 -m venv .venv
if errorlevel 1 goto failed

:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed

:run
".venv\Scripts\python.exe" app\console_server.py %*
if errorlevel 1 goto failed
exit /b 0

:missing
echo Install 64-bit Python 3.12 for Windows, then double-click this file again.
pause
exit /b 1

:failed
echo Pass Review could not finish. The message above describes the problem.
pause
exit /b 1
