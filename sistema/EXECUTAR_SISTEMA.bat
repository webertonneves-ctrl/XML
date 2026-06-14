@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul
title NF-e Downloader V8 - Notas Fiscais Apenas

echo ==============================================================
echo EXECUTAR NF-e Downloader - V8.2 CARGA INICIAL + NOTAS FISCAIS APENAS
echo Salva somente XML completo de compras/vendas modelos 55 e 65
echo Nao salva resumos, eventos, cancelamentos ou outros XMLs tecnicos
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
echo Acoes disponiveis:
echo 1 - entradas DFe              ^(busca SEFAZ, salva somente XML completo 55/65; ignora resumos/eventos^)
echo 2 - importar XMLs completos   ^(pasta/ZIP/XML do portal, ERP ou emissor; compras e vendas^)
echo 3 - ambos                     ^(DFe + fonte externa, se informada^)
echo 4 - empresa especifica        ^(processa apenas um CNPJ^)
echo 5 - atualizar_todos           ^(somente sincronizacao NSU DFe; ignora resumos/eventos^)
echo 6 - carga inicial empresa      ^(desde 01/01/2026 ate hoje^)
echo.
set /p OPCAO=Escolha a opcao: 

if "%OPCAO%"=="1" set "ACAO=entradas"
if "%OPCAO%"=="2" set "ACAO=saidas"
if "%OPCAO%"=="3" set "ACAO=ambos"
if "%OPCAO%"=="4" set "ACAO=empresa"
if "%OPCAO%"=="5" set "ACAO=atualizar_todos"
if "%OPCAO%"=="6" set "ACAO=empresa"

if "%ACAO%"=="" (
    echo Opcao invalida.
    pause
    exit /b 1
)

set "CNPJ_ARG="
if "%ACAO%"=="empresa" (
    set /p CNPJ=Informe o CNPJ especifico, somente numeros ou com mascara: 
    set "CNPJ_ARG=--cnpj !CNPJ!"
)

set "CARGA_ARG="
if "%OPCAO%"=="6" (
    set /p DATA_HIST=Data inicio historico [Enter = 01/01/2026]: 
    if "!DATA_HIST!"=="" set "DATA_HIST=01/01/2026"
    set "CARGA_ARG=--carga-inicial --data-inicio-historico "!DATA_HIST!""
)

echo.
set /p EXCEL=Caminho da planilha Excel de clientes [deixe vazio se ja cadastrou antes]: 
set "EXCEL_ARG="
if not "%EXCEL%"=="" (
    if exist "%EXCEL%" (
        set "EXCEL_ARG=--excel "%EXCEL%""
    ) else (
        echo AVISO: planilha nao encontrada: "%EXCEL%"
        if exist "%~dp0clientes_modelo.xlsx" (
            set /p USAR_LOCAL=Usar clientes_modelo.xlsx desta pasta? S/N [S]: 
            if /I not "!USAR_LOCAL!"=="N" set "EXCEL_ARG=--excel "%~dp0clientes_modelo.xlsx""
        )
    )
)

echo.
echo Periodo padrao: mes anterior fechado.
set /p DATA_INI=Data inicial [Enter = primeiro dia do mes anterior]: 
set /p DATA_FIM=Data final [Enter = ultimo dia do mes anterior]: 
set "DATA_ARG="
if not "%DATA_INI%"=="" set "DATA_ARG=!DATA_ARG! --data-inicial "%DATA_INI%""
if not "%DATA_FIM%"=="" set "DATA_ARG=!DATA_ARG! --data-final "%DATA_FIM%""

set /p TODOS=Ignorar filtro de periodo e considerar todos os periodos? S/N [N]: 
set "TODOS_ARG="
if /I "%TODOS%"=="S" set "TODOS_ARG=--todos-periodos"

echo.
echo Fonte externa OPCIONAL com XMLs COMPLETOS de compra/venda.
echo Use aqui ZIP/pasta/XML baixado de portal oficial, ERP ou emissor.
echo Se deixar vazio, a V8 NAO vai inventar vendas; so salva XML completo recebido.
set /p FONTE=Caminho da fonte externa de XMLs completos [opcional]: 
set "FONTE_ARG="
if not "%FONTE%"=="" set "FONTE_ARG=--fonte-xmls "%FONTE%""

echo.
echo ATENCAO: para XML real, use producao.
set /p HOMOLOG=Rodar em homologacao? S/N [N]: 
set "HOMOLOG_ARG="
if /I "%HOMOLOG%"=="S" set "HOMOLOG_ARG=--homologacao"

echo.
echo Executando V8...
"%PY%" main.py --acao %ACAO% %CNPJ_ARG% %EXCEL_ARG% %DATA_ARG% %TODOS_ARG% %CARGA_ARG% %FONTE_ARG% %HOMOLOG_ARG%

echo.
echo Finalizado. Confira:
echo - downloads
echo - reports\relatorio_execucao.xlsx
echo - logs\nfe_downloader.log
pause
