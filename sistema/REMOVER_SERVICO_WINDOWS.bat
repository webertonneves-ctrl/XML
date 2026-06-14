@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Removendo serviço NFeDownloaderV7. Execute como Administrador.
call .venv\Scripts\activate.bat
python windows_service.py stop
python windows_service.py remove
pause
