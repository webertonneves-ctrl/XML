@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul
title Importar Vendas 55/65 - NF-e Downloader V8.4

echo ==============================================================
echo IMPORTAR VENDAS 55/65 - PORTAL / ERP / EMISSOR
echo V8.4 - salva somente XML completo de venda, modelos 55 e 65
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

echo.
echo Informe a pasta, ZIP ou XML exportado do portal/ERP/emissor contendo as VENDAS.
echo O sistema vai salvar apenas NF-e/NFC-e completas cujo emit/CNPJ seja a empresa cadastrada.
echo Compras, resumos e eventos nao entram nas pastas finais.
echo Eventos de cancelamento apenas servem para excluir/mover notas canceladas.
echo.

set /p FONTE=Caminho da fonte de VENDAS [pasta/ZIP/XML]: 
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
set "PERIODO_ARGS=--todos-periodos"
if /I "%TODOS%"=="N" (
    set /p DATA_INI=Data inicial [DD/MM/AAAA]: 
    set /p DATA_FIM=Data final [DD/MM/AAAA]: 
    set "PERIODO_ARGS="
    if not "!DATA_INI!"=="" set "PERIODO_ARGS=!PERIODO_ARGS! --data-inicial "!DATA_INI!""
    if not "!DATA_FIM!"=="" set "PERIODO_ARGS=!PERIODO_ARGS! --data-final "!DATA_FIM!""
)

set "ACAO=saidas"
if not "%CNPJ%"=="" set "ACAO=empresa"

echo.
echo Importando VENDAS 55/65...
"%PY%" main.py --acao %ACAO% %CNPJ_ARG% %PERIODO_ARGS% --fonte-saidas "%FONTE%"

echo.
echo Finalizado. Verifique:
echo downloads\EMPRESA_CNPJ\MM-AAAA\vendas_modelo_55
echo downloads\EMPRESA_CNPJ\MM-AAAA\vendas_modelo_65
echo reports\relatorio_execucao.xlsx
echo.
pause
