@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul

echo ======================================================
echo AJUSTAR ultNSU MANUALMENTE - V6.3
echo Use apenas quando a SEFAZ informar cStat 656 com ultNSU.
echo ======================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo Ambiente virtual nao encontrado. Rode INSTALAR_E_TESTAR.bat primeiro.
    pause
    exit /b 1
)

set /p CNPJ=Informe o CNPJ: 
set /p NSU=Informe o ultNSU que deve ficar salvo: 

.venv\Scripts\python.exe tools\ajustar_nsu_manual.py --cnpj "%CNPJ%" --nsu "%NSU%"

echo.
echo Pronto. Aguarde pelo menos 1 hora antes de consultar novamente a Distribuicao DFe.
echo.
pause
