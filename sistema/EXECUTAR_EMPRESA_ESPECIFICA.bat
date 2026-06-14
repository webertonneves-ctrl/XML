@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul
title NF-e Downloader V8 - Empresa Especifica

echo ==============================================================
echo EXECUTAR EMPRESA ESPECIFICA - V8 NOTAS FISCAIS APENAS
echo Salva somente XML completo de compras/vendas modelos 55 e 65
echo ==============================================================

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual nao encontrado. Rode INSTALAR_E_TESTAR.bat primeiro.
    pause
    exit /b 1
)

set "PY=.venv\Scripts\python.exe"

echo.
set /p CNPJ=Informe o CNPJ da empresa: 
if "%CNPJ%"=="" (
    echo CNPJ obrigatorio.
    pause
    exit /b 1
)

echo.
echo Operacao:
echo 1 - entradas DFe              ^(salva somente XML completo 55/65; ignora resumos/eventos^)
echo 2 - importar VENDAS 55/65      ^(portal/ERP/emissor; somente emitidas pela empresa^)
echo 3 - ambos
set /p OPCAO=Escolha: 

if "%OPCAO%"=="1" set "ACAO=empresa"
if "%OPCAO%"=="2" set "ACAO=saidas"
if "%OPCAO%"=="3" set "ACAO=empresa"

if "%ACAO%"=="" (
    echo Opcao invalida.
    pause
    exit /b 1
)

echo.
set /p DATA_INI=Data inicial [Enter = primeiro dia do mes anterior]: 
set /p DATA_FIM=Data final [Enter = ultimo dia do mes anterior]: 

set "DATA_ARG="
if not "%DATA_INI%"=="" set "DATA_ARG=!DATA_ARG! --data-inicial "%DATA_INI%""
if not "%DATA_FIM%"=="" set "DATA_ARG=!DATA_ARG! --data-final "%DATA_FIM%""

set /p TODOS=Ignorar filtro de periodo e considerar todos os periodos? S/N [N]: 
set "TODOS_ARG="
if /I "%TODOS%"=="S" set "TODOS_ARG=--todos-periodos"

echo.
set /p FONTE=Fonte externa de VENDAS 55/65 [opcional]: 
set "FONTE_ARG="
if not "%FONTE%"=="" set "FONTE_ARG=--fonte-xmls "%FONTE%""

echo.
set /p HOMOLOG=Rodar em homologacao? S/N [N]: 
set "HOMOLOG_ARG="
if /I "%HOMOLOG%"=="S" set "HOMOLOG_ARG=--homologacao"

echo.
echo Executando empresa %CNPJ%...
"%PY%" main.py --acao %ACAO% --cnpj "%CNPJ%" %DATA_ARG% %TODOS_ARG% %FONTE_ARG% %HOMOLOG_ARG%

echo.
pause
