@echo off
cd /d "%~dp0"
chcp 65001 >nul
title Limpar Resumos e Eventos - V8

echo ==============================================================
echo LIMPAR RESUMOS/EVENTOS DOS DOWNLOADS - V8
echo Move arquivos tecnicos para backup. Nao apaga XML completo.
echo ==============================================================

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "tools\limpar_resumos_eventos.py"
) else (
    py -3.11 "tools\limpar_resumos_eventos.py"
)

echo.
pause
