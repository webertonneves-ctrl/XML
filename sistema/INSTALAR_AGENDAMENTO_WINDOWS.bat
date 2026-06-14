@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==============================================================
echo INSTALAR TASK SCHEDULER - NF-e Downloader V7
echo Alternativa ao Windows Service.
echo ==============================================================
set /p HORARIO=Horario diario HH:MM [02:00]: 
if "%HORARIO%"=="" set HORARIO=02:00
set PY=%CD%\.venv\Scripts\python.exe
set SCRIPT=%CD%\worker.py
schtasks /Create /TN "NFeDownloaderV7" /SC DAILY /ST %HORARIO% /TR "\"%PY%\" \"%SCRIPT%\" --once" /RL HIGHEST /F
echo.
echo Agendamento criado para %HORARIO%.
pause
