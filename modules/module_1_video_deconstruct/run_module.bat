@echo off
title 单模块启动
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 goto NOPY

echo.
echo  正在启动本模块，浏览器马上自动打开...
echo.
python start.py
echo.
echo  已停止，可以关掉这个窗口。
pause
exit /b 0

:NOPY
echo.
echo  [错误] 没找到 Python，请先安装 Python 3.10 或更高版本。
echo  安装时勾选 "Add python.exe to PATH"。
echo.
pause
exit /b 1
