@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==============================================================
echo INSTALAR WINDOWS SERVICE - NF-e Downloader V7
echo Execute este BAT como Administrador.
echo ==============================================================
call .venv\Scripts\activate.bat
pip install pywin32
python windows_service.py stop >nul 2>nul
python windows_service.py remove >nul 2>nul
python windows_service.py --startup auto install
python windows_service.py start
echo.
echo Serviço instalado/iniciado: NFeDownloaderV7
pause
