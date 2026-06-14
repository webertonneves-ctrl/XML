@echo off
chcp 65001 >nul
title Gerenciar Bloqueios SEFAZ - NF-e Downloader

echo ====================================================
echo GERENCIAR BLOQUEIOS SEFAZ - NF-e Downloader V8.2
echo ====================================================
echo.

set "BASE=%~dp0"
set "PYLOCAL=%BASE%.venv\Scripts\python.exe"
set "SCRIPT=%BASE%tools\gerenciar_bloqueios_sefaz.py"

if not exist "%SCRIPT%" (
    echo ERRO: script nao encontrado:
    echo "%SCRIPT%"
    pause
    exit /b 1
)

if exist "%PYLOCAL%" (
    call "%PYLOCAL%" "%SCRIPT%" "%BASE%"
    goto fim
)

py -3.11 --version >nul 2>&1
if not errorlevel 1 (
    py -3.11 "%SCRIPT%" "%BASE%"
    goto fim
)

python --version >nul 2>&1
if not errorlevel 1 (
    python "%SCRIPT%" "%BASE%"
    goto fim
)

echo ERRO: Python nao encontrado. Rode INSTALAR_E_TESTAR.bat primeiro.

:fim
echo.
pause
