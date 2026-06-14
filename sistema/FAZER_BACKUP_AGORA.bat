@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==============================================================
echo  BACKUP MANUAL - NF-e Downloader V8.6
echo ==============================================================
echo.
call .venv\Scripts\activate.bat 2>nul
python -c "
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath('.')))
from pathlib import Path
from services.backup_service import BackupService
from repositories.settings_repository import SettingsRepository
s = SettingsRepository().load()
svc = BackupService(Path('database/nfe_downloader.db'), Path(s.backup_dir or 'backups'), int(s.backup_keep_days or 30))
path = svc.fazer_backup()
print(f'Backup realizado: {path}  ({path.stat().st_size // 1024} KB)')
"
if errorlevel 1 (
    echo ERRO ao fazer backup.
    pause
) else (
    echo.
    echo Backup concluido com sucesso.
    pause
)
