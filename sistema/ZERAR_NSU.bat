@echo off
chcp 65001 >nul
setlocal EnableExtensions
title Zerar NSU - NF-e Downloader

echo ====================================================
echo ZERAR NSU - NF-e Downloader
echo ====================================================
echo.

REM Pasta raiz onde este BAT esta salvo.
set "BASE=%~dp0"
REM Remove a barra final para evitar o bug: C:\pasta\ vira C:\pasta" no argv do Python.
if "%BASE:~-1%"=="\" set "BASE=%BASE:~0,-1%"

set "PYLOCAL=%BASE%\.venv\Scripts\python.exe"
set "SCRIPT=%BASE%\tools\zerar_nsu.py"

echo Pasta base: "%BASE%"
echo Script:     "%SCRIPT%"
echo.

if not exist "%SCRIPT%" (
    echo ERRO: nao encontrei o arquivo:
    echo "%SCRIPT%"
    echo.
    echo Coloque este BAT na raiz do sistema e mantenha a pasta tools junto dele.
    pause
    exit /b 1
)

if exist "%PYLOCAL%" (
    echo Usando Python local: "%PYLOCAL%"
    echo.
    call "%PYLOCAL%" "%SCRIPT%" --base "%BASE%"
    goto fim
)

py -3.11 --version >nul 2>&1
if not errorlevel 1 (
    echo Usando Python Launcher: py -3.11
    echo.
    py -3.11 "%SCRIPT%" --base "%BASE%"
    goto fim
)

python --version >nul 2>&1
if not errorlevel 1 (
    echo Usando Python do PATH: python
    echo.
    python "%SCRIPT%" --base "%BASE%"
    goto fim
)

echo ERRO: Python nao encontrado.
echo Instale Python 3.11 ou rode INSTALAR_E_TESTAR.bat primeiro.

:fim
echo.
pause
