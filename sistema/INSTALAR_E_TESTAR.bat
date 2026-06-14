@echo off
setlocal
cd /d "%~dp0"

echo ==============================================================
echo INSTALAR NF-e Downloader V8.2 PRO
echo ==============================================================
echo.

where py >nul 2>nul
if errorlevel 1 goto erro_py

py -3.11 --version >nul 2>nul
if errorlevel 1 goto erro_python311

if not exist ".venv\Scripts\python.exe" (
    py -3.11 -m venv .venv
    if errorlevel 1 goto erro_venv
)

call ".venv\Scripts\activate.bat"
if errorlevel 1 goto erro_activate

python -m pip install --upgrade pip setuptools wheel
if errorlevel 1 goto erro_pip

pip install -r requirements.txt
if errorlevel 1 goto erro_requirements

if not exist "config" mkdir "config"
if not exist "database" mkdir "database"
if not exist "logs" mkdir "logs"
if not exist "downloads" mkdir "downloads"
if not exist "reports" mkdir "reports"
if not exist "errors" mkdir "errors"

python -c "from repositories.settings_repository import SettingsRepository; from repositories.company_repository import CompanyRepository; print('Ambiente OK'); print('Empresas cadastradas:', CompanyRepository().count_companies()); print('Config:', SettingsRepository().path)"
if errorlevel 1 goto erro_validacao

echo.
echo Instalacao finalizada com sucesso.
echo Para abrir a tela, execute ABRIR_SISTEMA.bat
echo.
pause
exit /b 0

:erro_py
echo ERRO: Python Launcher py nao encontrado.
echo Instale o Python 3.11.
pause
exit /b 1

:erro_python311
echo ERRO: Python 3.11 nao encontrado.
echo Instale com: winget install --id Python.Python.3.11 -e
pause
exit /b 1

:erro_venv
echo ERRO: falha ao criar ambiente virtual .venv.
pause
exit /b 1

:erro_activate
echo ERRO: falha ao ativar ambiente virtual.
pause
exit /b 1

:erro_pip
echo ERRO: falha ao atualizar pip/setuptools/wheel.
pause
exit /b 1

:erro_requirements
echo ERRO: falha ao instalar requirements.txt.
pause
exit /b 1

:erro_validacao
echo ERRO: ambiente instalado, mas a validacao do sistema falhou.
pause
exit /b 1
