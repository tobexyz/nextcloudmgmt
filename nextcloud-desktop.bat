@echo off
rem Opens the toolkit in a desktop window. On the first start it prepares a
rem private Python environment (folder "venv") with everything the toolkit needs.
cd /d "%~dp0"
if exist venv\Scripts\pythonw.exe goto run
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
start "" venv\Scripts\pythonw.exe nextcloud_tool.py --desktop %*
exit /b 0
:failed
rmdir /s /q venv 2>nul
echo Could not prepare the toolkit. Check the internet connection and try again.
pause
exit /b 1
