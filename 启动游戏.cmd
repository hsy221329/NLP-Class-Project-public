@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
python -B -X utf8 play.py --open
if errorlevel 1 pause
