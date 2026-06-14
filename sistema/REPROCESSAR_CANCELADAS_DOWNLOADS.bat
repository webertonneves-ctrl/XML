@echo off
chcp 65001 >nul
title Reprocessar canceladas - NF-e Downloader

set "BASE=%~dp0"
set "PYLOCAL=%BASE%.venv\Scripts\python.exe"
set "SCRIPT=%BASE%tools\reprocessar_canceladas_downloads.py"

echo ====================================================
echo REPROCESSAR CANCELADAS - NF-e Downloader V8.3
echo ====================================================
echo.

if not exist "%SCRIPT%" (
    echo ERRO: script nao encontrado:
    echo "%SCRIPT%"
    pause
    exit /b 1
)

set /p CNPJ="CNPJ especifico [Enter = todos]: "
set /p SIMULAR="Simular antes sem mover arquivos? S/N [S]: "
if "%SIMULAR%"=="" set "SIMULAR=S"

set "ARGS=--base "%BASE%""
if not "%CNPJ%"=="" set "ARGS=%ARGS% --cnpj "%CNPJ%""
if /I "%SIMULAR%"=="S" set "ARGS=%ARGS% --dry-run"

if exist "%PYLOCAL%" (
    call "%PYLOCAL%" "%SCRIPT%" %ARGS%
) else (
    py -3.11 "%SCRIPT%" %ARGS%
)

echo.
pause
