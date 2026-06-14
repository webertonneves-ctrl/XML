@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul
title Importar Vendas 55/65 - V8.4

echo ==============================================================
echo IMPORTAR VENDAS 55/65 - V8.4
echo Fonte externa: portal, ERP, emissor, pasta ou ZIP
echo ==============================================================
echo.
echo Esta rotina importa SOMENTE vendas emitidas pela empresa cadastrada.
echo Compras encontradas no ZIP/pasta serao ignoradas neste modulo.
echo Para compras, use Distribuicao DFe.
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual nao encontrado. Rode INSTALAR_E_TESTAR.bat primeiro.
    pause
    exit /b 1
)

set "PY=.venv\Scripts\python.exe"

set /p FONTE=Informe pasta, ZIP ou XML com as VENDAS 55/65: 
if "%FONTE%"=="" (
    echo Fonte obrigatoria.
    pause
    exit /b 1
)
if not exist "%FONTE%" (
    echo Fonte nao encontrada: "%FONTE%"
    pause
    exit /b 1
)

set /p CNPJ=Processar apenas um CNPJ? [opcional]: 
set "CNPJ_ARG="
if not "%CNPJ%"=="" set "CNPJ_ARG=--cnpj "%CNPJ%""

set /p TODOS=Ignorar filtro de periodo e separar por mes do XML? S/N [S]: 
set "DATA_ARG=--todos-periodos"
if /I "%TODOS%"=="N" (
    set /p DATA_INI=Data inicial [DD/MM/AAAA]: 
    set /p DATA_FIM=Data final [DD/MM/AAAA]: 
    set "DATA_ARG="
    if not "!DATA_INI!"=="" set "DATA_ARG=!DATA_ARG! --data-inicial "!DATA_INI!""
    if not "!DATA_FIM!"=="" set "DATA_ARG=!DATA_ARG! --data-final "!DATA_FIM!""
)

set "ACAO=saidas"
if not "%CNPJ%"=="" set "ACAO=empresa"

"%PY%" main.py --acao %ACAO% %CNPJ_ARG% --fonte-xmls "%FONTE%" %DATA_ARG%

echo.
pause
