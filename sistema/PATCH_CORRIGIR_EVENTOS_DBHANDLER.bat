@echo off
chcp 65001 >nul
title Patch V7.4 - Corrigir DBHandler eventos

set "BASE=%~dp0"
set "ORIGEM=%BASE%patch_files\database\db_handler.py"
set "DESTINO_DIR=%BASE%database"
set "DESTINO=%DESTINO_DIR%\db_handler.py"
set "DB=%DESTINO_DIR%\nfe_downloader.db"
set "BACKUP_DIR=%DESTINO_DIR%\backups"
set "PYLOCAL=%BASE%.venv\Scripts\python.exe"

echo ======================================================
echo PATCH V7.4 - CORRIGIR EVENTOS / DBHANDLER
echo ======================================================
echo.
echo Pasta do sistema: %BASE%
echo Arquivo origem:    %ORIGEM%
echo Arquivo destino:   %DESTINO%
echo Banco preservado:  %DB%
echo.

if not exist "%ORIGEM%" (
    echo ERRO: arquivo de patch nao encontrado.
    echo "%ORIGEM%"
    pause
    exit /b 1
)

if not exist "%DESTINO_DIR%" (
    echo ERRO: pasta database nao encontrada.
    echo Execute este patch dentro da pasta raiz do sistema.
    pause
    exit /b 1
)

if not exist "%DB%" (
    echo ATENCAO: banco nfe_downloader.db nao encontrado em:
    echo "%DB%"
    echo O patch continuara porque ele altera apenas o arquivo Python db_handler.py.
    echo.
)

if not exist "%BACKUP_DIR%" mkdir "%BACKUP_DIR%"

if exist "%DESTINO%" (
    for /f "tokens=1-4 delims=/ " %%a in ("%date%") do set "DATA=%%d%%b%%c"
    for /f "tokens=1-3 delims=:, " %%a in ("%time%") do set "HORA=%%a%%b%%c"
    set "HORA=%HORA: =0%"
    copy /Y "%DESTINO%" "%BACKUP_DIR%\db_handler_antes_patch_v7_4.bak.py" >nul
    echo Backup criado: "%BACKUP_DIR%\db_handler_antes_patch_v7_4.bak.py"
)

echo.
echo Aplicando correcao...
copy /Y "%ORIGEM%" "%DESTINO%" >nul
if errorlevel 1 (
    echo ERRO ao copiar db_handler.py.
    pause
    exit /b 1
)

echo Removendo cache Python antigo...
if exist "%BASE%database\__pycache__" rmdir /s /q "%BASE%database\__pycache__"
if exist "%BASE%__pycache__" rmdir /s /q "%BASE%__pycache__"

echo.
echo Validando patch...
if exist "%PYLOCAL%" (
    call "%PYLOCAL%" -c "from database.db_handler import DBHandler; print('evento_salvo_existe:', hasattr(DBHandler, 'evento_salvo_existe'))"
) else (
    py -3.11 -c "from database.db_handler import DBHandler; print('evento_salvo_existe:', hasattr(DBHandler, 'evento_salvo_existe'))"
)

echo.
echo ======================================================
echo PATCH APLICADO.
echo O banco nfe_downloader.db e a pasta downloads NAO foram alterados.
echo Rode novamente o sistema.
echo ======================================================
pause
