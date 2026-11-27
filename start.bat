@echo off
title Viral Structure Workbench
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 goto NOPY

python -c "import openai, httpx" >nul 2>nul
if errorlevel 1 (
    echo Installing dependencies, first run only...
    python -m pip install -r requirements.txt
)

echo Starting workbench at http://127.0.0.1:8787
python run_all.py
pause
exit /b 0

:NOPY
echo [ERROR] Python not found. Please install Python 3.10+ first.
echo https://www.python.org/downloads/
echo Remember to check "Add python.exe to PATH" during installation.
pause
exit /b 1
