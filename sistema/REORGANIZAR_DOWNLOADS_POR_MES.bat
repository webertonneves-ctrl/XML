@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul

echo ======================================================
echo REORGANIZAR DOWNLOADS POR MES - V6.3
echo ======================================================
echo.
echo Este utilitario move arquivos que ficaram em:
echo downloads\EMPRESA_CNPJ\TODOS_PERIODOS\...
echo.
echo Para:
echo downloads\EMPRESA_CNPJ\MM-AAAA\...
echo.
echo A classificacao interna e mantida: entradas, saidas, eventos, duplicados etc.
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual nao encontrado. Rode INSTALAR_E_TESTAR.bat primeiro.
    pause
    exit /b 1
)

set /p DRY=Simular antes sem mover arquivos? S/N [N]: 
if /I "%DRY%"=="S" (
    .venv\Scripts\python.exe tools\reorganizar_downloads_por_mes.py --dry-run
) else (
    .venv\Scripts\python.exe tools\reorganizar_downloads_por_mes.py
)

echo.
echo Finalizado.
pause
