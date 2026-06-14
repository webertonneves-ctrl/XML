@echo off
cd /d "%~dp0"
python main.py --acao manifestar --max-workers 1
if errorlevel 1 pause
