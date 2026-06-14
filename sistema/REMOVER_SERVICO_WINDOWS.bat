@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Removendo servico NFeDownloaderV86. Execute como Administrador.
call .venv\Scripts\activate.bat 2>nul
python windows_service.py stop >nul 2>nul
python windows_service.py remove
pause
