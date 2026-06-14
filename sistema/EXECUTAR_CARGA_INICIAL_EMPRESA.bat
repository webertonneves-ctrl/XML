@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul
title NF-e Downloader V8.2 - Carga Inicial Empresa

echo ==============================================================
echo CARGA INICIAL EMPRESA - V8.2
echo Busca via Distribuicao DFe desde 01/01/2026 ate hoje
echo Salva SOMENTE XML completo modelos 55 e 65; resumos viram pendencia
echo ============================================================== 
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual nao encontrado. Rode INSTALAR_E_TESTAR.bat primeiro.
    pause
    exit /b 1
)

set "PY=.venv\Scripts\python.exe"

set /p CNPJ=Informe o CNPJ da empresa: 
if "%CNPJ%"=="" (
    echo CNPJ obrigatorio.
    pause
    exit /b 1
)

echo.
set /p DATA_HIST=Data inicio historico [Enter = 01/01/2026]: 
if "%DATA_HIST%"=="" set "DATA_HIST=01/01/2026"

echo.
echo Fonte externa OPCIONAL para XMLs completos de vendas/compras ja baixados do portal/ERP/emissor.
set /p FONTE=Fonte externa [opcional]: 
set "FONTE_ARG="
if not "%FONTE%"=="" set "FONTE_ARG=--fonte-xmls "%FONTE%""

echo.
set /p HOMOLOG=Rodar em homologacao? S/N [N]: 
set "HOMOLOG_ARG="
if /I "%HOMOLOG%"=="S" set "HOMOLOG_ARG=--homologacao"

echo.
echo Executando carga inicial do CNPJ %CNPJ% desde %DATA_HIST%...
"%PY%" main.py --acao empresa --cnpj "%CNPJ%" --carga-inicial --data-inicio-historico "%DATA_HIST%" %FONTE_ARG% %HOMOLOG_ARG%

echo.
echo Finalizado. Confira:
echo - downloads
echo - reports\relatorio_execucao.xlsx
echo - logs\nfe_downloader.log
pause
