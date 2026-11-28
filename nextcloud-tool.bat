@echo off
rem Starts the guided menu. On the first start it prepares a private Python
rem environment (folder "venv") with everything the toolkit needs.
cd /d "%~dp0"
chcp 65001 >nul
if exist venv\Scripts\python.exe goto run
where python >nul 2>nul
if errorlevel 1 (
    echo Python 3 is missing. Please install it from https://www.python.org/downloads/ and try again.
    pause
    exit /b 1
)
echo First start: preparing the toolkit, this takes a minute ...
python -m venv venv
if errorlevel 1 goto failed
venv\Scripts\python.exe -m pip install --quiet --upgrade pip
venv\Scripts\python.exe -m pip install --quiet -r requirements.txt
if errorlevel 1 goto failed
:run
set PYTHONUTF8=1
venv\Scripts\python.exe nextcloud_tool.py %*
pause
exit /b 0
:failed
rmdir /s /q venv 2>nul
echo Could not prepare the toolkit. Check the internet connection and try again.
pause
exit /b 1
