@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==============================================================
echo  INSTALAR WINDOWS SERVICE - NF-e Downloader V8.6
echo  Execute este BAT como Administrador.
echo ==============================================================
echo.
echo O servico sera instalado com inicializacao automatica (STARTUP AUTO).
echo Ele consultara todas as empresas 1 vez por dia no horario configurado.
echo Backup automatico diario tambem sera executado pelo servico.
echo.
call .venv\Scripts\activate.bat 2>nul
pip install pywin32 -q
python windows_service.py stop >nul 2>nul
python windows_service.py remove >nul 2>nul
python windows_service.py --startup auto install
python windows_service.py start
echo.
echo Servico instalado e iniciado: NFeDownloaderV86
echo Para verificar: services.msc -^> NF-e Downloader V8.6 PRO
pause
