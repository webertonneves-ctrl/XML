@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Ambiente virtual nao encontrado. Rode INSTALAR_E_TESTAR.bat primeiro.
  pause
  exit /b 1
)
set /p PASTA=Informe a pasta com XMLs para auditar: 
set /p CNPJ=Informe o CNPJ da empresa: 
.venv\Scripts\python.exe tools\auditar_xml_pasta.py --pasta "%PASTA%" --cnpj "%CNPJ%" --saida "reports\auditoria_xml_pasta.xlsx"
echo.
echo Relatorio gerado em reports\auditoria_xml_pasta.xlsx
pause
