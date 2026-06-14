@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul
title Importar Saidas 55/65 - Portal GO / ERP

echo ==============================================================
echo IMPORTAR SAIDAS 55/65 - PORTAL NFeWeb / SEFAZ GO / ERP
echo V8.4 - Somente XML completo de venda, modelos 55 e 65
echo ==============================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual nao encontrado. Rode INSTALAR_E_TESTAR.bat primeiro.
    pause
    exit /b 1
)
set "PY=.venv\Scripts\python.exe"

"%PY%" -c "import main; print('Versao:', main.APP_VERSION)"
if errorlevel 1 (
    echo Falha ao validar o sistema.
    pause
    exit /b 1
)

echo Use esta rotina depois de baixar no portal oficial o ZIP/pasta com arquivos de AUTORIZACAO.
echo Se vierem eventos de cancelamento no pacote, eles serao usados para remover/ignorar canceladas.
echo O sistema NAO salva evento e NAO salva resumo nas pastas finais.
echo.

set /p FONTE=Caminho do ZIP, pasta ou XML baixado do Portal/ERP/emissor: 
if "%FONTE%"=="" (
    echo Fonte obrigatoria para importar saidas completas.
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

set /p TODOS=Ignorar filtro de periodo e salvar tudo, separando por mes do XML? S/N [S]: 
set "PERIODO_ARGS=--todos-periodos"
if /I "%TODOS%"=="N" (
    set /p DATA_INICIAL=Data inicial [DD/MM/AAAA]: 
    set /p DATA_FINAL=Data final [DD/MM/AAAA]: 
    set "PERIODO_ARGS="
    if not "!DATA_INICIAL!"=="" set "PERIODO_ARGS=!PERIODO_ARGS! --data-inicial "!DATA_INICIAL!""
    if not "!DATA_FINAL!"=="" set "PERIODO_ARGS=!PERIODO_ARGS! --data-final "!DATA_FINAL!""
)

set "ACAO=saidas"
if not "%CNPJ%"=="" set "ACAO=empresa"

echo.
echo Importando saidas completas 55/65 por fonte externa...
"%PY%" main.py --acao %ACAO% %CNPJ_ARG% %PERIODO_ARGS% --fonte-saidas "%FONTE%"

echo.
echo Finalizado. Verifique:
echo downloads\EMPRESA_CNPJ\MM-AAAA\vendas_modelo_55
echo downloads\EMPRESA_CNPJ\MM-AAAA\vendas_modelo_65
echo reports\relatorio_execucao.xlsx
echo.
pause
